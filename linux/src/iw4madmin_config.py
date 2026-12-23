#!/usr/bin/env python3
"""Gera Configuration/IW4MAdminSettings.json a partir do Compose e dos CFGs T6.

O script roda no host (Linux/WSL) antes de subir o serviço ``iw4madmin``. Ele lê
o Compose já resolvido por ``docker compose config``, descobre os serviços T6
pelo volume ``/data`` em ``./instances/<id>/data``, extrai ``rcon_password`` e
``g_log`` do CFG de cada instância e grava a configuração do admin com caminhos
``ManualLogPath`` vistos de dentro do container (``/t6instances``).

A senha RCON é gravada somente no JSON de runtime (ignorado pelo Git) e nunca é
impressa no terminal.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SUPERVISOR_DIR = Path(__file__).resolve().parent / "t6-supervisor"
if str(SUPERVISOR_DIR) not in sys.path:
    sys.path.insert(0, str(SUPERVISOR_DIR))

from config import (  # noqa: E402
    SAFE_NAME_RE,
    ConfigError,
    parse_cfg_dvars,
    parse_cfg_rcon_whitelist,
    parse_net_port,
    validate_fs_game,
    validate_log_relpath,
)

ADMIN_SERVICE = "iw4madmin"
ADMIN_PROFILE = "admin"
INSTANCES_MOUNT = "/t6instances"
ADMIN_DATA_SUBDIRS = ("Database", "Log", "Plugins", "Localization")
PARSER_NAME = "Plutonium T6 Parser (2024)"
DEFAULT_WEBFRONT_BIND = "http://0.0.0.0:1624"
DEFAULT_MASTER_URL = "https://master.iw4.zip"
DEFAULT_NET_PORT = 4976
VALID_MODES = ("t6mp", "t6zm")


@dataclass(frozen=True)
class T6Server:
    id: str
    service: str
    mode: str
    port: int
    password: str = field(repr=False)
    manual_log_path: str
    host_log_path: Path
    cfg_path: Path
    whitelist: tuple[str, ...]


def _normalize_env(raw: Any) -> dict[str, str]:
    if isinstance(raw, dict):
        return {str(key): "" if value is None else str(value) for key, value in raw.items()}
    if isinstance(raw, list):
        result: dict[str, str] = {}
        for item in raw:
            if not isinstance(item, str):
                continue
            if "=" in item:
                key, value = item.split("=", 1)
                result[key] = value
            else:
                result[item] = ""
        return result
    return {}


def _normalize_networks(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        return {str(name): None for name in raw}
    return {}


def _normalize_volumes(service: dict[str, Any]) -> list[dict[str, Any]]:
    raw = service.get("volumes") or []
    return [item for item in raw if isinstance(item, dict)]


def _resolve_source(source: str, linux_root: Path) -> Path:
    path = Path(source)
    if not path.is_absolute():
        path = linux_root / path
    return path.resolve()


def _find_volume_source(service: dict[str, Any], target: str, linux_root: Path) -> Path | None:
    for volume in _normalize_volumes(service):
        if volume.get("target") == target and volume.get("source"):
            return _resolve_source(str(volume["source"]), linux_root)
    return None


def _get_admin_ip(admin_service: dict[str, Any]) -> str | None:
    for config in _normalize_networks(admin_service.get("networks")).values():
        if isinstance(config, dict) and config.get("ipv4_address"):
            return str(config["ipv4_address"])
    return None


def _read_text(path: Path) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError as exc:
        raise ConfigError(f"não foi possível ler {path}: {exc.strerror or exc}") from None


def discover_t6_servers(compose: dict[str, Any], linux_root: Path) -> list[T6Server]:
    services = compose.get("services")
    if not isinstance(services, dict):
        raise ConfigError("Compose inválido: seção services ausente")

    instances_root = (linux_root / "instances").resolve()
    servers: list[T6Server] = []

    for service_name in sorted(services):
        service = services[service_name]
        if not isinstance(service, dict):
            continue
        env = _normalize_env(service.get("environment"))
        if "T6_MODE" not in env:
            continue

        mode = env["T6_MODE"].strip()
        if mode not in VALID_MODES:
            raise ConfigError(f"serviço {service_name}: T6_MODE inválido ({mode!r})")

        data_source = _find_volume_source(service, "/data", linux_root)
        if data_source is None:
            raise ConfigError(f"serviço {service_name}: volume /data não encontrado")
        try:
            data_rel = data_source.relative_to(instances_root)
        except ValueError:
            raise ConfigError(
                f"serviço {service_name}: /data deve apontar para ./instances/<id>/data"
            ) from None
        if len(data_rel.parts) != 2 or data_rel.parts[1] != "data":
            raise ConfigError(
                f"serviço {service_name}: /data deve apontar para ./instances/<id>/data"
            )
        instance_id = data_rel.parts[0]
        if not SAFE_NAME_RE.fullmatch(instance_id):
            raise ConfigError(f"serviço {service_name}: id de instância inválido ({instance_id!r})")

        config_source = _find_volume_source(service, "/config", linux_root)
        if config_source is None:
            raise ConfigError(f"serviço {service_name}: volume /config não encontrado")
        if config_source != instances_root / instance_id / "config":
            raise ConfigError(
                f"serviço {service_name}: /config deve apontar para ./instances/{instance_id}/config"
            )

        cfg_name = env.get("SERVER_CFG", "").strip() or "server.cfg"
        if not SAFE_NAME_RE.fullmatch(cfg_name):
            raise ConfigError(f"serviço {service_name}: SERVER_CFG inválido")
        cfg_path = config_source / cfg_name
        if not cfg_path.is_file():
            raise ConfigError(f"serviço {service_name}: CFG não encontrado ({cfg_name})")

        cfg_text = _read_text(cfg_path)
        dvars = parse_cfg_dvars(cfg_text)
        if "g_log" not in dvars:
            raise ConfigError(f"serviço {service_name}: CFG sem g_log")
        log_rel = validate_log_relpath(dvars["g_log"])
        password = dvars.get("rcon_password", "")
        if not password:
            raise ConfigError(f"serviço {service_name}: CFG sem rcon_password")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in password):
            raise ConfigError(f"serviço {service_name}: rcon_password contém caracteres inválidos")

        fs_game = validate_fs_game(env.get("FS_GAME"))
        port = parse_net_port(env)
        log_base_rel = fs_game if fs_game else "main"
        host_log_path = data_source / Path(*log_base_rel.split("/")) / Path(*log_rel.split("/"))
        manual_log_path = (
            f"{INSTANCES_MOUNT}/{instance_id}/data/{log_base_rel}/{log_rel}"
        )
        whitelist = tuple(parse_cfg_rcon_whitelist(cfg_text))

        servers.append(
            T6Server(
                id=instance_id,
                service=service_name,
                mode=mode,
                port=port,
                password=password,
                manual_log_path=manual_log_path,
                host_log_path=host_log_path,
                cfg_path=cfg_path,
                whitelist=whitelist,
            )
        )

    if not servers:
        raise ConfigError("nenhum serviço T6 (T6_MODE=t6mp/t6zm) encontrado no Compose")
    return servers


def _read_existing(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"não foi possível ler {path}: {exc}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path} deve conter um objeto JSON")
    return data


def build_settings(
    compose: dict[str, Any], linux_root: Path, existing: dict[str, Any] | None = None
) -> tuple[dict[str, Any], list[str]]:
    services = compose.get("services")
    if not isinstance(services, dict):
        raise ConfigError("Compose inválido: seção services ausente")
    admin = services.get(ADMIN_SERVICE)
    if not isinstance(admin, dict):
        raise ConfigError(f"serviço {ADMIN_SERVICE} não encontrado no Compose")

    admin_volumes = _normalize_volumes(admin)
    if not any(volume.get("target") == INSTANCES_MOUNT for volume in admin_volumes):
        raise ConfigError(
            f"serviço {ADMIN_SERVICE} deve montar ./instances em {INSTANCES_MOUNT}:ro"
        )

    admin_ip = _get_admin_ip(admin)
    admin_networks = set(_normalize_networks(admin.get("networks")))
    warnings: list[str] = []
    if admin_ip is None:
        warnings.append(
            f"serviço {ADMIN_SERVICE} sem ipv4_address fixo; não foi possível verificar "
            "rconWhitelistAdd nos CFGs"
        )

    servers = discover_t6_servers(compose, linux_root)
    for server in servers:
        service = services[server.service]
        if not admin_networks & set(_normalize_networks(service.get("networks"))):
            raise ConfigError(
                f"serviço {ADMIN_SERVICE} e {server.service} não compartilham rede Docker"
            )
        if admin_ip is not None and admin_ip not in server.whitelist:
            warnings.append(
                f'{server.id}: adicione rconWhitelistAdd "{admin_ip}" ao CFG '
                f"({server.cfg_path}) para liberar o RCON do admin"
            )
        if "127.0.0.1" not in server.whitelist:
            warnings.append(
                f'{server.id}: CFG sem rconWhitelistAdd "127.0.0.1" '
                "(necessário para o quit gracioso do supervisor)"
            )
        if not server.host_log_path.exists():
            warnings.append(
                f"{server.id}: log ainda não existe em {server.host_log_path} "
                "(o admin só o lerá após o primeiro heartbeat)"
            )

    settings = copy.deepcopy(existing or {})
    if not isinstance(settings.get("Id"), str) or not settings["Id"].strip():
        settings["Id"] = str(uuid.uuid4())

    webfront = settings.get("Webfront")
    if not isinstance(webfront, dict):
        webfront = {}
    if webfront.get("Enabled") is False:
        warnings.append("Webfront.Enabled forçado para true (healthcheck do admin exige webfront)")
    webfront["Enabled"] = True
    if not webfront.get("BindUrl"):
        webfront["BindUrl"] = DEFAULT_WEBFRONT_BIND
    settings["Webfront"] = webfront

    settings.setdefault("CommandPrefix", "!")
    settings.setdefault("BroadcastCommandPrefix", "@")
    settings.setdefault("DatabaseProvider", "sqlite")
    settings.setdefault("RConPollRate", 5000)
    settings.setdefault("AutoMessagePeriod", 60)
    settings.setdefault("MasterUrl", DEFAULT_MASTER_URL)
    for key in ("AutoMessages", "GlobalRules", "DisallowedClientNames"):
        settings.setdefault(key, [])

    settings["Servers"] = [
        {
            "IPAddress": server.service,
            "Port": server.port,
            "Password": server.password,
            "Rules": [],
            "AutoMessages": [],
            "ManualLogPath": server.manual_log_path,
            "RConParserVersion": PARSER_NAME,
            "EventParserVersion": PARSER_NAME,
            "ReservedSlotNumber": 0,
            "GameLogServerUrl": None,
            "CustomHostname": None,
        }
        for server in servers
    ]
    return settings, warnings


def write_settings(path: Path, settings: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, path)


def load_compose(linux_root: Path, compose_file: Path) -> dict[str, Any]:
    command = [
        "docker",
        "compose",
        "--profile",
        ADMIN_PROFILE,
        "-f",
        str(compose_file),
        "config",
        "--format",
        "json",
    ]
    try:
        completed = subprocess.run(
            command, cwd=linux_root, capture_output=True, text=True, check=False
        )
    except OSError as exc:
        raise ConfigError(f"não foi possível executar docker compose: {exc}") from None
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise ConfigError(f"docker compose config falhou: {detail or completed.returncode}")
    try:
        compose = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"docker compose config retornou JSON inválido: {exc}") from None
    if not isinstance(compose, dict):
        raise ConfigError("docker compose config retornou estrutura inválida")
    return compose


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera IW4MAdminSettings.json a partir do Compose e dos CFGs T6"
    )
    parser.add_argument(
        "--compose-file",
        default="docker-compose.yml",
        help="Compose do deployment (padrão: docker-compose.yml em linux/)",
    )
    args = parser.parse_args(argv)

    try:
        compose_file = Path(args.compose_file)
        if not compose_file.is_absolute():
            compose_file = ROOT / compose_file
        if not compose_file.is_file():
            raise ConfigError(f"Compose não encontrado: {compose_file}")

        compose = load_compose(ROOT, compose_file)
        admin_root = ROOT / "instances" / "iw4madmin"
        settings_path = admin_root / "Configuration" / "IW4MAdminSettings.json"
        existing = _read_existing(settings_path)
        settings, warnings = build_settings(compose, ROOT, existing)

        for subdir in ADMIN_DATA_SUBDIRS:
            (admin_root / subdir).mkdir(parents=True, exist_ok=True)
        write_settings(settings_path, settings)
    except ConfigError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1

    for warning in warnings:
        print(f"AVISO: {warning}", file=sys.stderr)

    print(f"Configuração do IW4M-Admin gerada: {settings_path}")
    print(f"Servidores T6 configurados: {len(settings['Servers'])}")
    for entry in settings["Servers"]:
        print(
            f"- {entry['IPAddress']}:{entry['Port']} "
            f"(log no admin: {entry['ManualLogPath']})"
        )
    print("Suba com: docker compose --profile admin up -d")
    return 0


if __name__ == "__main__":
    sys.exit(main())
