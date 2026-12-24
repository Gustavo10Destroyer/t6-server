"""Preparação idempotente do storage/instância antes de iniciar o servidor."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import time

from config import (
    BASE_CFG_NAMES,
    ConfigError,
    Paths,
    RuntimeConfig,
    load_runtime_config,
    resolve_server_key,
)
from status import atomic_write_json

BASELINE_REQUIRED_DIRS = ("plutonium", "raw", "zone", "gamesettings", "recipes")
HEARTBEAT_NAME = "t6_watchdog_heartbeat.gsc"


def _default_log(message: str) -> None:
    print(f"[t6-prepare] {message}", flush=True)


def _err(message: str) -> ConfigError:
    return ConfigError(message)


def validate_game_dir(game_dir: str) -> None:
    if not os.path.isdir(game_dir):
        raise _err(f"diretório do jogo não encontrado: {game_dir} (monte os arquivos originais do BO2 em /game:ro)")
    if not os.access(game_dir, os.R_OK | os.X_OK):
        raise _err(f"diretório do jogo sem permissão de leitura/execução: {game_dir}")
    for sub in ("all", "english"):
        zone_dir = os.path.join(game_dir, "zone", sub)
        if not os.path.isdir(zone_dir):
            raise _err(f"arquivos do jogo incompletos: falta {zone_dir}")
        try:
            names = os.listdir(zone_dir)
        except OSError as exc:
            raise _err(f"não foi possível listar {zone_dir}: {exc.strerror or exc}") from None
        ff_files = sorted(name for name in names if name.lower().endswith(".ff"))
        if not ff_files:
            raise _err(f"arquivos do jogo incompletos: nenhum .ff em {zone_dir}")
        if not os.access(os.path.join(zone_dir, ff_files[0]), os.R_OK):
            raise _err(f"arquivo do jogo sem permissão de leitura: {zone_dir}/{ff_files[0]}")


def validate_storage_dist(dist_dir: str) -> None:
    if not os.path.isdir(dist_dir):
        raise _err(f"baseline do storage não encontrado: {dist_dir} (imagem inválida?)")
    for name in BASELINE_REQUIRED_DIRS:
        path = os.path.join(dist_dir, name)
        if not os.path.isdir(path):
            raise _err(f"baseline do storage incompleto: falta {path}")


def validate_shared_dir(shared_dir: str) -> bool:
    if not os.path.lexists(shared_dir):
        return False
    if not os.path.isdir(shared_dir):
        raise _err(f"/shared existe mas não é diretório: {shared_dir}")
    if not os.access(shared_dir, os.R_OK | os.X_OK):
        raise _err(f"/shared sem permissão de leitura: {shared_dir}")
    return True


def _ensure_dir(path: str, mode: int = 0o755) -> None:
    try:
        os.makedirs(path, mode=mode, exist_ok=True)
    except OSError as exc:
        raise _err(
            f"não foi possível criar diretório {path}: {exc.strerror or exc} "
            f"(uid={os.getuid()} gid={os.getgid()})"
        ) from None
    if not os.path.isdir(path):
        raise _err(f"caminho existe mas não é diretório: {path}")


def ensure_demos_dir(paths: Paths) -> str:
    """Garante /data/demos gravável pelo jogo, inclusive quando é bind externo."""
    demos_dir = os.path.join(paths.data_dir, "demos")
    _ensure_dir(demos_dir)
    real_data = os.path.realpath(paths.data_dir)
    real_demos = os.path.realpath(demos_dir)
    try:
        inside = os.path.commonpath([real_data, real_demos]) == real_data
    except ValueError:
        inside = False
    if not inside:
        raise _err(
            f"diretório de demos escapa de /data via symlink: {demos_dir} -> {real_demos}"
        )
    if not os.access(demos_dir, os.R_OK | os.W_OK | os.X_OK):
        raise _err(
            f"diretório de demos sem permissão de escrita: {demos_dir} "
            f"(uid={os.getuid()} gid={os.getgid()}); no host, crie demos/<id> "
            "com chown 1000:1000"
        )
    return demos_dir


def ensure_storage_link(paths: Paths) -> None:
    """Garante que <plutonium>/storage/t6 resolve para o /data da instância."""
    link = paths.storage_link
    expected = os.path.realpath(paths.data_dir)
    if os.path.islink(link):
        resolved = os.path.realpath(link)
        if resolved != expected:
            raise _err(
                f"{link} aponta para {resolved}, esperado {expected} "
                "(storage/t6 deve ser symlink para /data)"
            )
        return
    if os.path.lexists(link):
        raise _err(f"{link} existe e não é symlink; storage/t6 deve apontar para /data")
    try:
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(paths.data_dir, link)
    except OSError as exc:
        raise _err(
            f"não foi possível criar symlink {link} -> {paths.data_dir}: {exc.strerror or exc}"
        ) from None


def _atomic_symlink(target: str, link: str) -> None:
    parent = os.path.dirname(link)
    _ensure_dir(parent)
    tmp = f"{link}.tmp.{os.getpid()}"
    try:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        os.symlink(target, tmp)
        os.replace(tmp, link)
    except IsADirectoryError:
        raise _err(f"não foi possível substituir {link}: é um diretório") from None
    except OSError as exc:
        try:
            if os.path.lexists(tmp):
                os.unlink(tmp)
        except OSError:
            pass
        raise _err(f"não foi possível criar symlink {link} -> {target}: {exc.strerror or exc}") from None


def link_baseline(dist_dir: str, data_dir: str) -> tuple[int, int]:
    """Cria symlinks em /data para arquivos do baseline que ainda não existem."""
    created = 0
    existing = 0
    for root, dirs, files in os.walk(dist_dir, followlinks=False):
        dirs.sort()
        files.sort()
        for name in files:
            src = os.path.join(root, name)
            rel = os.path.relpath(src, dist_dir)
            dest = os.path.join(data_dir, rel)
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
            except OSError as exc:
                raise _err(
                    f"não foi possível criar diretório para {dest}: {exc.strerror or exc}"
                ) from None
            if os.path.lexists(dest):
                existing += 1
                continue
            try:
                os.symlink(src, dest)
            except OSError as exc:
                raise _err(
                    f"não foi possível criar symlink {dest} -> {src}: {exc.strerror or exc}"
                ) from None
            created += 1
    return created, existing


def link_active_cfg(config_file: str, data_dir: str) -> str:
    runtime_dir = os.path.join(data_dir, ".t6-runtime")
    _ensure_dir(runtime_dir)
    target = os.path.abspath(config_file)
    link = os.path.join(runtime_dir, "active.cfg")
    _atomic_symlink(target, link)
    return link


def copy_base_cfgs(config_dir: str, data_dir: str, log=_default_log) -> list[str]:
    """Copia CFGs base de /config para /data, onde o ``exec`` do T6 os procura."""
    copied: list[str] = []
    for name in BASE_CFG_NAMES:
        src = os.path.join(config_dir, name)
        if not os.path.isfile(src):
            continue
        dest = os.path.join(data_dir, name)
        if os.path.isdir(dest) and not os.path.islink(dest):
            raise _err(f"não foi possível copiar {src}: {dest} é diretório")
        try:
            with open(src, "rb") as handle:
                content = handle.read()
        except OSError as exc:
            raise _err(f"não foi possível ler {src}: {exc.strerror or exc}") from None
        current = None
        if os.path.isfile(dest):
            try:
                with open(dest, "rb") as handle:
                    current = handle.read()
            except OSError:
                current = None
        if current == content:
            continue
        tmp = f"{dest}.tmp.{os.getpid()}"
        try:
            with open(tmp, "wb") as handle:
                handle.write(content)
            os.chmod(tmp, 0o644)
            os.replace(tmp, dest)
        except OSError as exc:
            try:
                if os.path.lexists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass
            raise _err(
                f"não foi possível copiar {src} para {dest}: {exc.strerror or exc}"
            ) from None
        copied.append(name)
        log(f"config base: {name} copiado de {src} para {dest}")
    return copied


def ensure_heartbeat(paths: Paths, log=_default_log) -> str:
    if not os.path.isfile(paths.heartbeat_src):
        raise _err(f"heartbeat GSC não encontrado: {paths.heartbeat_src}")
    if not os.access(paths.heartbeat_src, os.R_OK):
        raise _err(f"heartbeat GSC sem permissão de leitura: {paths.heartbeat_src}")
    target = os.path.abspath(paths.heartbeat_src)
    link = os.path.join(paths.data_dir, "scripts", HEARTBEAT_NAME)
    if os.path.islink(link) and os.path.realpath(link) == os.path.realpath(target):
        return link
    if os.path.lexists(link):
        log(f"aviso: substituindo script reservado {link} pelo heartbeat da imagem")
    _atomic_symlink(target, link)
    return link


def link_shared(shared_dir: str, data_dir: str, log=_default_log) -> dict:
    """Expõe /shared/{scripts,gamesettings,mods} em /data sem sobrescrever dados do usuário."""
    counts = {"scripts": 0, "gamesettings": 0, "mods": 0, "kept": 0}
    if not os.path.isdir(shared_dir):
        return counts

    scripts_dir = os.path.join(shared_dir, "scripts")
    if os.path.isdir(scripts_dir):
        for root, dirs, files in os.walk(scripts_dir, followlinks=False):
            dirs.sort()
            files.sort()
            for name in files:
                if name == ".gitkeep":
                    continue
                src = os.path.join(root, name)
                rel = os.path.relpath(src, scripts_dir)
                if rel == HEARTBEAT_NAME:
                    log(f"aviso: ignorando {src} (nome reservado ao heartbeat do watchdog)")
                    counts["kept"] += 1
                    continue
                dest = os.path.join(data_dir, "scripts", rel)
                _ensure_dir(os.path.dirname(dest))
                if os.path.lexists(dest):
                    counts["kept"] += 1
                    continue
                try:
                    os.symlink(src, dest)
                except OSError as exc:
                    raise _err(
                        f"não foi possível criar symlink compartilhado {dest}: {exc.strerror or exc}"
                    ) from None
                counts["scripts"] += 1

    gamesettings_dir = os.path.join(shared_dir, "gamesettings")
    if os.path.isdir(gamesettings_dir):
        for root, dirs, files in os.walk(gamesettings_dir, followlinks=False):
            dirs.sort()
            files.sort()
            for name in files:
                if name == ".gitkeep":
                    continue
                src = os.path.join(root, name)
                rel = os.path.relpath(src, gamesettings_dir)
                dest = os.path.join(data_dir, "gamesettings", rel)
                _ensure_dir(os.path.dirname(dest))
                if os.path.lexists(dest):
                    counts["kept"] += 1
                    continue
                try:
                    os.symlink(src, dest)
                except OSError as exc:
                    raise _err(
                        f"não foi possível criar symlink compartilhado {dest}: {exc.strerror or exc}"
                    ) from None
                counts["gamesettings"] += 1

    mods_dir = os.path.join(shared_dir, "mods")
    if os.path.isdir(mods_dir):
        _ensure_dir(os.path.join(data_dir, "mods"))
        try:
            entries = sorted(os.listdir(mods_dir))
        except OSError as exc:
            raise _err(f"não foi possível listar {mods_dir}: {exc.strerror or exc}") from None
        for name in entries:
            src = os.path.join(mods_dir, name)
            if not os.path.isdir(src):
                continue
            dest_root = os.path.join(data_dir, "mods", name)
            if os.path.lexists(dest_root) and (
                os.path.islink(dest_root) or not os.path.isdir(dest_root)
            ):
                counts["kept"] += 1
                continue
            _ensure_dir(dest_root)
            # Symlink farm de arquivos (diretório local gravável): o mod
            # compartilhado pode ser usado como FS_GAME, cujos logs ficam em
            # /data/mods/<nome>/logs; nunca sobrescreve arquivos do usuário.
            for root, dirs, files in os.walk(src, followlinks=False):
                dirs.sort()
                files.sort()
                for filename in files:
                    if filename == ".gitkeep":
                        continue
                    src_file = os.path.join(root, filename)
                    rel = os.path.relpath(src_file, src)
                    dest = os.path.join(dest_root, rel)
                    _ensure_dir(os.path.dirname(dest))
                    if os.path.lexists(dest):
                        counts["kept"] += 1
                        continue
                    try:
                        os.symlink(src_file, dest)
                    except OSError as exc:
                        raise _err(
                            f"não foi possível criar symlink compartilhado {dest}: {exc.strerror or exc}"
                        ) from None
                    counts["mods"] += 1
    return counts


def ensure_log_path(runtime: RuntimeConfig, paths: Paths) -> None:
    parent = os.path.dirname(runtime.log_path)
    _ensure_dir(runtime.log_base_dir)
    _ensure_dir(parent)
    real_data = os.path.realpath(paths.data_dir)
    real_parent = os.path.realpath(parent)
    try:
        inside = os.path.commonpath([real_data, real_parent]) == real_data
    except ValueError:
        inside = False
    if not inside:
        raise _err(
            f"diretório do log escapa de /data via symlink: {parent} -> {real_parent}"
        )
    if not os.access(parent, os.W_OK | os.X_OK):
        raise _err(
            f"diretório do log sem permissão de escrita: {parent} "
            f"(uid={os.getuid()} gid={os.getgid()})"
        )


def prepare_wineprefix(paths: Paths, env: dict | None = None, log=_default_log) -> bool:
    """Inicializa o WINEPREFIX (wineboot -i) apenas quando ainda não pronto."""
    prefix = paths.wineprefix
    marker = os.path.join(prefix, ".t6-wineboot-ok")
    if os.path.isfile(marker):
        return False
    try:
        os.makedirs(prefix, exist_ok=True)
    except OSError as exc:
        raise _err(
            f"não foi possível criar WINEPREFIX {prefix}: {exc.strerror or exc} "
            f"(uid={os.getuid()} gid={os.getgid()})"
        ) from None
    source_env = os.environ if env is None else env
    wineboot = shutil.which("wineboot", path=source_env.get("PATH"))
    if not wineboot:
        raise _err("wineboot não encontrado no PATH (Wine instalado?)")
    child_env = dict(source_env)
    child_env.pop("DISPLAY", None)
    child_env.pop("WAYLAND_DISPLAY", None)
    child_env["WINEPREFIX"] = prefix
    child_env["WINEDEBUG"] = "-all"
    started = time.monotonic()
    try:
        result = subprocess.run(
            [wineboot, "-i"],
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
    except subprocess.TimeoutExpired:
        raise _err("wineboot -i excedeu 180s ao preparar o WINEPREFIX") from None
    except OSError as exc:
        raise _err(f"falha ao executar wineboot -i: {exc.strerror or exc}") from None
    if result.returncode != 0:
        tail = result.stdout.decode("utf-8", errors="replace")[-400:].strip()
        raise _err(f"wineboot -i falhou rc={result.returncode}: {tail}")
    try:
        with open(marker, "w", encoding="utf-8") as handle:
            handle.write("ok\n")
    except OSError as exc:
        raise _err(f"não foi possível gravar marcador do WINEPREFIX: {exc.strerror or exc}") from None
    elapsed = time.monotonic() - started
    log(f"WINEPREFIX inicializado em {prefix} ({elapsed:.1f}s)")
    return True


def prepare(
    env: dict,
    paths: Paths,
    *,
    run_wineboot: bool = True,
    log=_default_log,
) -> RuntimeConfig:
    """Executa toda a preparação; retorna a configuração efetiva."""
    runtime = load_runtime_config(env, paths)

    _key, lan_ignored_key = resolve_server_key(env)
    if lan_ignored_key:
        log("aviso: LAN_MODE ativo; SERVER_KEY/SERVER_KEY_FILE serão ignorados")

    validate_game_dir(paths.game_dir)
    validate_storage_dist(paths.storage_dist)
    has_shared = validate_shared_dir(paths.shared_dir)

    _ensure_dir(paths.run_dir, mode=0o700)
    try:
        os.chmod(paths.run_dir, 0o700)
    except OSError:
        pass
    _ensure_dir(paths.data_dir)
    demos_dir = ensure_demos_dir(paths)

    wine_bin = shutil.which("wine", path=env.get("PATH"))
    wineserver_bin = shutil.which("wineserver", path=env.get("PATH"))
    if not wine_bin:
        raise _err("wine não encontrado no PATH")
    if not wineserver_bin:
        raise _err("wineserver não encontrado no PATH")
    runtime.wine_bin = wine_bin
    runtime.wineserver_bin = wineserver_bin

    ensure_storage_link(paths)

    created, existing = link_baseline(paths.storage_dist, paths.data_dir)
    log(f"baseline: {created} symlink(s) criado(s), {existing} arquivo(s) já existente(s)")

    active_cfg = link_active_cfg(runtime.config_file, paths.data_dir)
    log(f"config ativa: {active_cfg} -> {os.path.abspath(runtime.config_file)}")

    copy_base_cfgs(paths.config_dir, paths.data_dir, log=log)

    heartbeat_link = ensure_heartbeat(paths, log=log)
    log(f"heartbeat: {heartbeat_link} -> {os.path.abspath(paths.heartbeat_src)}")

    if has_shared:
        counts = link_shared(paths.shared_dir, paths.data_dir, log=log)
        log(
            "compartilhados: "
            f"scripts={counts['scripts']} mods={counts['mods']} "
            f"gamesettings={counts['gamesettings']} preservados={counts['kept']}"
        )

    ensure_log_path(runtime, paths)

    if run_wineboot:
        prepare_wineprefix(paths, env=env, log=log)

    atomic_write_json(paths.runtime_file, runtime.to_runtime_dict(), mode=0o600)

    log(
        f"pronto: mode={runtime.mode} lan={int(runtime.lan_mode)} "
        f"fs_game={runtime.fs_game or '-'} porta={runtime.net_port} "
        f"log={runtime.log_path} demos={demos_dir}"
    )
    return runtime
