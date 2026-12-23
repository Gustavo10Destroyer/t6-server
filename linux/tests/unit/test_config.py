import tempfile
import unittest
from pathlib import Path

from support import VALID_CFG, make_paths, setup_instance, write_file

from config import (
    ConfigError,
    Paths,
    load_runtime_config,
    parse_cfg_dvars,
    parse_cfg_execs,
    parse_lan_mode,
    parse_net_port,
    parse_timeout,
    resolve_server_key,
    validate_fs_game,
    validate_log_relpath,
)


class CfgParserTests(unittest.TestCase):
    def test_set_forms_comments_and_last_value(self):
        text = (
            "\ufeff// comentário\n"
            'set g_log "logs\\old.log" // inline\n'
            'seta g_log "logs/final.log" // vence\n'
            'set g_logSync "2"\n'
            'set rcon_password "a//b"\n'
        )
        dvars = parse_cfg_dvars(text)
        self.assertEqual(dvars["g_log"], "logs/final.log")
        self.assertEqual(dvars["g_logsync"], "2")
        self.assertEqual(dvars["rcon_password"], "a//b")

    def test_plain_dvar_style_and_case(self):
        text = 'G_LOG "logs/x.log"\ng_logSync 2\nrcon_password segredo\n'
        dvars = parse_cfg_dvars(text)
        self.assertEqual(dvars["g_log"], "logs/x.log")
        self.assertEqual(dvars["g_logsync"], "2")
        self.assertEqual(dvars["rcon_password"], "segredo")

    def test_unclosed_quote_rejected(self):
        with self.assertRaises(ConfigError):
            parse_cfg_dvars('set g_log "logs/x.log\n')

    def test_unrelated_lines_ignored(self):
        self.assertEqual(parse_cfg_dvars("set sv_hostname \"x\"\n//g_log \"nope\"\n"), {})

    def test_exec_parser_ignores_comments_and_execgts(self):
        text = (
            "// exec base_dedicated_mp.cfg\n"
            'exec "base_dedicated_zm.cfg" // inline\n'
            "execgts tdm.cfg\n"
            "set sv_maprotation \"execgts tdm.cfg map mp_turbine\"\n"
        )
        self.assertEqual(parse_cfg_execs(text), ["base_dedicated_zm.cfg"])


class LogPathValidationTests(unittest.TestCase):
    def test_valid_and_normalized(self):
        self.assertEqual(validate_log_relpath("logs\\mp.log"), "logs/mp.log")
        self.assertEqual(validate_log_relpath("mp.log"), "mp.log")
        self.assertEqual(validate_log_relpath("a/b/c.log"), "a/b/c.log")

    def test_invalid_paths_rejected(self):
        invalid = [
            "",
            " logs/x.log",
            "logs/x.log ",
            "/logs/x.log",
            "//server/share/x.log",
            "\\\\server\\share\\x.log",
            "C:\\logs\\x.log",
            "c:/logs/x.log",
            "../x.log",
            "logs/../../x.log",
            "logs/./x.log",
            "logs//x.log",
            "logs/",
            "logs/x\x00.log",
            "logs/x<.log",
            "logs/x*.log",
            "logs/x?.log",
            "logs/x|.log",
            'logs/x".log',
        ]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ConfigError):
                    validate_log_relpath(value)


class EnvValidationTests(unittest.TestCase):
    def test_lan_mode_values(self):
        for raw in ("", "0", "false", "no", "off", "n"):
            self.assertFalse(parse_lan_mode({"LAN_MODE": raw}))
            self.assertFalse(parse_lan_mode({}))
        for raw in ("1", "true", "yes", "on", "y", " TRUE "):
            self.assertTrue(parse_lan_mode({"LAN_MODE": raw}))
        with self.assertRaises(ConfigError):
            parse_lan_mode({"LAN_MODE": "talvez"})

    def test_server_key_lan_ignores_key(self):
        key, ignored = resolve_server_key({"LAN_MODE": "1", "SERVER_KEY": "abc"})
        self.assertIsNone(key)
        self.assertTrue(ignored)
        key, ignored = resolve_server_key({"LAN_MODE": "1"})
        self.assertIsNone(key)
        self.assertFalse(ignored)

    def test_server_key_online(self):
        key, ignored = resolve_server_key({"SERVER_KEY": "  chave-123  "})
        self.assertEqual(key, "chave-123")
        self.assertFalse(ignored)
        with self.assertRaises(ConfigError):
            resolve_server_key({})
        with self.assertRaises(ConfigError):
            resolve_server_key({"SERVER_KEY": "a", "SERVER_KEY_FILE": "/tmp/x"})
        with self.assertRaises(ConfigError):
            resolve_server_key({"SERVER_KEY": "chave com espaço"})
        with self.assertRaises(ConfigError) as ctx:
            resolve_server_key({"SERVER_KEY": "abc\ndef"})
        self.assertNotIn("abc", str(ctx.exception))

    def test_server_key_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "key"
            key_file.write_text("arquivo-chave\n", encoding="utf-8")
            key, _ = resolve_server_key({"SERVER_KEY_FILE": str(key_file)})
            self.assertEqual(key, "arquivo-chave")
            blank = Path(tmp) / "blank"
            blank.write_text(" \n", encoding="utf-8")
            with self.assertRaises(ConfigError):
                resolve_server_key({"SERVER_KEY_FILE": str(blank)})
            with self.assertRaises(ConfigError):
                resolve_server_key({"SERVER_KEY_FILE": str(Path(tmp) / "ausente")})

    def test_net_port(self):
        self.assertEqual(parse_net_port({}), 4976)
        self.assertEqual(parse_net_port({"NET_PORT": ""}), 4976)
        self.assertEqual(parse_net_port({"NET_PORT": "  "}), 4976)
        self.assertEqual(parse_net_port({"NET_PORT": "1024"}), 1024)
        self.assertEqual(parse_net_port({"NET_PORT": " 4977 "}), 4977)
        self.assertEqual(parse_net_port({"NET_PORT": "65535"}), 65535)
        for bad in (
            "0",
            "1023",
            "65536",
            "99999",
            "3074",
            "-1",
            "abc",
            "4976.5",
            "1e3",
            "123456",
            "+4977",
            "0x1370",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError):
                    parse_net_port({"NET_PORT": bad})
        with self.assertRaises(ConfigError) as ctx:
            parse_net_port({"NET_PORT": "3074"})
        self.assertIn("3074", str(ctx.exception))

    def test_fs_game(self):
        self.assertIsNone(validate_fs_game(None))
        self.assertIsNone(validate_fs_game(""))
        self.assertEqual(validate_fs_game(" mods/testmod "), "mods/testmod")
        for bad in ("testmod", "mods/", "mods/a/b", "mods/../x", "other/testmod", "mods/a b", "mods\\testmod"):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError):
                    validate_fs_game(bad)

    def test_timeouts(self):
        self.assertEqual(parse_timeout("X", None, 15.0), 15.0)
        self.assertEqual(parse_timeout("X", " 2.5 ", 15.0), 2.5)
        for bad in ("0", "-1", "abc", "nan", "1e3", "4000", ""):
            if bad == "":
                # vazio usa default
                self.assertEqual(parse_timeout("X", bad, 15.0), 15.0)
                continue
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError):
                    parse_timeout("X", bad, 15.0)


class LoadRuntimeConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.paths, self.env = setup_instance(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_default_log_and_timeouts(self):
        runtime = load_runtime_config(self.env, self.paths)
        self.assertEqual(runtime.mode, "t6mp")
        self.assertTrue(runtime.lan_mode)
        self.assertIsNone(runtime.fs_game)
        self.assertEqual(runtime.net_port, 4976)
        self.assertEqual(runtime.log_base_dir, str(self.root / "data" / "main"))
        self.assertEqual(runtime.log_path, str(self.root / "data" / "main" / "logs" / "test.log"))
        self.assertEqual(runtime.timeouts.stop_grace, 15.0)
        self.assertEqual(runtime.rcon_password, "senha-teste")

    def test_net_port_override_and_runtime_roundtrip(self):
        runtime = load_runtime_config(dict(self.env, NET_PORT="4980"), self.paths)
        self.assertEqual(runtime.net_port, 4980)
        payload = runtime.to_runtime_dict()
        self.assertEqual(payload["net_port"], 4980)
        restored = type(runtime).from_runtime_dict(payload)
        self.assertEqual(restored.net_port, 4980)
        for bad in ("3074", "70000", "abc"):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError):
                    load_runtime_config(dict(self.env, NET_PORT=bad), self.paths)

    def test_fs_game_moves_log_base(self):
        env = dict(self.env, FS_GAME="mods/testmod")
        runtime = load_runtime_config(env, self.paths)
        self.assertEqual(runtime.log_base_dir, str(self.root / "data" / "mods" / "testmod"))
        self.assertEqual(runtime.log_path, str(self.root / "data" / "mods" / "testmod" / "logs" / "test.log"))

    def test_timeout_envs_override(self):
        env = dict(
            self.env,
            HEARTBEAT_TIMEOUT="9",
            STARTUP_TIMEOUT="30.5",
            MAP_LOAD_TIMEOUT="45",
            STOP_GRACE_PERIOD="7",
        )
        runtime = load_runtime_config(env, self.paths)
        self.assertEqual(runtime.timeouts.to_dict(), {"startup": 30.5, "heartbeat": 9.0, "map_load": 45.0, "stop_grace": 7.0})

    def test_missing_cfg(self):
        with self.assertRaises(ConfigError):
            load_runtime_config(dict(self.env, SERVER_CFG="nao-existe.cfg"), self.paths)
        for bad in ("../x.cfg", "/etc/passwd", "a/b.cfg", "x y.cfg"):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError):
                    load_runtime_config(dict(self.env, SERVER_CFG=bad), self.paths)

    def test_invalid_mode(self):
        with self.assertRaises(ConfigError):
            load_runtime_config(dict(self.env, T6_MODE="t6sp"), self.paths)
        with self.assertRaises(ConfigError):
            load_runtime_config(dict(self.env, T6_MODE=""), self.paths)

    def test_required_dvars(self):
        cases = {
            "sem g_log": 'set g_logSync 2\nset rcon_password "x"\n',
            "g_log vazio": 'set g_log ""\nset g_logSync 2\nset rcon_password "x"\n',
            "sem g_logSync": 'set g_log "logs/x.log"\nset rcon_password "x"\n',
            "g_logSync 1": 'set g_log "logs/x.log"\nset g_logSync 1\nset rcon_password "x"\n',
            "sem senha": 'set g_log "logs/x.log"\nset g_logSync 2\n',
            "senha vazia": 'set g_log "logs/x.log"\nset g_logSync 2\nset rcon_password ""\n',
            "log absoluto": 'set g_log "/logs/x.log"\nset g_logSync 2\nset rcon_password "x"\n',
            "log escape": 'set g_log "logs/../../x.log"\nset g_logSync 2\nset rcon_password "x"\n',
        }
        for name, cfg in cases.items():
            with self.subTest(name=name):
                write_file(self.root / "config" / "server.cfg", cfg)
                with self.assertRaises(ConfigError):
                    load_runtime_config(self.env, self.paths)

    def test_rcon_password_control_chars_rejected(self):
        cfg = 'set g_log "logs/x.log"\nset g_logSync 2\nset rcon_password "a\x01b"\n'
        write_file(self.root / "config" / "server.cfg", cfg)
        with self.assertRaises(ConfigError):
            load_runtime_config(self.env, self.paths)

    def test_whitelist_command_prefix_rejected(self):
        base = (
            'set g_log "logs/x.log"\nset g_logSync 2\nset rcon_password "x"\n'
            'set rcon_localhost_bypass 0\n'
        )
        bad_lines = (
            'set rconWhitelistAdd "127.0.0.1"\n',
            'seta rconWhitelistAdd 127.0.0.1 // inline\n',
            '  SET  rconWhitelistAdd "127.0.0.1"\n',
            'sets rconWhitelistRemove "127.0.0.1"\n',
        )
        for bad in bad_lines:
            with self.subTest(bad=bad.strip()):
                write_file(self.root / "config" / "server.cfg", base + bad)
                with self.assertRaises(ConfigError) as ctx:
                    load_runtime_config(self.env, self.paths)
                self.assertIn("remova", str(ctx.exception))

        # Forma correta (comando sem set), comentários e dvars vizinhos válidos.
        ok = (
            base
            + '// set rconWhitelistAdd "10.0.0.1"\n'
            + 'set rcon_rate_limit "500"\n'
            + 'rconWhitelistAdd "127.0.0.1"\n'
            + 'rconWhitelistAdd "172.28.0.20" // admin\n'
        )
        write_file(self.root / "config" / "server.cfg", ok)
        runtime = load_runtime_config(self.env, self.paths)
        self.assertEqual(runtime.rcon_password, "x")

    def test_exec_base_cfg_must_exist_in_config(self):
        cfg_with_exec = VALID_CFG + "exec base_dedicated_mp.cfg\n"
        write_file(self.root / "config" / "server.cfg", cfg_with_exec)
        with self.assertRaises(ConfigError) as ctx:
            load_runtime_config(self.env, self.paths)
        self.assertIn("base_dedicated_mp.cfg", str(ctx.exception))

        write_file(self.root / "config" / "base_dedicated_mp.cfg", "sv_voice 1\n")
        runtime = load_runtime_config(self.env, self.paths)
        self.assertEqual(runtime.server_cfg, "server.cfg")

        for bad in ("sub/base_dedicated_mp.cfg", "../base_dedicated_mp.cfg"):
            with self.subTest(bad=bad):
                write_file(
                    self.root / "config" / "server.cfg",
                    VALID_CFG + f"exec {bad}\n",
                )
                with self.assertRaises(ConfigError):
                    load_runtime_config(self.env, self.paths)

    def test_online_requires_key_even_if_other_dvars_valid(self):
        env = dict(self.env)
        env.pop("LAN_MODE", None)
        # load_runtime_config valida CFG; a presença da chave é exigida por
        # resolve_server_key (usado no prepare e ao montar o comando).
        from config import resolve_server_key

        with self.assertRaises(ConfigError):
            resolve_server_key(env)

    def test_custom_server_cfg(self):
        write_file(self.root / "config" / "custom.cfg", VALID_CFG.replace("logs/test.log", "logs/custom.log"))
        runtime = load_runtime_config(dict(self.env, SERVER_CFG="custom.cfg"), self.paths)
        self.assertEqual(runtime.server_cfg, "custom.cfg")
        self.assertTrue(runtime.log_path.endswith("logs/custom.log"))

    def test_default_paths_match_image(self):
        paths = Paths()
        self.assertEqual(paths.plutonium_dir, "/opt/plutonium")
        self.assertEqual(paths.storage_dist, "/opt/plutonium/storage/t6.dist")
        self.assertEqual(paths.status_file, "/run/t6/status.json")
        self.assertEqual(paths.wineprefix, "/run/t6/wineprefix")
        self.assertEqual(paths.heartbeat_src, "/opt/t6/heartbeat.gsc")


if __name__ == "__main__":
    unittest.main()
