import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from support import (
    VALID_CFG,
    make_baseline,
    make_game_dir,
    make_paths,
    read_json,
    setup_instance,
    write_file,
)

import prepare as prepare_mod
from config import ConfigError, load_runtime_config


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.paths, self.env = setup_instance(self.root)
        self.logs: list[str] = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_prepare(self, env=None, run_wineboot=False):
        return prepare_mod.prepare(
            env or self.env,
            self.paths,
            run_wineboot=run_wineboot,
            log=self.logs.append,
        )

    def test_prepare_creates_links_runtime_and_log_dirs(self):
        data = Path(self.paths.data_dir)
        # arquivo do usuário com o mesmo nome de um arquivo do baseline
        user_file = write_file(data / "plutonium" / "unlockstats_mp", "MEU")
        # script reservado preexistente deve ser substituído pelo heartbeat
        write_file(data / "scripts" / "t6_watchdog_heartbeat.gsc", "antigo")

        runtime = self.run_prepare(env=dict(self.env, SERVER_KEY="ignorada-em-lan"))

        self.assertEqual(runtime.log_path, str(data / "main" / "logs" / "test.log"))
        self.assertTrue((data / "main" / "logs").is_dir())
        self.assertTrue(os.path.islink(self.paths.storage_link))
        self.assertEqual(os.path.realpath(self.paths.storage_link), os.path.realpath(self.paths.data_dir))

        dist = Path(self.paths.storage_dist)
        self.assertEqual(user_file.read_text(), "MEU")
        self.assertFalse(user_file.is_symlink())

        for rel in (
            ("plutonium", "dvar_descriptions.json"),
            ("raw", "scripts", "mp", "ranked.gsc"),
            ("zone", "plutonium_mp.ff"),
            ("gamesettings", "tdm.cfg"),
            ("recipes", "mp", "TDM_default.dsr"),
            ("scripts", "_integration_base.gsc"),
            ("scripts", "_integration_shared.gsc"),
            ("scripts", "_integration_t6.gsc"),
            ("scripts", "zm", "_integration_t6zm_helper.gsc"),
        ):
            link = data.joinpath(*rel)
            self.assertTrue(link.is_symlink(), rel)
            self.assertEqual(link.resolve(), (dist.joinpath(*rel)).resolve())

        active = data / ".t6-runtime" / "active.cfg"
        self.assertTrue(active.is_symlink())
        self.assertEqual(active.resolve(), Path(self.paths.config_dir, "server.cfg").resolve())
        self.assertEqual(active.read_text(), VALID_CFG)

        heartbeat = data / "scripts" / "t6_watchdog_heartbeat.gsc"
        self.assertTrue(heartbeat.is_symlink())
        self.assertEqual(heartbeat.resolve(), Path(self.paths.heartbeat_src).resolve())
        self.assertTrue(any("substituindo script reservado" in line for line in self.logs))

        runtime_json = Path(self.paths.runtime_file)
        self.assertEqual(stat.S_IMODE(runtime_json.stat().st_mode), 0o600)
        payload = read_json(runtime_json)
        self.assertEqual(payload["mode"], "t6mp")
        self.assertEqual(payload["rcon_password"], "senha-teste")
        self.assertEqual(payload["log_path"], runtime.log_path)
        self.assertEqual(payload["wine_bin"], str(self.root / "bin" / "wine"))
        self.assertNotIn("ignorada-em-lan", runtime_json.read_text())
        self.assertNotIn("SERVER_KEY", payload)

        # baseline não é alterado
        self.assertEqual((dist / "gamesettings" / "tdm.cfg").read_text(), "set scr_tdm_scorelimit 7500\n")

    def test_prepare_is_idempotent_and_preserves_user_files(self):
        data = Path(self.paths.data_dir)
        self.run_prepare()
        custom_log = write_file(data / "main" / "logs" / "test.log", "log do usuário\n")
        custom_script = write_file(data / "scripts" / "meu.gsc", "main(){}\n")
        before = {
            str(p): (p.is_symlink(), os.readlink(p) if p.is_symlink() else None)
            for p in data.rglob("*")
        }

        self.logs.clear()
        self.run_prepare()

        self.assertTrue(any("0 symlink(s) criado(s)" in line for line in self.logs))
        self.assertEqual(custom_log.read_text(), "log do usuário\n")
        self.assertEqual(custom_script.read_text(), "main(){}\n")
        for path_str, (was_link, target) in before.items():
            path = Path(path_str)
            self.assertEqual(path.is_symlink(), was_link, path_str)
            if was_link:
                self.assertEqual(os.readlink(path), target, path_str)

    def test_prepare_copies_base_cfg_from_config_to_data(self):
        data = Path(self.paths.data_dir)
        config = Path(self.paths.config_dir)
        write_file(config / "server.cfg", VALID_CFG + "exec base_dedicated_mp.cfg\n")
        write_file(config / "base_dedicated_mp.cfg", "// base\nsv_voice 1\n")
        write_file(config / "base_dedicated_zm.cfg", "// base zm\n")

        self.run_prepare()

        dest = data / "base_dedicated_mp.cfg"
        self.assertTrue(dest.is_file())
        self.assertFalse(dest.is_symlink())
        self.assertEqual(dest.read_text(), "// base\nsv_voice 1\n")
        self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o644)
        self.assertTrue((data / "base_dedicated_zm.cfg").is_file())
        self.assertTrue(any("config base: base_dedicated_mp.cfg" in line for line in self.logs))

        write_file(config / "base_dedicated_mp.cfg", "// base atualizado\nsv_voice 0\n")
        self.logs.clear()
        self.run_prepare()
        self.assertEqual(dest.read_text(), "// base atualizado\nsv_voice 0\n")
        self.assertTrue(any("config base: base_dedicated_mp.cfg" in line for line in self.logs))

    def test_prepare_fs_game_creates_mod_log_base(self):
        env = dict(self.env, FS_GAME="mods/testmod")
        runtime = self.run_prepare(env=env)
        data = Path(self.paths.data_dir)
        self.assertEqual(runtime.log_path, str(data / "mods" / "testmod" / "logs" / "test.log"))
        self.assertTrue((data / "mods" / "testmod" / "logs").is_dir())
        self.assertFalse((data / "main").exists())
        # heartbeat global continua em /data/scripts
        self.assertTrue((data / "scripts" / "t6_watchdog_heartbeat.gsc").is_symlink())

    def test_shared_resources_are_linked_without_overwrite(self):
        shared = Path(self.paths.shared_dir)
        data = Path(self.paths.data_dir)
        write_file(shared / "scripts" / "shared.gsc", "//shared")
        write_file(shared / "scripts" / ".gitkeep", "")
        write_file(shared / "scripts" / "sub" / "helper.gsc", "//helper")
        write_file(shared / "scripts" / "t6_watchdog_heartbeat.gsc", "//reservado")
        write_file(shared / "gamesettings" / "custom.cfg", "//cfg")
        write_file(shared / "gamesettings" / ".gitkeep", "")
        write_file(shared / "mods" / "sharedmod" / "scripts" / "m.gsc", "//mod")
        write_file(shared / "mods" / "sharedmod" / "scripts" / ".gitkeep", "")
        write_file(shared / "mods" / "sharedmod" / "zone" / "extra.ff", "ff")
        write_file(shared / "mods" / "arquivo_solto.txt", "ignorado")
        existing = write_file(data / "scripts" / "shared.gsc", "//meu")
        write_file(data / "gamesettings" / "tdm.cfg", "//meu tdm")

        runtime = self.run_prepare(env=dict(self.env, FS_GAME="mods/sharedmod"))

        self.assertEqual(existing.read_text(), "//meu")
        self.assertFalse((data / "scripts" / "shared.gsc").is_symlink())
        self.assertFalse((data / "scripts" / ".gitkeep").exists())
        self.assertFalse((data / "gamesettings" / ".gitkeep").exists())
        self.assertFalse((data / "mods" / "sharedmod" / "scripts" / ".gitkeep").exists())
        self.assertEqual((data / "scripts" / "sub" / "helper.gsc").resolve(), (shared / "scripts" / "sub" / "helper.gsc").resolve())
        self.assertTrue((data / "scripts" / "sub" / "helper.gsc").is_symlink())
        # heartbeat reservado aponta para a imagem, não para shared
        heartbeat = data / "scripts" / "t6_watchdog_heartbeat.gsc"
        self.assertEqual(heartbeat.resolve(), Path(self.paths.heartbeat_src).resolve())
        # gamesettings do usuário preservado; novo compartilhado linkado
        self.assertEqual((data / "gamesettings" / "tdm.cfg").read_text(), "//meu tdm")
        self.assertFalse((data / "gamesettings" / "tdm.cfg").is_symlink())
        self.assertTrue((data / "gamesettings" / "custom.cfg").is_symlink())
        # mod compartilhado vira diretório local com arquivos linkados
        mod_dest = data / "mods" / "sharedmod"
        self.assertTrue(mod_dest.is_dir())
        self.assertFalse(mod_dest.is_symlink())
        self.assertTrue((mod_dest / "scripts" / "m.gsc").is_symlink())
        self.assertTrue((mod_dest / "zone" / "extra.ff").is_symlink())
        # logs do FS_GAME podem ser criados no diretório local do mod
        self.assertTrue((mod_dest / "logs").is_dir())
        self.assertTrue((mod_dest / "logs" / "test.log").parent.is_dir())
        self.assertNotIn("arquivo_solto.txt", os.listdir(data / "mods"))
        self.assertTrue(any("compartilhados:" in line for line in self.logs))

    def test_missing_and_invalid_inputs(self):
        game = Path(self.paths.game_dir)
        shutil.rmtree(game / "zone" / "english")
        with self.assertRaises(ConfigError):
            self.run_prepare()

        make_game_dir(game)
        dist = Path(self.paths.storage_dist)
        for child in (dist / "recipes").rglob("*"):
            if child.is_file():
                child.unlink()
        (dist / "recipes" / "mp").rmdir()
        (dist / "recipes").rmdir()
        with self.assertRaises(ConfigError):
            self.run_prepare()

        make_baseline(dist)
        shared = Path(self.paths.shared_dir)
        write_file(shared, "não é diretório")
        with self.assertRaises(ConfigError):
            self.run_prepare()

    def test_missing_wine_in_path(self):
        env = dict(self.env, PATH=str(self.root / "sem-bin"))
        with self.assertRaises(ConfigError):
            self.run_prepare(env=env)

    def test_online_without_key_fails_before_runtime_file(self):
        env = dict(self.env)
        env.pop("LAN_MODE", None)
        with self.assertRaises(ConfigError):
            self.run_prepare(env=env)
        self.assertFalse(Path(self.paths.runtime_file).exists())

    def test_prepare_net_port_custom_and_invalid(self):
        runtime = self.run_prepare(env=dict(self.env, NET_PORT="4999"))
        self.assertEqual(runtime.net_port, 4999)
        payload = read_json(Path(self.paths.runtime_file))
        self.assertEqual(payload["net_port"], 4999)
        self.assertTrue(any("porta=4999" in line for line in self.logs))
        Path(self.paths.runtime_file).unlink()
        for bad in ("3074", "70000", "abc"):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError):
                    self.run_prepare(env=dict(self.env, NET_PORT=bad))
                self.assertFalse(Path(self.paths.runtime_file).exists())

    def test_prepare_replaces_existing_reserved_heartbeat_with_warning(self):
        data = Path(self.paths.data_dir)
        write_file(data / "scripts" / "t6_watchdog_heartbeat.gsc", "antigo")
        self.run_prepare()
        self.assertTrue(any("substituindo script reservado" in line for line in self.logs))
        self.assertTrue((data / "scripts" / "t6_watchdog_heartbeat.gsc").is_symlink())

    def test_log_symlink_escape_rejected(self):
        outside = self.root / "fora"
        outside.mkdir()
        data = Path(self.paths.data_dir)
        data.mkdir(parents=True, exist_ok=True)
        os.symlink(outside, data / "main")
        runtime = load_runtime_config(self.env, self.paths)
        with self.assertRaises(ConfigError):
            prepare_mod.ensure_log_path(runtime, self.paths)

    def test_prepare_creates_writable_demos_dir(self):
        self.run_prepare()
        demos = Path(self.paths.data_dir) / "demos"
        self.assertTrue(demos.is_dir())
        self.assertTrue(any(f"demos={demos}" in line for line in self.logs))

    def test_demos_symlink_escape_rejected(self):
        outside = self.root / "fora-demos"
        outside.mkdir()
        data = Path(self.paths.data_dir)
        data.mkdir(parents=True, exist_ok=True)
        os.symlink(outside, data / "demos")
        with self.assertRaises(ConfigError):
            prepare_mod.ensure_demos_dir(self.paths)

    def test_prepare_wineprefix_runs_once_and_sanitizes_env(self):
        bin_dir = self.root / "bin"
        recorder = self.root / "wineboot-called.txt"
        write_file(
            bin_dir / "wineboot",
            "#!/bin/sh\n"
            "printf 'prefix=%s display=%s wayland=%s\\n' \"$WINEPREFIX\" \"${DISPLAY-unset}\" \"${WAYLAND_DISPLAY-unset}\" >> \"$T6_TEST_REC\"\n"
            "exit 0\n",
            mode=0o755,
        )
        env = dict(self.env, DISPLAY=":99", WAYLAND_DISPLAY="wayland-0", T6_TEST_REC=str(recorder))
        first = prepare_mod.prepare_wineprefix(self.paths, env=env, log=self.logs.append)
        second = prepare_mod.prepare_wineprefix(self.paths, env=env, log=self.logs.append)
        self.assertTrue(first)
        self.assertFalse(second)
        lines = recorder.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn(f"prefix={self.paths.wineprefix}", lines[0])
        self.assertIn("display=unset", lines[0])
        self.assertIn("wayland=unset", lines[0])
        self.assertTrue((Path(self.paths.wineprefix) / ".t6-wineboot-ok").is_file())

    def test_prepare_wineboot_failure_does_not_mark_ready(self):
        bin_dir = self.root / "bin"
        write_file(bin_dir / "wineboot", "#!/bin/sh\necho 'falha simulada' >&2\nexit 7\n", mode=0o755)
        with self.assertRaises(ConfigError):
            prepare_mod.prepare_wineprefix(self.paths, env=self.env, log=self.logs.append)
        self.assertFalse((Path(self.paths.wineprefix) / ".t6-wineboot-ok").exists())


if __name__ == "__main__":
    unittest.main()
