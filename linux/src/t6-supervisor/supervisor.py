"""Supervisor do servidor Plutonium T6 (sem loop interno de restart)."""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import time

from config import ConfigError, Paths, RuntimeConfig, resolve_server_key
from status import atomic_write_json, build_payload
from watchdog import Watchdog

RCON_QUIT = b"\xff\xff\xff\xffrcon %s quit\0"
RCON_QUIT_RETRY = 0.5  # T6 limita RCON por IP (~0,5 s) e UDP pode perder pacotes


def log(message: str) -> None:
    print(f"[t6-supervisor] {message}", flush=True)


def build_command(runtime: RuntimeConfig, paths: Paths, env: dict) -> list[str]:
    """Monta o comando validado em E5/E6/E9/E10."""
    key, _ignored = resolve_server_key(env)
    wine = runtime.wine_bin or shutil.which("wine", path=env.get("PATH")) or "wine"
    game_win = "Z:" + os.path.abspath(paths.game_dir).replace("/", "\\")
    cmd = [
        wine,
        "bin/plutonium-bootstrapper-win32.exe",
        runtime.mode,
        game_win,
        "-dedicated",
    ]
    if runtime.lan_mode:
        cmd.append("-lan")
    else:
        cmd.extend(["-key", key or ""])
    if runtime.fs_game:
        cmd.extend(["+set", "fs_game", runtime.fs_game])
    cmd.extend(
        [
            "+set",
            "net_port",
            str(runtime.net_port),
            "+exec",
            ".t6-runtime/active.cfg",
            "+map_rotate",
        ]
    )
    return cmd


def build_child_env(runtime: RuntimeConfig, paths: Paths, env: dict) -> dict:
    """Ambiente do processo Wine, sem segredos e sem variáveis gráficas."""
    child = dict(env)
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "SERVER_KEY", "SERVER_KEY_FILE"):
        child.pop(name, None)
    child["WINEPREFIX"] = paths.wineprefix
    child["WINEDEBUG"] = "-all"
    return child


def send_rcon_quit(port: int, password: str, timeout: float = 0.25) -> bool:
    """Envia RCON quit via UDP em 127.0.0.1; não depende da resposta."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout)
        payload = RCON_QUIT % password.encode("utf-8")
        sock.sendto(payload, ("127.0.0.1", int(port)))
        try:
            sock.recvfrom(4096)
        except (socket.timeout, OSError):
            pass
        return True
    except OSError:
        return False
    finally:
        sock.close()


class Supervisor:
    """Executa o servidor, acompanha o watchdog e publica status.json."""

    def __init__(
        self,
        runtime: RuntimeConfig,
        paths: Paths,
        env: dict | None = None,
        *,
        status_interval: float = 1.0,
        poll_interval: float = 0.2,
        force_wait: float = 2.0,
        popen_factory=subprocess.Popen,
        rcon_sender=send_rcon_quit,
        monotonic=time.monotonic,
        wall=time.time,
        wineboot_cleaner=None,
        rcon_retry_interval: float = RCON_QUIT_RETRY,
    ) -> None:
        self.runtime = runtime
        self.paths = paths
        self.env = dict(os.environ if env is None else env)
        self.status_interval = float(status_interval)
        self.poll_interval = float(poll_interval)
        self.force_wait = float(force_wait)
        self.rcon_retry_interval = max(0.01, float(rcon_retry_interval))
        self._popen = popen_factory
        self._rcon_sender = rcon_sender
        self._mono = monotonic
        self._wall = wall
        self._wineboot_cleaner = wineboot_cleaner

        self.proc = None
        self.exit_code: int | None = None
        self._stop_requested = False
        self._stop_signal: int | None = None
        self._last_snapshot: dict | None = None
        self._last_publish_mono = 0.0
        self._started_wall = self._wall()

    # ------------------------------------------------------------------ sinais
    def _handle_signal(self, signum: int, _frame) -> None:
        self._stop_requested = True
        self._stop_signal = signum

    # ------------------------------------------------------------------ status
    def _publish(
        self,
        snapshot: dict,
        *,
        state: str | None = None,
        reason: str | None = None,
        exit_code: int | None = None,
    ) -> None:
        now = self._mono()
        payload = build_payload(
            snapshot=snapshot,
            state=state,
            reason=reason,
            pid=self.proc.pid if self.proc is not None else None,
            exit_code=exit_code if exit_code is not None else self.exit_code,
            mode=self.runtime.mode,
            net_port=self.runtime.net_port,
            log_path=self.runtime.log_path,
            timeouts=self.runtime.timeouts.to_dict(),
            started_wall=self._started_wall,
            updated_wall=self._wall(),
        )
        try:
            atomic_write_json(self.paths.status_file, payload, mode=0o644)
        except OSError as exc:
            log(f"falha ao publicar status.json: {exc.strerror or exc}")
        self._last_publish_mono = now

    # ------------------------------------------------------------------ limpeza
    def _cleanup_wineserver(self) -> None:
        if self._wineboot_cleaner is not None:
            try:
                self._wineboot_cleaner()
            except Exception:  # pragma: no cover - limpeza best-effort
                pass
            return
        wineserver = self.runtime.wineserver_bin or shutil.which(
            "wineserver", path=self.env.get("PATH")
        )
        if not wineserver:
            return
        env = dict(self.env)
        env["WINEPREFIX"] = self.paths.wineprefix
        try:
            subprocess.run(
                [wineserver, "-k"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5.0,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass

    def _signal_group(self, sig: int) -> None:
        if self.proc is None:
            return
        try:
            os.killpg(self.proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            try:
                self.proc.send_signal(sig)
            except (ProcessLookupError, OSError):
                pass

    def _wait_exit(self, deadline_mono: float | None, on_tick=None) -> int | None:
        while True:
            rc = self.proc.poll()
            if rc is not None:
                return rc
            now = self._mono()
            if deadline_mono is not None and now >= deadline_mono:
                return None
            if on_tick is not None:
                on_tick()
            remaining = self.poll_interval
            if deadline_mono is not None:
                remaining = min(remaining, max(0.01, deadline_mono - now))
            time.sleep(remaining)

    def _shutdown(self, snapshot: dict, *, try_rcon_quit: bool, publish_state: str | None, publish_reason: str | None) -> bool:
        """Encerra o servidor: RCON quit (opcional), espera, SIGTERM, SIGKILL, wineserver -k.

        Retorna True se o processo saiu durante o período de graça (sem fallback).
        """
        graceful = False

        def tick() -> None:
            if publish_state is not None:
                self._publish(snapshot, state=publish_state, reason=publish_reason)

        grace_deadline = self._mono() + self.runtime.timeouts.stop_grace
        rc: int | None = self.proc.poll()
        if rc is None and try_rcon_quit:
            # Reenvia o RCON quit durante todo o período de graça: o T6 aplica
            # rate-limit por IP (~0,5 s) mesmo em loopback (rcon_localhost_bypass 0)
            # e o UDP pode descartar pacotes. Para no primeiro encerramento.
            while rc is None and self._mono() < grace_deadline:
                ok = self._rcon_sender(self.runtime.net_port, self.runtime.rcon_password)
                if not ok:
                    log("aviso: falha ao enviar RCON quit (UDP indisponível)")
                    break
                rc = self._wait_exit(
                    min(grace_deadline, self._mono() + self.rcon_retry_interval),
                    on_tick=tick,
                )
        if rc is None:
            rc = self._wait_exit(grace_deadline, on_tick=tick)
        graceful = rc is not None

        if self.proc.poll() is None:
            log("período de graça esgotado; enviando SIGTERM ao grupo do processo")
            self._signal_group(signal.SIGTERM)
            deadline = self._mono() + self.force_wait
            self._wait_exit(deadline, on_tick=tick)

        if self.proc.poll() is None:
            log("processo não encerrou após SIGTERM; enviando SIGKILL")
            self._signal_group(signal.SIGKILL)
            self._wait_exit(self._mono() + self.force_wait, on_tick=tick)

        rc = self.proc.poll()
        if rc is None:
            try:
                self.proc.kill()
            except OSError:
                pass
            try:
                rc = self.proc.wait(timeout=self.force_wait)
            except (subprocess.TimeoutExpired, OSError):
                rc = None
        self.exit_code = rc
        self._cleanup_wineserver()
        return graceful

    # ------------------------------------------------------------------ execução
    def run(self) -> int:
        paths = self.paths
        runtime = self.runtime
        try:
            cmd = build_command(runtime, paths, self.env)
        except ConfigError as exc:
            log(f"erro de configuração: {exc}")
            return 1
        child_env = build_child_env(runtime, paths, self.env)

        old_handlers = {}
        for sig in (signal.SIGTERM, signal.SIGINT):
            old_handlers[sig] = signal.signal(sig, self._handle_signal)

        watchdog = Watchdog(
            runtime.log_path,
            startup_timeout=runtime.timeouts.startup,
            heartbeat_timeout=runtime.timeouts.heartbeat,
            map_load_timeout=runtime.timeouts.map_load,
            monotonic=self._mono,
            wall=self._wall,
        )
        self._started_wall = self._wall()

        try:
            try:
                self.proc = self._popen(
                    cmd,
                    cwd=paths.plutonium_dir,
                    env=child_env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except OSError as exc:
                snap = watchdog.snapshot()
                self._publish(snap, state="UNHEALTHY", reason="spawn_error", exit_code=127)
                log(f"falha ao iniciar Wine/Plutonium: {exc.strerror or exc}")
                return 1

            log(
                f"servidor iniciado pid={self.proc.pid} mode={runtime.mode} "
                f"lan={int(runtime.lan_mode)} fs_game={runtime.fs_game or '-'} "
                f"porta={runtime.net_port} log={runtime.log_path}"
            )

            snapshot = watchdog.snapshot()
            self._last_snapshot = snapshot
            self._publish(snapshot)

            while True:
                if self._stop_requested:
                    return self._handle_stop(watchdog, snapshot)
                if self._stop_signal is not None:  # pragma: no cover - defensivo
                    return self._handle_stop(watchdog, snapshot)

                rc = self.proc.poll()
                if rc is not None:
                    watchdog.stop("process_exit")
                    self.exit_code = rc
                    snap = watchdog.snapshot()
                    self._publish(snap, state="UNHEALTHY", reason="process_exit", exit_code=rc)
                    log(f"processo encerrado inesperadamente rc={rc}")
                    self._cleanup_wineserver()
                    return 1

                snapshot = watchdog.poll()
                changed = (
                    self._last_snapshot is None
                    or snapshot["state"] != self._last_snapshot["state"]
                    or snapshot["reason"] != self._last_snapshot["reason"]
                )
                if changed:
                    if snapshot["state"] != (self._last_snapshot or {}).get("state"):
                        log(f"estado: {snapshot['state']} motivo={snapshot['reason']}")

                if watchdog.is_terminal_failure:
                    log(f"falha detectada pelo watchdog: {snapshot['reason']}")
                    self._publish(snapshot, state="UNHEALTHY", reason=snapshot["reason"])
                    self._shutdown(
                        snapshot,
                        try_rcon_quit=True,
                        publish_state="UNHEALTHY",
                        publish_reason=snapshot["reason"],
                    )
                    snap = watchdog.snapshot()
                    self._publish(snap, state="UNHEALTHY", reason=snap["reason"])
                    log(
                        f"servidor encerrado após falha (motivo={snap['reason']} "
                        f"rc={self.exit_code})"
                    )
                    return 1

                now = self._mono()
                if changed or (now - self._last_publish_mono) >= self.status_interval:
                    self._publish(snapshot)
                self._last_snapshot = snapshot
                time.sleep(self.poll_interval)
        finally:
            if self.proc is not None and self.proc.poll() is None:
                try:
                    self._signal_group(signal.SIGKILL)
                except OSError:
                    pass
            for sig, handler in old_handlers.items():
                signal.signal(sig, handler)

    def _handle_stop(self, watchdog: Watchdog, snapshot: dict) -> int:
        signame = signal.Signals(self._stop_signal).name if self._stop_signal else "SIGTERM"
        log(f"sinal {signame} recebido; encerrando servidor")
        watchdog.stop("signal")
        snapshot = watchdog.snapshot()
        self._publish(snapshot, state="STOPPING", reason="signal")
        graceful = self._shutdown(
            snapshot,
            try_rcon_quit=True,
            publish_state="STOPPING",
            publish_reason="signal",
        )
        snapshot = watchdog.snapshot()
        self._publish(snapshot, state="STOPPING", reason="signal", exit_code=self.exit_code)
        log(
            f"servidor encerrado ({'gracioso' if graceful else 'forçado'}); "
            f"rc={self.exit_code}"
        )
        return 0


def run_supervisor(
    runtime: RuntimeConfig,
    paths: Paths,
    env: dict | None = None,
    **kwargs,
) -> int:
    return Supervisor(runtime, paths, env, **kwargs).run()
