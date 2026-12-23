import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import VALID_CFG, write_file

import iw4madmin_config as admin_config
from config import ConfigError, parse_cfg_rcon_whitelist


CFG_WITH_ADMIN = VALID_CFG + 'rconWhitelistAdd "172.28.0.20"\n'


def make_linux_root(tmp: str) -> Path:
    root = Path(tmp) / "linux"
    (root / "instances").mkdir(parents=True)
    return root


def add_t6_instance(
    linux_root: Path,
    instance_id: str,
    *,
    mode: str = "t6mp",
    port: int = 4976,
    cfg: str = CFG_WITH_ADMIN,
    fs_game: str | None = None,
    log_rel: str = "logs/server.log",
    create_log: bool = True,
    service_name: str | None = None,
) -> dict:
    instance = linux_root / "instances" / instance_id
    config_dir = instance / "config"
    data_dir = instance / "data"
    write_file(config_dir / "server.cfg", cfg.replace("logs/test.log", log_rel))
    if create_log:
        log_dir = data_dir / "main" / "logs"
        write_file(log_dir / Path(log_rel).name, "T6_WATCHDOG_HEARTBEAT 1\n")
    environment = {
        "T6_MODE": mode,
        "SERVER_CFG": "server.cfg",
        "NET_PORT": str(port),
    }
    if fs_game:
        environment["FS_GAME"] = fs_game
        if create_log:
            write_file(
                data_dir / Path(*fs_game.split("/")) / Path(*log_rel.split("/")),
                "T6_WATCHDOG_HEARTBEAT 1\n",
            )
    return {
        "environment": environment,
        "volumes": [
            {"source": str(data_dir.resolve()), "target": "/data"},
            {"source": str(config_dir.resolve()), "target": "/config"},
        ],
        "networks": {"t6net": {"ipv4_address": "172.28.0.11"}},
        "name": service_name or instance_id,
    }


def make_compose(
    linux_root: Path,
    *,
    admin_ip: str | None = "172.28.0.20",
    admin_mount: bool = True,
    include_admin: bool = True,
    t6_network: str = "t6net",
) -> dict:
    services = {}
    for service_name in ("t6mp", "t6zm"):
        service = add_t6_instance(
            linux_root,
            "mp-1" if service_name == "t6mp" else "zm-1",
            mode="t6mp" if service_name == "t6mp" else "t6zm",
            port=4976 if service_name == "t6mp" else 4977,
            service_name=service_name,
        )
        service["networks"] = {t6_network: {"ipv4_address": "172.28.0.11"}}
        services[service_name] = service
    if include_admin:
        admin_network = {t6_network: None}
        if admin_ip:
            admin_network = {t6_network: {"ipv4_address": admin_ip}}
        admin = {
            "environment": {"PUID": "1000", "PGID": "1000"},
            "networks": admin_network,
        }
        if admin_mount:
            admin["volumes"] = [
                {
                    "source": str((linux_root / "instances").resolve()),
                    "target": "/t6instances",
                }
            ]
        services["iw4madmin"] = admin
    return {"services": services}


class RconWhitelistParserTests(unittest.TestCase):
    def test_extracts_command_ips(self):
        text = (
            "\ufeff// rconWhitelistAdd \"9.9.9.9\"\n"
            'rconWhitelistAdd "127.0.0.1" // localhost\n'
            'RCONWHITELISTADD "172.28.0.20"\n'
            'set rconWhitelistAdd "10.0.0.1"\n'
            "rconWhitelistAdd 192.168.1.5\n"
        )
        self.assertEqual(
            parse_cfg_rcon_whitelist(text),
            ["127.0.0.1", "172.28.0.20", "192.168.1.5"],
        )

    def test_empty_and_comments(self):
        self.assertEqual(parse_cfg_rcon_whitelist(""), [])
        self.assertEqual(parse_cfg_rcon_whitelist("// rconWhitelistAdd \"1.2.3.4\"\n"), [])


class DiscoverServersTests(unittest.TestCase):
    def test_discovers_two_servers_and_manual_log_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            compose = make_compose(linux_root)

            servers = admin_config.discover_t6_servers(compose, linux_root)

        self.assertEqual([server.id for server in servers], ["mp-1", "zm-1"])
        mp, zm = servers
        self.assertEqual(mp.service, "t6mp")
        self.assertEqual(mp.mode, "t6mp")
        self.assertEqual(mp.port, 4976)
        self.assertEqual(mp.manual_log_path, "/t6instances/mp-1/data/main/logs/server.log")
        self.assertEqual(zm.manual_log_path, "/t6instances/zm-1/data/main/logs/server.log")
        self.assertEqual(mp.password, "senha-teste")
        self.assertEqual(mp.whitelist, ("127.0.0.1", "172.28.0.20"))
        self.assertNotIn("senha-teste", repr(mp))

    def test_fs_game_changes_log_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            service = add_t6_instance(
                linux_root,
                "mp-mod",
                fs_game="mods/foo",
                log_rel="logs/mod.log",
                service_name="t6mpmod",
            )
            compose = {"services": {"t6mpmod": service}}

            servers = admin_config.discover_t6_servers(compose, linux_root)

        self.assertEqual(
            servers[0].manual_log_path,
            "/t6instances/mp-mod/data/mods/foo/logs/mod.log",
        )
        self.assertEqual(
            servers[0].host_log_path,
            (linux_root / "instances" / "mp-mod" / "data" / "mods" / "foo" / "logs" / "mod.log").resolve(),
        )

    def test_rejects_invalid_data_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            service = add_t6_instance(linux_root, "mp-1")
            service["volumes"][0]["source"] = str((linux_root / "instances" / "mp-1").resolve())
            with self.assertRaises(ConfigError):
                admin_config.discover_t6_servers({"services": {"t6mp": service}}, linux_root)

    def test_rejects_invalid_mode_and_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            service = add_t6_instance(linux_root, "mp-1")
            service["environment"]["T6_MODE"] = "t6cp"
            with self.assertRaises(ConfigError):
                admin_config.discover_t6_servers({"services": {"t6mp": service}}, linux_root)

            service = add_t6_instance(linux_root, "mp-2")
            (linux_root / "instances" / "mp-2" / "config" / "server.cfg").unlink()
            with self.assertRaises(ConfigError):
                admin_config.discover_t6_servers({"services": {"t6mp2": service}}, linux_root)

    def test_rejects_missing_g_log_or_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            cfg = 'set rcon_password "x"\n'
            with self.assertRaises(ConfigError) as ctx:
                admin_config.discover_t6_servers(
                    {"services": {"t6mp": add_t6_instance(linux_root, "mp-1", cfg=cfg)}},
                    linux_root,
                )
            self.assertIn("g_log", str(ctx.exception))

            cfg = 'set g_log "logs/x.log"\n'
            with self.assertRaises(ConfigError) as ctx:
                admin_config.discover_t6_servers(
                    {"services": {"t6mp": add_t6_instance(linux_root, "mp-2", cfg=cfg)}},
                    linux_root,
                )
            self.assertIn("rcon_password", str(ctx.exception))


class BuildSettingsTests(unittest.TestCase):
    def test_generates_servers_and_preserves_existing_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            compose = make_compose(linux_root)
            existing = {
                "Id": "id-existente",
                "CustomSetting": "preservar",
                "Webfront": {"Enabled": False, "BindUrl": "", "ManualUrl": "http://x"},
                "RConPollRate": 7000,
            }

            settings, warnings = admin_config.build_settings(compose, linux_root, existing)

        self.assertEqual(settings["Id"], "id-existente")
        self.assertEqual(settings["CustomSetting"], "preservar")
        self.assertTrue(settings["Webfront"]["Enabled"])
        self.assertEqual(settings["Webfront"]["BindUrl"], "http://0.0.0.0:1624")
        self.assertEqual(settings["Webfront"]["ManualUrl"], "http://x")
        self.assertEqual(settings["RConPollRate"], 7000)
        self.assertEqual(settings["AutoMessagePeriod"], 60)
        self.assertEqual(settings["AutoMessages"], [])
        self.assertEqual(len(settings["Servers"]), 2)
        mp = settings["Servers"][0]
        self.assertEqual(mp["IPAddress"], "t6mp")
        self.assertEqual(mp["Port"], 4976)
        self.assertEqual(mp["Password"], "senha-teste")
        self.assertEqual(mp["ManualLogPath"], "/t6instances/mp-1/data/main/logs/server.log")
        self.assertEqual(mp["RConParserVersion"], "Plutonium T6 Parser (2024)")
        self.assertEqual(mp["EventParserVersion"], "Plutonium T6 Parser (2024)")
        self.assertEqual(mp["ReservedSlotNumber"], 0)
        self.assertIn("Webfront.Enabled", warnings[0])

    def test_warns_missing_admin_whitelist_loopback_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            compose = make_compose(linux_root)
            for service_name, instance_id in (("t6mp", "mp-1"), ("t6zm", "zm-1")):
                cfg_path = linux_root / "instances" / instance_id / "config" / "server.cfg"
                cfg_path.write_text(
                    'set g_log "logs/server.log"\nset rcon_password "x"\n',
                    encoding="utf-8",
                )
                log_path = linux_root / "instances" / instance_id / "data" / "main" / "logs" / "server.log"
                if log_path.exists():
                    log_path.unlink()

            settings, warnings = admin_config.build_settings(compose, linux_root)

        self.assertEqual(len(settings["Servers"]), 2)
        joined = "\n".join(warnings)
        self.assertIn('mp-1: adicione rconWhitelistAdd "172.28.0.20"', joined)
        self.assertIn("mp-1: CFG sem rconWhitelistAdd \"127.0.0.1\"", joined)
        self.assertIn("mp-1: log ainda não existe", joined)
        self.assertIn("zm-1: adicione rconWhitelistAdd \"172.28.0.20\"", joined)

    def test_warns_when_admin_has_no_fixed_ip(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            compose = make_compose(linux_root, admin_ip=None)

            _, warnings = admin_config.build_settings(compose, linux_root)

        self.assertTrue(any("sem ipv4_address fixo" in warning for warning in warnings))

    def test_requires_admin_service_mount_and_shared_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            with self.assertRaises(ConfigError) as ctx:
                admin_config.build_settings(
                    make_compose(linux_root, include_admin=False), linux_root
                )
            self.assertIn("iw4madmin", str(ctx.exception))

            with self.assertRaises(ConfigError) as ctx:
                admin_config.build_settings(
                    make_compose(linux_root, admin_mount=False), linux_root
                )
            self.assertIn("/t6instances", str(ctx.exception))

            compose = make_compose(linux_root)
            compose["services"]["iw4madmin"]["networks"] = {"outra": None}
            with self.assertRaises(ConfigError) as ctx:
                admin_config.build_settings(compose, linux_root)
            self.assertIn("rede Docker", str(ctx.exception))

    def test_generates_id_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            linux_root = make_linux_root(tmp)
            settings, _ = admin_config.build_settings(make_compose(linux_root), linux_root)
        self.assertTrue(settings["Id"])
        self.assertNotEqual(settings["Id"], "t6-server-db-init")


class WriteSettingsTests(unittest.TestCase):
    def test_writes_json_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Configuration" / "IW4MAdminSettings.json"
            settings = {"Id": "x", "Servers": []}

            admin_config.write_settings(path, settings)

            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), settings)
            self.assertFalse(path.with_name(path.name + ".tmp").exists())
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)


class LoadComposeTests(unittest.TestCase):
    def test_runs_compose_with_admin_profile_and_parses_json(self):
        completed = mock.Mock(returncode=0, stdout='{"services": {}}', stderr="")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compose_file = write_file(root / "docker-compose.yml", "services: {}\n")
            with mock.patch.object(admin_config.subprocess, "run", return_value=completed) as run:
                compose = admin_config.load_compose(root, compose_file)

        self.assertEqual(compose, {"services": {}})
        command = run.call_args.args[0]
        self.assertEqual(command[:4], ["docker", "compose", "--profile", "admin"])
        self.assertIn("config", command)
        self.assertIn("--format", command)
        self.assertIn("json", command)
        self.assertEqual(run.call_args.kwargs["cwd"], root)

    def test_reports_compose_failure(self):
        completed = mock.Mock(returncode=1, stdout="", stderr="config inválido")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compose_file = write_file(root / "docker-compose.yml", "services: {}\n")
            with mock.patch.object(admin_config.subprocess, "run", return_value=completed):
                with self.assertRaises(ConfigError) as ctx:
                    admin_config.load_compose(root, compose_file)
        self.assertIn("config inválido", str(ctx.exception))

    def test_reports_invalid_json(self):
        completed = mock.Mock(returncode=0, stdout="não é json", stderr="")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compose_file = write_file(root / "docker-compose.yml", "services: {}\n")
            with mock.patch.object(admin_config.subprocess, "run", return_value=completed):
                with self.assertRaises(ConfigError) as ctx:
                    admin_config.load_compose(root, compose_file)
        self.assertIn("JSON inválido", str(ctx.exception))


class ExampleConfigTests(unittest.TestCase):
    def test_examples_enable_game_interface_by_default(self):
        examples = Path(__file__).resolve().parents[2] / "config-examples"
        for name in ("t6mp.cfg", "t6zm.cfg"):
            lines = [
                line.strip()
                for line in (examples / name).read_text(encoding="utf-8").splitlines()
            ]
            self.assertIn("set sv_iw4madmin_integration_enabled 1", lines, name)


if __name__ == "__main__":
    unittest.main()
