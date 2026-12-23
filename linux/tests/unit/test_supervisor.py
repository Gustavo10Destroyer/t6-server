import contextlib
import io
import os
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from support import make_fake_wine, read_json, setup_instance

import prepare as prepare_mod
from config import ConfigError, load_runtime_config
from supervisor import Supervisor, build_child_env, build_command, send_rcon_quit


def wait_for_state_and_signal(root: Path, target_state: str, result: list, stop: threading.Event):
    """Thread auxiliar: aguarda o estado no status.json e envia SIGTERM ao teste."""
    status_file = root / "run" / "status.json"
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline and not stop.is_set():
        try:
            payload = read_json(status_file)
            if payload.get("state") == target_state:
                result.append(payload)
                os.kill(os.getpid(), signal.SIGTERM)
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.02)


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.paths, self.base_env = setup_instance(self.root)
        self.log_path = self.root / "data" / "main" / "logs" / "test.log"
        self.trigger = self.root / "quit.trigger"
        self.cleaner_calls = 0
        self.rcon_calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def cleaner(self):
        self.cleaner_calls += 1

    def sender_no_trigger(self, port, password):
        self.rcon_calls.append((port, password))
        return True

    def sender_with_trigger(self, port, password):
        self.rcon_calls.append((port, password))
        self.trigger.write_text("quit", encoding="utf-8")
        return True

    def prepare(self, extra_env=None, sender=None, **supervisor_kwargs):
        env = dict(self.base_env)
        env.update(
            {
                "T6_TEST_FAKE_LOG": str(self.log_path),
                "T6_TEST_QUIT_TRIGGER": str(self.trigger),
            }
        )
        if extra_env:
            env.update(extra_env)
        logs: list[str] = []
        runtime = prepare_mod.prepare(
            env, self.paths, run_wineboot=False, log=logs.append
        )
        kwargs = {
            "status_interval": 0.05,
            "poll_interval": 0.02,
            "force_wait": 0.5,
            "rcon_sender": sender or self.sender_no_trigger,
            "wineboot_cleaner": self.cleaner,
        }
        kwargs.update(supervisor_kwargs)
        sup = Supervisor(runtime, self.paths, env, **kwargs)
        return sup, runtime, env

    def run_captured(self, sup):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sup.run()
        return rc, out.getvalue()

    def status(self):
        return read_json(Path(self.paths.status_file))

    def test_build_command_and_child_env(self):
        env = dict(self.base_env)
        env.pop("LAN_MODE", None)
        env["SERVER_KEY"] = "chave-secreta"
        env["FS_GAME"] = "mods/testmod"
        runtime = load_runtime_config(env, self.paths)
        runtime.wine_bin = "/usr/bin/wine"
        cmd = build_command(runtime, self.paths, env)
        game_win = "Z:" + str(self.paths.game_dir).replace("/", "\\")
        self.assertEqual(
            cmd,
            [
                "/usr/bin/wine",
                "bin/plutonium-bootstrapper-win32.exe",
                runtime.mode,
                game_win,
                "-dedicated",
                "-key",
                "chave-secreta",
                "+set",
                "fs_game",
                "mods/testmod",
                "+set",
                "net_port",
                "4976",
                "+exec",
                ".t6-runtime/active.cfg",
                "+map_rotate",
            ],
        )

        lan_env = dict(self.base_env, SERVER_KEY="ignorada", FS_GAME="mods/testmod")
        lan_runtime = load_runtime_config(lan_env, self.paths)
        lan_runtime.wine_bin = "/usr/bin/wine"
        lan_cmd = build_command(lan_runtime, self.paths, lan_env)
        self.assertIn("-lan", lan_cmd)
        self.assertNotIn("-key", lan_cmd)
        self.assertNotIn("ignorada", " ".join(lan_cmd))

        child_env = build_child_env(
            runtime,
            self.paths,
            {
                "PATH": "/usr/bin",
                "DISPLAY": ":0",
                "WAYLAND_DISPLAY": "wayland-0",
                "SERVER_KEY": "chave-secreta",
                "SERVER_KEY_FILE": "/run/secrets/key",
                "EXTRA": "mantido",
            },
        )
        for name in ("DISPLAY", "WAYLAND_DISPLAY", "SERVER_KEY", "SERVER_KEY_FILE"):
            self.assertNotIn(name, child_env)
        self.assertEqual(child_env["WINEPREFIX"], self.paths.wineprefix)
        self.assertEqual(child_env["WINEDEBUG"], "-all")
        self.assertEqual(child_env["EXTRA"], "mantido")

        missing = dict(env)
        missing.pop("SERVER_KEY")
        with self.assertRaises(ConfigError):
            build_command(runtime, self.paths, missing)

    def test_custom_net_port_in_command(self):
        env = dict(self.base_env, NET_PORT="4999")
        runtime = load_runtime_config(env, self.paths)
        runtime.wine_bin = "/usr/bin/wine"
        cmd = build_command(runtime, self.paths, env)
        idx = cmd.index("net_port")
        self.assertEqual(cmd[idx + 1], "4999")
        self.assertNotIn("4976", cmd)

    def test_custom_net_port_graceful_stop_and_status(self):
        sup, runtime, env = self.prepare(
            {
                "T6_TEST_FAKE_MODE": "healthy",
                "LAN_MODE": "1",
                "NET_PORT": "4999",
                "STOP_GRACE_PERIOD": "1.5",
                "HEARTBEAT_TIMEOUT": "2",
                "STARTUP_TIMEOUT": "2",
            },
            sender=self.sender_with_trigger,
        )
        result: list = []
        stop = threading.Event()
        thread = threading.Thread(
            target=wait_for_state_and_signal,
            args=(self.root, "HEALTHY", result, stop),
            daemon=True,
        )
        thread.start()
        try:
            rc, output = self.run_captured(sup)
        finally:
            stop.set()
            thread.join(timeout=1.0)
        self.assertEqual(rc, 0)
        self.assertTrue(result, "status nunca chegou a HEALTHY")
        self.assertEqual(self.rcon_calls, [(4999, "senha-teste")])
        self.assertIn("porta=4999", output)
        self.assertIn("gracioso", output)
        final = self.status()
        self.assertEqual(final["net_port"], 4999)
        self.assertEqual(final["state"], "STOPPING")
        self.assertEqual(final["exit_code"], 0)

    def test_send_rcon_quit_datagram(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.bind(("127.0.0.1", 0))
        server.settimeout(1.0)
        port = server.getsockname()[1]
        try:
            self.assertTrue(send_rcon_quit(port, "senha-teste", timeout=0.05))
            data, addr = server.recvfrom(4096)
            self.assertEqual(data, b"\xff\xff\xff\xffrcon senha-teste quit\x00")
            self.assertEqual(addr[0], "127.0.0.1")
        finally:
            server.close()

    def test_healthy_server_graceful_stop_on_sigterm(self):
        sup, runtime, env = self.prepare(
            {
                "T6_TEST_FAKE_MODE": "healthy",
                "LAN_MODE": "1",
                "STOP_GRACE_PERIOD": "1.5",
                "HEARTBEAT_TIMEOUT": "2",
                "STARTUP_TIMEOUT": "2",
            },
            sender=self.sender_with_trigger,
        )
        result: list = []
        stop = threading.Event()
        thread = threading.Thread(
            target=wait_for_state_and_signal,
            args=(self.root, "HEALTHY", result, stop),
            daemon=True,
        )
        thread.start()
        try:
            rc, output = self.run_captured(sup)
        finally:
            stop.set()
            thread.join(timeout=1.0)
        self.assertEqual(rc, 0)
        self.assertTrue(result, "status nunca chegou a HEALTHY")
        self.assertEqual(self.rcon_calls, [(4976, "senha-teste")])
        self.assertEqual(self.cleaner_calls, 1)
        self.assertIn("estado: HEALTHY", output)
        self.assertIn("gracioso", output)
        self.assertNotIn("senha-teste", output)
        final = self.status()
        self.assertEqual(final["state"], "STOPPING")
        self.assertEqual(final["reason"], "signal")
        self.assertEqual(final["exit_code"], 0)
        self.assertEqual(final["pid"], sup.proc.pid)
        self.assertIsNotNone(final["last_heartbeat"])
        self.assertIn("ShutdownGame:", self.log_path.read_text(encoding="latin-1"))

    def test_stop_retries_rcon_quit_until_accepted(self):
        calls = []

        def accepted_on_third(port, password):
            calls.append((port, password))
            if len(calls) >= 3:
                self.trigger.write_text("quit", encoding="utf-8")
            return True

        sup, runtime, env = self.prepare(
            {
                "T6_TEST_FAKE_MODE": "healthy",
                "LAN_MODE": "1",
                "STOP_GRACE_PERIOD": "2",
                "HEARTBEAT_TIMEOUT": "2",
                "STARTUP_TIMEOUT": "2",
            },
            sender=accepted_on_third,
            rcon_retry_interval=0.05,
        )
        result: list = []
        stop = threading.Event()
        thread = threading.Thread(
            target=wait_for_state_and_signal,
            args=(self.root, "HEALTHY", result, stop),
            daemon=True,
        )
        thread.start()
        try:
            rc, output = self.run_captured(sup)
        finally:
            stop.set()
            thread.join(timeout=1.0)
        self.assertEqual(rc, 0)
        self.assertTrue(result, "status nunca chegou a HEALTHY")
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(call == (4976, "senha-teste") for call in calls))
        self.assertIn("gracioso", output)
        self.assertNotIn("período de graça esgotado", output)
        final = self.status()
        self.assertEqual(final["state"], "STOPPING")
        self.assertEqual(final["exit_code"], 0)

    def test_stop_falls_back_to_sigterm_after_grace(self):
        sup, runtime, env = self.prepare(
            {
                "T6_TEST_FAKE_MODE": "healthy",
                "STOP_GRACE_PERIOD": "0.25",
                "HEARTBEAT_TIMEOUT": "2",
                "STARTUP_TIMEOUT": "2",
            },
            sender=self.sender_no_trigger,
        )
        result: list = []
        stop = threading.Event()
        thread = threading.Thread(
            target=wait_for_state_and_signal,
            args=(self.root, "HEALTHY", result, stop),
            daemon=True,
        )
        thread.start()
        try:
            rc, output = self.run_captured(sup)
        finally:
            stop.set()
            thread.join(timeout=1.0)
        self.assertEqual(rc, 0)
        self.assertEqual(self.cleaner_calls, 1)
        self.assertIn("período de graça esgotado", output)
        self.assertIn("forçado", output)
        final = self.status()
        self.assertEqual(final["state"], "STOPPING")
        self.assertEqual(final["exit_code"], -signal.SIGTERM)

    def test_unexpected_process_exit_returns_1(self):
        sup, runtime, env = self.prepare({"T6_TEST_FAKE_MODE": "crash"})
        rc, output = self.run_captured(sup)
        self.assertEqual(rc, 1)
        self.assertIn("encerrado inesperadamente", output)
        self.assertEqual(self.cleaner_calls, 1)
        final = self.status()
        self.assertEqual(final["state"], "UNHEALTHY")
        self.assertEqual(final["reason"], "process_exit")
        self.assertEqual(final["exit_code"], 3)

    def test_heartbeat_timeout_terminates_and_returns_1(self):
        sup, runtime, env = self.prepare(
            {
                "T6_TEST_FAKE_MODE": "freeze",
                "HEARTBEAT_TIMEOUT": "0.4",
                "STARTUP_TIMEOUT": "2",
                "STOP_GRACE_PERIOD": "0.2",
            }
        )
        rc, output = self.run_captured(sup)
        self.assertEqual(rc, 1)
        self.assertIn("falha detectada pelo watchdog: heartbeat_timeout", output)
        self.assertEqual(self.cleaner_calls, 1)
        final = self.status()
        self.assertEqual(final["state"], "UNHEALTHY")
        self.assertEqual(final["reason"], "heartbeat_timeout")
        self.assertEqual(final["last_heartbeat"]["sequence"], 1)

    def test_startup_timeout_returns_1(self):
        sup, runtime, env = self.prepare(
            {
                "T6_TEST_FAKE_MODE": "no_heartbeat",
                "STARTUP_TIMEOUT": "0.35",
                "HEARTBEAT_TIMEOUT": "2",
                "STOP_GRACE_PERIOD": "0.15",
            }
        )
        rc, output = self.run_captured(sup)
        self.assertEqual(rc, 1)
        self.assertIn("startup_timeout", output)
        final = self.status()
        self.assertEqual(final["state"], "UNHEALTHY")
        self.assertEqual(final["reason"], "startup_timeout")
        self.assertIsNone(final["last_heartbeat"])

    def test_map_load_timeout_returns_1(self):
        sup, runtime, env = self.prepare(
            {
                "T6_TEST_FAKE_MODE": "map_change",
                "STARTUP_TIMEOUT": "2",
                "HEARTBEAT_TIMEOUT": "5",
                "MAP_LOAD_TIMEOUT": "0.35",
                "STOP_GRACE_PERIOD": "0.15",
            }
        )
        rc, output = self.run_captured(sup)
        self.assertEqual(rc, 1)
        self.assertIn("map_load_timeout", output)
        final = self.status()
        self.assertEqual(final["state"], "UNHEALTHY")
        self.assertEqual(final["reason"], "map_load_timeout")
        self.assertEqual(final["map_changes"], 1)

    def test_spawn_error_publishes_unhealthy(self):
        sup, runtime, env = self.prepare({})
        cleaner = self.cleaner
        calls = {"n": 0}

        def failing_factory(*args, **kwargs):
            calls["n"] += 1
            raise FileNotFoundError(2, "wine não encontrado")

        sup._popen = failing_factory
        rc, output = self.run_captured(sup)
        self.assertEqual(rc, 1)
        self.assertEqual(calls["n"], 1)
        self.assertIn("falha ao iniciar Wine/Plutonium", output)
        final = self.status()
        self.assertEqual(final["state"], "UNHEALTHY")
        self.assertEqual(final["reason"], "spawn_error")
        self.assertEqual(final["exit_code"], 127)
        self.assertIsNone(final["pid"])
        self.assertEqual(self.cleaner_calls, 0)

    def test_spawn_arguments_and_sanitized_environment(self):
        env = dict(self.base_env)
        env["T6_TEST_FAKE_LOG"] = str(self.log_path)
        env["T6_TEST_QUIT_TRIGGER"] = str(self.trigger)
        env["SERVER_KEY"] = "nao-vaze"
        env["DISPLAY"] = ":0"
        runtime = prepare_mod.prepare(env, self.paths, run_wineboot=False, log=lambda _m: None)
        captured = {}

        class FakeProc:
            pid = 4242

            def poll(self):
                return 0

        def factory(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return FakeProc()

        sup = Supervisor(
            runtime,
            self.paths,
            env,
            popen_factory=factory,
            rcon_sender=self.sender_no_trigger,
            wineboot_cleaner=self.cleaner,
            poll_interval=0.02,
        )
        with contextlib.redirect_stdout(io.StringIO()):
            rc = sup.run()
        self.assertEqual(rc, 1)
        self.assertEqual(captured["kwargs"]["cwd"], self.paths.plutonium_dir)
        self.assertTrue(captured["kwargs"]["start_new_session"])
        self.assertIs(captured["kwargs"]["stdin"], subprocess.DEVNULL)
        self.assertIs(captured["kwargs"]["stdout"], subprocess.DEVNULL)
        self.assertIs(captured["kwargs"]["stderr"], subprocess.DEVNULL)
        child_env = captured["kwargs"]["env"]
        self.assertNotIn("SERVER_KEY", child_env)
        self.assertNotIn("DISPLAY", child_env)
        self.assertEqual(child_env["WINEPREFIX"], self.paths.wineprefix)
        self.assertIn("-lan", captured["cmd"])
        self.assertNotIn("nao-vaze", " ".join(captured["cmd"]))
        self.assertEqual(self.cleaner_calls, 1)
        final = self.status()
        self.assertEqual(final["state"], "UNHEALTHY")
        self.assertEqual(final["reason"], "process_exit")
        self.assertEqual(final["exit_code"], 0)
        self.assertEqual(final["pid"], 4242)


if __name__ == "__main__":
    unittest.main()
