"""Parsing e validação de variáveis de ambiente, CFG e caminhos internos."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, asdict

DEFAULT_NET_PORT = 4976
MIN_NET_PORT = 1024
MAX_NET_PORT = 65535
# Porta UDP fixa usada pelo servidor Demonware do T6; não pode coincidir com
# net_port (o jogo/RCON e o socket Demonware colidiriam no bind).
RESERVED_NET_PORT = 3074
DEFAULT_HEARTBEAT_TIMEOUT = 15.0
DEFAULT_STARTUP_TIMEOUT = 120.0
DEFAULT_MAP_LOAD_TIMEOUT = 60.0
DEFAULT_STOP_GRACE_PERIOD = 15.0
MAX_TIMEOUT = 3600.0

TRACKED_DVARS = ("g_log", "g_logsync", "rcon_password")
SET_COMMANDS = {"set", "seta", "setu", "sets"}
BASE_CFG_NAMES = ("base_dedicated_mp.cfg", "base_dedicated_zm.cfg")
TIMEOUT_ENVS = (
    ("HEARTBEAT_TIMEOUT", "heartbeat", DEFAULT_HEARTBEAT_TIMEOUT),
    ("STARTUP_TIMEOUT", "startup", DEFAULT_STARTUP_TIMEOUT),
    ("MAP_LOAD_TIMEOUT", "map_load", DEFAULT_MAP_LOAD_TIMEOUT),
    ("STOP_GRACE_PERIOD", "stop_grace", DEFAULT_STOP_GRACE_PERIOD),
)
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
FS_GAME_RE = re.compile(r"^mods/([A-Za-z0-9][A-Za-z0-9._-]*)$")


class ConfigError(Exception):
    """Erro de configuração/validação com mensagem segura (sem credenciais)."""


@dataclass(frozen=True)
class Paths:
    """Caminhos internos; padrões correspondem à imagem Docker.

    As opções de linha de comando que alteram estes caminhos são internas,
    destinadas aos testes (o entrypoint.sh não as utiliza).
    """

    plutonium_dir: str = "/opt/plutonium"
    storage_dist_dir: str = ""
    data_dir: str = "/data"
    config_dir: str = "/config"
    game_dir: str = "/game"
    shared_dir: str = "/shared"
    run_dir: str = "/run/t6"
    heartbeat_src: str = "/opt/t6/heartbeat.gsc"
    wineprefix: str = "/run/t6/wineprefix"

    @property
    def storage_dist(self) -> str:
        if self.storage_dist_dir:
            return self.storage_dist_dir
        return os.path.join(self.plutonium_dir, "storage", "t6.dist")

    @property
    def storage_link(self) -> str:
        return os.path.join(self.plutonium_dir, "storage", "t6")

    @property
    def status_file(self) -> str:
        return os.path.join(self.run_dir, "status.json")

    @property
    def runtime_file(self) -> str:
        return os.path.join(self.run_dir, "runtime.json")


@dataclass
class Timeouts:
    startup: float = DEFAULT_STARTUP_TIMEOUT
    heartbeat: float = DEFAULT_HEARTBEAT_TIMEOUT
    map_load: float = DEFAULT_MAP_LOAD_TIMEOUT
    stop_grace: float = DEFAULT_STOP_GRACE_PERIOD

    def to_dict(self) -> dict:
        return {
            "startup": self.startup,
            "heartbeat": self.heartbeat,
            "map_load": self.map_load,
            "stop_grace": self.stop_grace,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Timeouts":
        return cls(
            startup=float(data["startup"]),
            heartbeat=float(data["heartbeat"]),
            map_load=float(data["map_load"]),
            stop_grace=float(data["stop_grace"]),
        )


@dataclass
class RuntimeConfig:
    mode: str
    server_cfg: str
    config_file: str
    lan_mode: bool
    fs_game: str | None
    net_port: int
    log_base_dir: str
    log_path: str
    rcon_password: str = field(repr=False)
    timeouts: Timeouts = field(default_factory=Timeouts)
    wine_bin: str = ""
    wineserver_bin: str = ""

    def to_runtime_dict(self) -> dict:
        return {
            "schema_version": 1,
            "mode": self.mode,
            "server_cfg": self.server_cfg,
            "config_file": self.config_file,
            "lan_mode": self.lan_mode,
            "fs_game": self.fs_game,
            "net_port": self.net_port,
            "log_base_dir": self.log_base_dir,
            "log_path": self.log_path,
            "rcon_password": self.rcon_password,
            "timeouts": self.timeouts.to_dict(),
            "wine_bin": self.wine_bin,
            "wineserver_bin": self.wineserver_bin,
        }

    @classmethod
    def from_runtime_dict(cls, data: dict) -> "RuntimeConfig":
        if data.get("schema_version") != 1:
            raise ConfigError("runtime.json com schema_version não suportado")
        mode = data.get("mode")
        if mode not in ("t6mp", "t6zm"):
            raise ConfigError("runtime.json com T6_MODE inválido")
        lan_mode = bool(data.get("lan_mode"))
        rcon_password = data.get("rcon_password")
        if not isinstance(rcon_password, str) or not rcon_password:
            raise ConfigError("runtime.json sem rcon_password")
        log_path = data.get("log_path")
        if not isinstance(log_path, str) or not log_path:
            raise ConfigError("runtime.json sem log_path")
        return cls(
            mode=mode,
            server_cfg=str(data.get("server_cfg", "server.cfg")),
            config_file=str(data.get("config_file", "")),
            lan_mode=lan_mode,
            fs_game=data.get("fs_game") or None,
            net_port=int(data.get("net_port", DEFAULT_NET_PORT)),
            log_base_dir=str(data.get("log_base_dir", "")),
            log_path=log_path,
            rcon_password=rcon_password,
            timeouts=Timeouts.from_dict(data.get("timeouts", {})),
            wine_bin=str(data.get("wine_bin", "")),
            wineserver_bin=str(data.get("wineserver_bin", "")),
        )


def parse_timeout(name: str, raw: str | None, default: float) -> float:
    if raw is None or raw.strip() == "":
        return default
    value_text = raw.strip()
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value_text):
        raise ConfigError(f"{name} inválido: use segundos positivos (ex.: 15)")
    value = float(value_text)
    if value <= 0 or value > MAX_TIMEOUT:
        raise ConfigError(f"{name} fora do intervalo permitido (0 < valor <= {MAX_TIMEOUT:g})")
    return value


def parse_lan_mode(env: dict) -> bool:
    raw = env.get("LAN_MODE", "").strip().lower()
    if raw in ("", "0", "false", "no", "off", "n"):
        return False
    if raw in ("1", "true", "yes", "on", "y"):
        return True
    raise ConfigError("LAN_MODE inválido: use 1/true/yes/on ou 0/false/no/off")


def parse_net_port(env: dict) -> int:
    """Porta UDP do jogo/RCON (interna e anunciada pelo master como net_port).

    Padrão 4976. Aceita inteiro entre 1024 e 65535; 3074 é reservada ao socket
    Demonware. Em modo online, a porta publicada no host deve ser igual a esta
    (mapeamento 1:1), pois o master anuncia `net_port`, não a porta do host.
    """
    raw = env.get("NET_PORT")
    if raw is None or raw.strip() == "":
        return DEFAULT_NET_PORT
    value_text = raw.strip()
    if not re.fullmatch(r"[0-9]{1,5}", value_text):
        raise ConfigError(
            f"NET_PORT inválido: use um inteiro entre {MIN_NET_PORT} e {MAX_NET_PORT}"
        )
    value = int(value_text)
    if value < MIN_NET_PORT or value > MAX_NET_PORT:
        raise ConfigError(
            f"NET_PORT fora do intervalo permitido ({MIN_NET_PORT}-{MAX_NET_PORT})"
        )
    if value == RESERVED_NET_PORT:
        raise ConfigError(
            f"NET_PORT={RESERVED_NET_PORT} não é permitido: conflita com a porta "
            f"fixa {RESERVED_NET_PORT}/udp da Demonware"
        )
    return value


def _validate_key(key: str) -> str:
    if not key:
        raise ConfigError("chave do servidor vazia")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in key):
        raise ConfigError("chave do servidor inválida (contém espaço ou caractere de controle)")
    return key


def resolve_server_key(env: dict) -> tuple[str | None, bool]:
    """Retorna (chave, chave_ignorada_por_lan).

    Em LAN_MODE retorna (None, houve_chave_informada). Em modo online exige
    exatamente uma entre SERVER_KEY e SERVER_KEY_FILE. Nunca inclui a chave em
    mensagens de erro.
    """
    lan_mode = parse_lan_mode(env)
    raw_key = env.get("SERVER_KEY")
    raw_key_file = env.get("SERVER_KEY_FILE")
    key = raw_key.strip() if raw_key is not None else ""
    key_file = raw_key_file.strip() if raw_key_file is not None else ""
    if lan_mode:
        return None, bool(key or key_file)
    if key and key_file:
        raise ConfigError("defina apenas SERVER_KEY ou SERVER_KEY_FILE (não ambos)")
    if not key and not key_file:
        raise ConfigError(
            "modo online exige SERVER_KEY ou SERVER_KEY_FILE (ou use LAN_MODE=1)"
        )
    if key_file:
        try:
            with open(key_file, "r", encoding="utf-8") as handle:
                data = handle.read(4097)
        except OSError as exc:
            raise ConfigError(
                f"não foi possível ler SERVER_KEY_FILE: {exc.strerror or exc}"
            ) from None
        if len(data) > 4096:
            raise ConfigError("SERVER_KEY_FILE grande demais")
        key = data.strip()
    return _validate_key(key), False


def validate_fs_game(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        return None
    if "\\" in value or not FS_GAME_RE.fullmatch(value):
        raise ConfigError(
            "FS_GAME inválido: use o formato mods/<nome> com [A-Za-z0-9._-]+"
        )
    return value


def _strip_cfg_comment(line: str) -> str:
    in_quote = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == '"':
            in_quote = not in_quote
        elif not in_quote and ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
            return line[:i]
        i += 1
    return line


def _tokenize_cfg_line(line: str, lineno: int) -> list[str]:
    tokens: list[str] = []
    buf: list[str] = []
    in_quote = False
    quoted_token = False
    for ch in line:
        if ch == '"':
            in_quote = not in_quote
            quoted_token = True
            continue
        if ch.isspace() and not in_quote:
            if buf or quoted_token:
                tokens.append("".join(buf))
                buf = []
                quoted_token = False
        else:
            buf.append(ch)
    if in_quote:
        raise ConfigError(f"CFG com aspas não fechadas na linha {lineno}")
    if buf or quoted_token:
        tokens.append("".join(buf))
    return tokens


def parse_cfg_dvars(text: str) -> dict[str, str]:
    """Extrai g_log, g_logsync e rcon_password de um CFG no estilo Source/T6.

    Aceita `set dvar valor`, `seta/setu/sets dvar valor` e também `dvar valor`
    (forma usada em dedicated.cfg). Comentários `//` fora de aspas são ignorados;
    a última atribuição de cada dvar prevalece. Erros nunca ecoam a linha.
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    values: dict[str, str] = {}
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = _strip_cfg_comment(raw_line.rstrip("\r")).strip()
        if not line:
            continue
        tokens = _tokenize_cfg_line(line, lineno)
        if not tokens:
            continue
        first = tokens[0].lower()
        if first in SET_COMMANDS:
            if len(tokens) < 2:
                continue
            name = tokens[1].lower()
            value = tokens[2] if len(tokens) >= 3 else ""
        elif first in TRACKED_DVARS:
            name = first
            value = tokens[1] if len(tokens) >= 2 else ""
        else:
            continue
        if name in TRACKED_DVARS:
            values[name] = value
    return values


def parse_cfg_execs(text: str) -> list[str]:
    """Extrai os destinos de comandos ``exec`` no CFG principal."""
    if text.startswith("\ufeff"):
        text = text[1:]
    values: list[str] = []
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = _strip_cfg_comment(raw_line.rstrip("\r")).strip()
        if not line:
            continue
        tokens = _tokenize_cfg_line(line, lineno)
        if len(tokens) >= 2 and tokens[0].lower() == "exec":
            values.append(tokens[1])
    return values


def parse_cfg_rcon_whitelist(text: str) -> list[str]:
    """Extrai os IPs de comandos ``rconWhitelistAdd`` (comando, sem ``set``)."""
    if text.startswith("\ufeff"):
        text = text[1:]
    values: list[str] = []
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = _strip_cfg_comment(raw_line.rstrip("\r")).strip()
        if not line:
            continue
        tokens = _tokenize_cfg_line(line, lineno)
        if len(tokens) >= 2 and tokens[0].lower() == "rconwhitelistadd":
            values.append(tokens[1])
    return values


def validate_cfg_commands(text: str) -> None:
    """Rejeita `set rconWhitelistAdd/Remove ...` (comandos, não dvars).

    O T6 ignora `set` aplicado a esses comandos, o que deixaria a whitelist
    silenciosamente inativa; a forma correta é `rconWhitelistAdd "IP"` sem `set`.
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = _strip_cfg_comment(raw_line.rstrip("\r")).strip()
        if not line:
            continue
        tokens = _tokenize_cfg_line(line, lineno)
        if len(tokens) >= 2 and tokens[0].lower() in SET_COMMANDS:
            if tokens[1].lower() in ("rconwhitelistadd", "rconwhitelistremove"):
                raise ConfigError(
                    f"CFG linha {lineno}: {tokens[1]} é comando, não dvar; "
                    f'remova o "{tokens[0]}" (use rconWhitelistAdd "IP")'
                )


def validate_log_relpath(raw: str) -> str:
    """Normaliza e valida o caminho relativo de g_log dentro da base do storage."""
    value = raw.replace("\\", "/")
    if not value:
        raise ConfigError("g_log vazio")
    if value != value.strip():
        raise ConfigError("g_log não pode ter espaços no início/fim")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ConfigError("g_log contém caracteres de controle")
    if value.startswith("/") or value.startswith("//") or re.match(r"^[A-Za-z]:", value):
        raise ConfigError("g_log deve ser um caminho relativo ao storage (sem / inicial ou drive)")
    if any(ch in value for ch in '<>:"|?*'):
        raise ConfigError("g_log contém caracteres inválidos")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ConfigError("g_log não pode conter segmentos vazios, '.' ou '..'")
    return "/".join(parts)


def _validate_server_cfg(raw: str | None) -> str:
    value = raw.strip() if raw else ""
    if not value:
        value = "server.cfg"
    if not SAFE_NAME_RE.fullmatch(value):
        raise ConfigError("SERVER_CFG inválido: informe apenas o nome do arquivo em /config")
    return value


def load_runtime_config(env: dict, paths: Paths) -> RuntimeConfig:
    """Valida env + CFG e resolve caminhos de runtime (não modifica arquivos)."""
    mode = (env.get("T6_MODE") or "").strip()
    if mode not in ("t6mp", "t6zm"):
        raise ConfigError("T6_MODE deve ser t6mp ou t6zm")

    server_cfg = _validate_server_cfg(env.get("SERVER_CFG"))
    config_file = os.path.join(paths.config_dir, server_cfg)
    if not os.path.isfile(config_file):
        raise ConfigError(f"CFG não encontrado em /config: {server_cfg}")
    try:
        with open(config_file, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError as exc:
        raise ConfigError(
            f"não foi possível ler o CFG {server_cfg}: {exc.strerror or exc}"
        ) from None

    dvars = parse_cfg_dvars(text)
    validate_cfg_commands(text)
    for target in parse_cfg_execs(text):
        normalized = target.replace("\\", "/")
        name = os.path.basename(normalized)
        if name not in BASE_CFG_NAMES:
            continue
        if normalized != name:
            raise ConfigError(
                f"CFG exec deve usar apenas o nome do arquivo base em /config: {name}"
            )
        if not os.path.isfile(os.path.join(paths.config_dir, name)):
            raise ConfigError(
                f"CFG usa exec {name}, mas o arquivo não foi encontrado em /config"
            )

    if "g_log" not in dvars:
        raise ConfigError("CFG deve definir g_log (ex.: set g_log \"logs/mp-1.log\")")
    log_rel = validate_log_relpath(dvars.get("g_log", ""))

    if "g_logsync" not in dvars:
        raise ConfigError("CFG deve definir g_logSync 2")
    if dvars.get("g_logsync", "").strip() != "2":
        raise ConfigError("CFG deve usar g_logSync 2 (gravação imediata para o watchdog)")

    rcon_password = dvars.get("rcon_password")
    if not rcon_password:
        raise ConfigError("CFG deve definir rcon_password não vazio")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in rcon_password):
        raise ConfigError("rcon_password contém caracteres de controle inválidos")

    lan_mode = parse_lan_mode(env)
    fs_game = validate_fs_game(env.get("FS_GAME"))
    net_port = parse_net_port(env)

    timeouts = Timeouts()
    for env_name, attr, default in TIMEOUT_ENVS:
        setattr(timeouts, attr, parse_timeout(env_name, env.get(env_name), default))

    if fs_game:
        log_base_dir = os.path.join(paths.data_dir, *fs_game.split("/"))
    else:
        log_base_dir = os.path.join(paths.data_dir, "main")
    log_path = os.path.join(log_base_dir, *log_rel.split("/"))

    base_norm = os.path.normpath(log_base_dir)
    path_norm = os.path.normpath(log_path)
    try:
        if os.path.commonpath([base_norm, path_norm]) != base_norm:
            raise ConfigError("g_log escapa do diretório base do storage")
    except ValueError:
        raise ConfigError("g_log escapa do diretório base do storage") from None
    if path_norm == base_norm:
        raise ConfigError("g_log deve apontar para um arquivo")

    return RuntimeConfig(
        mode=mode,
        server_cfg=server_cfg,
        config_file=config_file,
        lan_mode=lan_mode,
        fs_game=fs_game,
        net_port=net_port,
        log_base_dir=log_base_dir,
        log_path=log_path,
        rcon_password=rcon_password,
        timeouts=timeouts,
    )


def runtime_asdict(runtime: RuntimeConfig) -> dict:
    """Alias para testes/inspeção."""
    return asdict(runtime)
