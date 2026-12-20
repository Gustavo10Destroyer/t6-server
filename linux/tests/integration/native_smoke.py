#!/usr/bin/env python3
"""Teste de integração nativa (Wine real + arquivos reais do BO2/Plutonium).

Não requer Docker. Valida o fluxo completo do supervisor/watchdog contra o
servidor Plutonium T6 real:

- preparação idempotente da instância (baseline T6ServerConfigs, symlinks);
- inicialização MP e ZM via Wine headless;
- heartbeat GSC -> watchdog -> status.json -> healthcheck;
- RCON status/map_rotate (transição LOADING_MAP -> HEALTHY);
- encerramento gracioso por SIGTERM (RCON quit);
- persistência/restart da mesma instância e rejeição de heartbeats antigos;
- FS_GAME + /shared (scripts, scripts de mod e gamesettings) com log no mod;
- crash do processo Wine -> UNHEALTHY/process_exit, exit 1 e limpeza Wine.

Uso típico (host Linux com Wine e assets já obtidos):

  python3 tests/integration/native_smoke.py \
      --game-dir /caminho/para/t6-game-server \
      --plutonium-src /tmp/.../plutonium-slim \
      --t6sc-dir /tmp/.../t6sc \
      --wineprefix /tmp/.../prefix \
      --work-dir /tmp/opencode/t6-native-run --keep

`--plutonium-src` deve conter bin/, games/ e storage/t6 (ou storage/t6.dist);
`--t6sc-dir` (opcional) contém gamesettings/*.cfg e recipes/mp/*.dsr.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUPERVISOR_MAIN = ROOT / "src" / "t6-supervisor" / "__main__.py"
HEALTHCHECK = ROOT / "src" / "healthcheck.py"
HEARTBEAT_GSC = ROOT / "src" / "heartbeat.gsc"

MP_CFG = """\
set sv_hostname "T6 Native MP"
set sv_maxclients 4
set g_log "logs/mp-native.log"
set g_logSync 2
set rcon_password "native-rcon-mp"
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
set sv_maprotation "execgts tdm.cfg map mp_turbine"
"""

ZM_CFG = """\
set sv_hostname "T6 Native ZM"
set sv_maxclients 4
set g_log "logs/zm-native.log"
set g_logSync 2
set rcon_password "native-rcon-zm"
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
set sv_maprotation "execgts zm_classic_transit.cfg map zm_transit"
"""

MOD_CFG = """\
set sv_hostname "T6 Native Mod"
set sv_maxclients 4
set g_log "logs/mod-native.log"
set g_logSync 2
set rcon_password "native-rcon-mod"
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
set sv_maprotation "execgts tdm.cfg map mp_turbine"
"""


def _link_or_copy(src: str, dst: str) -> None:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _copytree_hardlink(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, copy_function=_link_or_copy)


class Failure(RuntimeError):
    pass


def log(message: str) -> None:
    print(f"[native-smoke] {message}", flush=True)


def prepare_workspace(args) -> Path:
    work = Path(args.work_dir).resolve() if args.work_dir else Path(
        f"/tmp/opencode/t6-native-smoke-{os.getpid()}"
    ).resolve()
    if work.exists():
        if any(work.iterdir()):
            raise Failure(f"work-dir existente não está vazio: {work}")
    else:
        work.mkdir(parents=True)

    plutonium_src = Path(args.plutonium_src).resolve()
    dst = work / "plutonium"
    log(f"copiando Plutonium de {plutonium_src} para {dst}")
    shutil.copytree(plutonium_src, dst, symlinks=False)
    storage = dst / "storage"
    t6 = storage / "t6"
    dist = storage / "t6.dist"
    if t6.is_dir() and not t6.is_symlink():
        if dist.exists():
            shutil.rmtree(dist)
        t6.rename(dist)
    elif not dist.is_dir():
        raise Failure("plutonium-src precisa conter storage/t6 ou storage/t6.dist")

    if args.t6sc_dir:
        t6sc = Path(args.t6sc_dir).resolve()
        gs_src = t6sc / "gamesettings"
        rec_src = t6sc / "recipes" / "mp"
        gs_dst = dist / "gamesettings"
        rec_dst = dist / "recipes" / "mp"
        gs_dst.mkdir(parents=True, exist_ok=True)
        rec_dst.mkdir(parents=True, exist_ok=True)
        copied_gs = copied_rec = 0
        if gs_src.is_dir():
            for cfg in sorted(gs_src.glob("*.cfg")):
                shutil.copy2(cfg, gs_dst / cfg.name)
                copied_gs += 1
        if rec_src.is_dir():
            for dsr in sorted(rec_src.glob("*.dsr")):
                shutil.copy2(dsr, rec_dst / dsr.name)
                copied_rec += 1
        log(f"T6ServerConfigs mesclado: gamesettings={copied_gs} recipes={copied_rec}")
        if copied_gs == 0 or copied_rec == 0:
            raise Failure("t6sc-dir sem gamesettings/*.cfg ou recipes/mp/*.dsr")

    (work / "shared").mkdir(exist_ok=True)
    return work


def read_status(run_dir: Path) -> dict | None:
    try:
        return json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def tail(path: Path, limit: int = 2000) -> str:
    try:
        data = path.read_text(encoding="latin-1", errors="replace")
    except OSError:
        return ""
    return data[-limit:]


class Instance:
    def __init__(self, work: Path, name: str, mode: str, cfg_text: str,
                 game_dir: Path, wineprefix: str, extra_env: dict | None = None,
                 shared_dir: Path | None = None, fs_game: str | None = None):
        self.work = work
        self.name = name
        self.inst = work / name
        self.plutonium_dir = self.inst / "plutonium"
        self.config_dir = self.inst / "config"
        self.data_dir = self.inst / "data"
        self.run_dir = self.inst / "run"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        # Cada instância tem sua própria cópia da instalação (na imagem Docker
        # cada container tem /opt/plutonium próprio); hardlinks economizam disco.
        if not self.plutonium_dir.exists():
            _copytree_hardlink(self.work / "plutonium", self.plutonium_dir)
        self.log_file = self.inst / "supervisor.log"
        self.mode = mode
        self.game_dir = game_dir
        self.wineprefix = wineprefix
        self.shared_dir = shared_dir or (work / "shared")
        self.fs_game = fs_game
        (self.config_dir / "server.cfg").write_text(cfg_text, encoding="utf-8")
        self.log_rel = "logs/server.log"
        for line in cfg_text.splitlines():
            stripped = line.strip()
            if stripped.lower().startswith("set g_log "):
                self.log_rel = stripped.split(None, 2)[2].strip().strip('"')
                break
        self.extra_env = extra_env or {}
        self.proc: subprocess.Popen | None = None
        self._log_handle = None

    @property
    def status_file(self) -> Path:
        return self.run_dir / "status.json"

    @property
    def game_log(self) -> Path:
        if self.fs_game:
            base = self.data_dir.joinpath(*self.fs_game.split("/"))
        else:
            base = self.data_dir / "main"
        return base.joinpath(*self.log_rel.split("/"))

    def start(self) -> None:
        env = os.environ.copy()
        for name in (
            "DISPLAY", "WAYLAND_DISPLAY", "T6_MODE", "SERVER_CFG", "LAN_MODE",
            "SERVER_KEY", "SERVER_KEY_FILE", "FS_GAME", "HEARTBEAT_TIMEOUT",
            "STARTUP_TIMEOUT", "MAP_LOAD_TIMEOUT", "STOP_GRACE_PERIOD",
        ):
            env.pop(name, None)
        env.update(
            {
                "T6_MODE": self.mode,
                "SERVER_CFG": "server.cfg",
                "LAN_MODE": "1",
                "HEARTBEAT_TIMEOUT": "15",
                "STARTUP_TIMEOUT": "120",
                "MAP_LOAD_TIMEOUT": "60",
                "STOP_GRACE_PERIOD": "15",
            }
        )
        if self.fs_game:
            env["FS_GAME"] = self.fs_game
        env.update(self.extra_env)
        args = [
            sys.executable,
            "-u",
            str(SUPERVISOR_MAIN),
            "--plutonium-dir",
            str(self.plutonium_dir),
            "--data-dir",
            str(self.data_dir),
            "--config-dir",
            str(self.config_dir),
            "--game-dir",
            str(self.game_dir),
            "--shared-dir",
            str(self.shared_dir),
            "--run-dir",
            str(self.run_dir),
            "--heartbeat-src",
            str(HEARTBEAT_GSC),
            "--wineprefix",
            self.wineprefix,
        ]
        self._log_handle = open(self.log_file, "ab", buffering=0)
        self.proc = subprocess.Popen(
            args,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self._log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        log(f"{self.name}: supervisor iniciado pid={self.proc.pid} mode={self.mode}")

    def wait_state(self, states: tuple[str, ...], timeout: float) -> dict:
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise Failure(
                    f"{self.name}: supervisor saiu rc={self.proc.returncode} "
                    f"antes de {states}; log:\n{tail(self.log_file)}"
                )
            status = read_status(self.run_dir)
            if status is not None:
                last = status
                if status.get("state") in states:
                    return status
            time.sleep(0.1)
        raise Failure(
            f"{self.name}: timeout aguardando {states}; último status={last}; "
            f"log:\n{tail(self.log_file)}"
        )

    def stop_graceful(self, timeout: float = 30.0) -> int:
        assert self.proc is not None
        self.proc.send_signal(signal.SIGTERM)
        rc = self.proc.wait(timeout=timeout)
        final = read_status(self.run_dir)
        if rc != 0:
            raise Failure(f"{self.name}: SIGTERM retornou rc={rc}; log:\n{tail(self.log_file)}")
        if not final or final.get("state") != "STOPPING" or final.get("reason") != "signal":
            raise Failure(f"{self.name}: status final inesperado: {final}")
        if final.get("exit_code") != 0:
            raise Failure(f"{self.name}: exit_code final inesperado: {final.get('exit_code')}")
        log(f"{self.name}: encerrado graciosamente (exit 0, estado STOPPING)")
        return rc

    def close(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.send_signal(signal.SIGTERM)
                self.proc.wait(timeout=10)
            except Exception:
                try:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
                except Exception:
                    pass
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except OSError:
                pass


def rcon(port: int, password: str, command: str, timeout: float = 8.0) -> str:
    """Envia RCON e aguarda a primeira resposta (o jogo pode ter hitch > 1 s
    logo após carregar o mapa); depois drena pacotes até 0,2 s de silêncio."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    payload = b"\xff\xff\xff\xffrcon " + password.encode() + b" " + command.encode() + b"\x00"
    chunks = []
    deadline = time.monotonic() + timeout
    try:
        sock.sendto(payload, ("127.0.0.1", port))
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining if not chunks else min(0.2, remaining))
            try:
                data, _ = sock.recvfrom(65535)
            except socket.timeout:
                break
            chunks.append(data)
    finally:
        sock.close()
    return b"".join(chunks).decode("latin-1", errors="replace")


def run_healthcheck(status_file: Path, expect_ok: bool) -> str:
    result = subprocess.run(
        [sys.executable, str(HEALTHCHECK), "--status-file", str(status_file)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if expect_ok and result.returncode != 0:
        raise Failure(f"healthcheck deveria passar: rc={result.returncode} {result.stderr.strip()}")
    if not expect_ok and result.returncode == 0:
        raise Failure(f"healthcheck deveria falhar: {result.stdout.strip()}")
    return (result.stdout or result.stderr).strip()


def processes_for_prefix(prefix: str) -> list[tuple[int, str]]:
    needle = f"WINEPREFIX={prefix}".encode()
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f"/proc/{pid}/environ", "rb") as handle:
                env_data = handle.read()
            if needle not in env_data.split(b"\x00"):
                continue
            with open(f"/proc/{pid}/comm", "r", encoding="utf-8") as handle:
                comm = handle.read().strip()
            found.append((pid, comm))
        except OSError:
            continue
    return found


def wait_no_wine(prefix: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        left = processes_for_prefix(prefix)
        if not left:
            return
        time.sleep(0.2)
    raise Failure(f"processos Wine remanescentes para {prefix}: {processes_for_prefix(prefix)}")


def wait_log_contains(path: Path, needle: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and needle in path.read_text(encoding="latin-1", errors="replace"):
            return
        time.sleep(0.2)
    raise Failure(f"log {path} não contém {needle!r}; final:\n{tail(path)}")


def scenario_mp(args, work: Path) -> None:
    inst = Instance(work, "mp", "t6mp", MP_CFG, Path(args.game_dir), args.wineprefix)
    try:
        inst.start()
        status = inst.wait_state(("HEALTHY",), args.startup_timeout)
        log(f"mp: HEALTHY pid={status['pid']} heartbeat={status['last_heartbeat']}")
        if status.get("map_changes") != 0:
            raise Failure(f"mp: map_changes inicial deveria ser 0: {status}")
        if not (status.get("last_heartbeat") or {}).get("sequence", 0) >= 1:
            raise Failure(f"mp: heartbeat inválido: {status}")
        msg = run_healthcheck(inst.status_file, True)
        log(f"mp: healthcheck ok: {msg}")

        reply = rcon(4976, "native-rcon-mp", "status")
        log(f"mp: rcon status bytes={len(reply)}")
        if "mp_turbine" not in reply.lower():
            raise Failure(f"mp: resposta RCON status inesperada: {reply!r}")
        wait_log_contains(inst.game_log, "T6_WATCHDOG_HEARTBEAT", 10)
        wait_log_contains(inst.game_log, "InitGame:", 10)

        # map_rotate: LOADING_MAP -> HEALTHY, sequência reinicia em 1.
        before_changes = status.get("map_changes", 0)
        before_log_size = inst.game_log.stat().st_size
        rotate = rcon(4976, "native-rcon-mp", "map_rotate")
        log(f"mp: rcon map_rotate bytes={len(rotate)}")
        deadline = time.monotonic() + args.map_timeout
        saw_loading = False
        while time.monotonic() < deadline:
            st = read_status(inst.run_dir)
            if st and st.get("state") == "LOADING_MAP":
                saw_loading = True
            if st and st.get("state") == "HEALTHY" and st.get("map_changes", 0) > before_changes:
                status = st
                break
            if inst.proc.poll() is not None:
                raise Failure(f"mp: supervisor saiu durante map_rotate; log:\n{tail(inst.log_file)}")
            time.sleep(0.05)
        else:
            raise Failure(f"mp: timeout no map_rotate; status={read_status(inst.run_dir)}")
        log(f"mp: map_rotate concluído (viu LOADING_MAP={saw_loading}) status={status['last_heartbeat']}")
        new_log = inst.game_log.read_bytes()[before_log_size:].decode("latin-1", errors="replace")
        if "ShutdownGame:" not in new_log:
            raise Failure(f"mp: log do map_rotate sem ShutdownGame: {new_log[-500:]!r}")
        if not any(line.rstrip().endswith("T6_WATCHDOG_HEARTBEAT 1") for line in new_log.splitlines()):
            raise Failure(f"mp: sequência não reiniciou em 1 após mapa: {new_log[-500:]!r}")
        run_healthcheck(inst.status_file, True)

        size_before_restart = inst.game_log.stat().st_size
        prefix_before_restart = inst.game_log.read_bytes()[:size_before_restart]
        inst.stop_graceful()
        run_healthcheck(inst.status_file, False)
        wait_no_wine(args.wineprefix)
        log("mp: sem processos Wine remanescentes após encerramento")

        # Restart na mesma instância: dados/log persistem, heartbeats antigos
        # são ignorados e novo heartbeat torna o servidor HEALTHY.
        inst.start()
        status2 = inst.wait_state(("HEALTHY",), args.startup_timeout)
        log(f"mp restart: HEALTHY pid={status2['pid']} heartbeat={status2['last_heartbeat']}")
        if status2["pid"] == status["pid"]:
            raise Failure("mp restart: PID não mudou")
        if inst.game_log.stat().st_size <= size_before_restart:
            raise Failure("mp restart: log não foi anexado")
        if inst.game_log.read_bytes()[:size_before_restart] != prefix_before_restart:
            raise Failure("mp restart: conteúdo antigo do log alterado")
        run_healthcheck(inst.status_file, True)
        inst.stop_graceful()
        wait_no_wine(args.wineprefix)
    finally:
        inst.close()


def scenario_zm(args, work: Path) -> None:
    inst = Instance(work, "zm", "t6zm", ZM_CFG, Path(args.game_dir), args.wineprefix)
    try:
        inst.start()
        status = inst.wait_state(("HEALTHY",), args.startup_timeout)
        log(f"zm: HEALTHY pid={status['pid']} heartbeat={status['last_heartbeat']}")
        run_healthcheck(inst.status_file, True)
        reply = rcon(4976, "native-rcon-zm", "status")
        log(f"zm: rcon status bytes={len(reply)}")
        if "zm_transit" not in reply.lower():
            raise Failure(f"zm: resposta RCON status inesperada: {reply!r}")
        wait_log_contains(inst.game_log, "T6_WATCHDOG_HEARTBEAT", 10)
        inst.stop_graceful()
        run_healthcheck(inst.status_file, False)
        wait_no_wine(args.wineprefix)
    finally:
        inst.close()


def scenario_mod(args, work: Path) -> None:
    shared = work / "shared"
    shared_script = shared / "scripts" / "t6_shared_probe.gsc"
    shared_script.parent.mkdir(parents=True, exist_ok=True)
    shared_script.write_text(
        'main()\n{\n}\n\ninit()\n{\n    LogPrint("T6_SHARED_SCRIPT_OK\\n");\n}\n',
        encoding="ascii",
    )
    mod_name = "t6probe"
    shared_mod_script = shared / "mods" / mod_name / "scripts" / "t6_mod_probe.gsc"
    shared_mod_script.parent.mkdir(parents=True, exist_ok=True)
    shared_mod_script.write_text(
        'main()\n{\n}\n\ninit()\n{\n    LogPrint("T6_SHARED_MOD_SCRIPT_OK\\n");\n}\n',
        encoding="ascii",
    )
    shared_cfg = shared / "gamesettings" / "custom_probe.cfg"
    shared_cfg.parent.mkdir(parents=True, exist_ok=True)
    shared_cfg.write_text("// gamesettings compartilhado de teste\n", encoding="utf-8")

    inst = Instance(
        work,
        "mod",
        "t6mp",
        MOD_CFG,
        Path(args.game_dir),
        args.wineprefix,
        shared_dir=shared,
        fs_game=f"mods/{mod_name}",
    )
    try:
        inst.start()
        status = inst.wait_state(("HEALTHY",), args.startup_timeout)
        log(f"mod: HEALTHY pid={status['pid']} heartbeat={status['last_heartbeat']}")
        expected_log = inst.data_dir / "mods" / mod_name / "logs" / "mod-native.log"
        if inst.game_log != expected_log or status.get("log_path") != str(expected_log):
            raise Failure(
                f"mod: log deveria estar em {expected_log}; "
                f"status.log_path={status.get('log_path')!r}"
            )
        data_script = inst.data_dir / "scripts" / "t6_shared_probe.gsc"
        data_mod_script = inst.data_dir / "mods" / mod_name / "scripts" / "t6_mod_probe.gsc"
        data_cfg = inst.data_dir / "gamesettings" / "custom_probe.cfg"
        for dest, src in (
            (data_script, shared_script),
            (data_mod_script, shared_mod_script),
            (data_cfg, shared_cfg),
        ):
            if not dest.is_symlink() or dest.resolve() != src.resolve():
                raise Failure(f"mod: symlink compartilhado inválido: {dest} -> {src}")
        heartbeat = inst.data_dir / "scripts" / "t6_watchdog_heartbeat.gsc"
        if not heartbeat.is_symlink() or heartbeat.resolve() != HEARTBEAT_GSC.resolve():
            raise Failure(f"mod: heartbeat inválido: {heartbeat}")
        wait_log_contains(inst.game_log, "T6_SHARED_SCRIPT_OK", 15)
        wait_log_contains(inst.game_log, "T6_SHARED_MOD_SCRIPT_OK", 15)
        wait_log_contains(inst.game_log, "T6_WATCHDOG_HEARTBEAT", 10)
        msg = run_healthcheck(inst.status_file, True)
        log(f"mod: healthcheck ok: {msg}")
        reply = rcon(4976, "native-rcon-mod", "status")
        log(f"mod: rcon status bytes={len(reply)}")
        if "mp_turbine" not in reply.lower():
            raise Failure(f"mod: resposta RCON status inesperada: {reply!r}")
        log(
            "mod: scripts compartilhados (raiz e mod) carregados; "
            f"gamesettings linkado; log={inst.game_log}"
        )
        inst.stop_graceful()
        run_healthcheck(inst.status_file, False)
        wait_no_wine(args.wineprefix)
    finally:
        inst.close()


def scenario_crash(args, work: Path) -> None:
    inst = Instance(work, "crash", "t6mp", MP_CFG, Path(args.game_dir), args.wineprefix)
    try:
        inst.start()
        status = inst.wait_state(("HEALTHY",), args.startup_timeout)
        log(f"crash: HEALTHY pid={status['pid']}; enviando SIGKILL ao processo Wine")
        os.kill(int(status["pid"]), signal.SIGKILL)
        rc = inst.proc.wait(timeout=30)
        final = read_status(inst.run_dir)
        log(f"crash: supervisor rc={rc} status={final.get('state')}/{final.get('reason')}")
        if rc != 1:
            raise Failure(f"crash: esperado rc=1, obtido {rc}; log:\n{tail(inst.log_file)}")
        if not final or final.get("state") != "UNHEALTHY" or final.get("reason") != "process_exit":
            raise Failure(f"crash: status final inesperado: {final}")
        if final.get("exit_code") in (None, 0):
            raise Failure(f"crash: exit_code inesperado: {final.get('exit_code')}")
        run_healthcheck(inst.status_file, False)
        wait_no_wine(args.wineprefix)
        log("crash: nenhum processo Wine remanescente após falha")
    finally:
        inst.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game-dir", required=True)
    parser.add_argument("--plutonium-src", required=True)
    parser.add_argument("--t6sc-dir", default=None)
    parser.add_argument("--wineprefix", required=True)
    parser.add_argument("--work-dir", default=None)
    parser.add_argument("--scenarios", default="mp,zm,mod,crash", help="lista separada por vírgula: mp,zm,mod,crash")
    parser.add_argument("--startup-timeout", type=float, default=150.0)
    parser.add_argument("--map-timeout", type=float, default=90.0)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args(argv)
    args.game_dir = str(Path(args.game_dir).resolve())
    args.wineprefix = str(Path(args.wineprefix).resolve())
    if not os.access(args.game_dir, os.R_OK | os.X_OK):
        print(f"game-dir inacessível: {args.game_dir}", file=sys.stderr)
        return 2

    work = prepare_workspace(args)
    log(f"workspace: {work}")
    scenarios = {name.strip() for name in args.scenarios.split(",") if name.strip()}
    failure = None
    try:
        if "mp" in scenarios:
            scenario_mp(args, work)
        if "zm" in scenarios:
            scenario_zm(args, work)
        if "mod" in scenarios:
            scenario_mod(args, work)
        if "crash" in scenarios:
            scenario_crash(args, work)
    except Exception as exc:
        failure = exc
        print(f"[native-smoke] FALHA: {exc}", file=sys.stderr, flush=True)
        subprocess.run(
            ["wineserver", "-k"],
            env=dict(os.environ, WINEPREFIX=args.wineprefix),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    finally:
        if failure is None and not args.keep:
            shutil.rmtree(work, ignore_errors=True)
        elif failure is not None:
            print(f"[native-smoke] workspace preservado para diagnóstico: {work}", file=sys.stderr)
    if failure is None:
        log("TODOS OS CENÁRIOS PASSARAM")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
