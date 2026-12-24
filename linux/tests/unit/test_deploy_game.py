"""Testes do deploy reduzido dos arquivos do BO2."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import deploy_game  # noqa: E402

from support import write_file  # noqa: E402


def make_source(tmp: str) -> Path:
    source = Path(tmp) / "bo2"
    write_file(source / "binkw32.dll", "dll")
    write_file(source / "localization_mp.txt", "mp")
    write_file(source / "localization_zm.txt", "zm")
    write_file(source / "t6mp.exe", "exe")
    write_file(source / "players" / "config.cfg", "players")
    write_file(source / "sound" / "audio.sabs", "sound")
    write_file(source / "video" / "intro.bik", "video")
    write_file(source / "zone" / "french" / "mp_turbine.ff", "other language")
    write_file(source / "zone" / "all" / "mp_turbine.ff", "mp")
    write_file(source / "zone" / "all" / "zm_transit.ff", "zm")
    write_file(source / "zone" / "all" / "common_mp.ff", "common")
    write_file(source / "zone" / "all" / "code_post_gfx_zm.ff", "gfx")
    write_file(source / "zone" / "all" / "so_zclassic_zm_transit.ff", "so")
    write_file(source / "zone" / "all" / "weapons.clump", "clump")
    write_file(source / "zone" / "all" / "weapons.ff", "weapons")
    write_file(source / "zone" / "all" / "weapon_attach_shared.ff", "attach")
    write_file(source / "zone" / "all" / "base.ipak", "ipak")
    write_file(source / "zone" / "all" / "mp_nuketown_2020.ipak", "ipak")
    write_file(source / "zone" / "all" / "afghanistan.ff", "sp")
    write_file(source / "zone" / "all" / "common.ff", "common")
    write_file(source / "zone" / "all" / "frontend.ff", "frontend")
    write_file(source / "zone" / "all" / "so_rts_mp_dockside.ff", "rts")
    write_file(source / "zone" / "all" / "su_tut_mp_drone.ff", "tut")
    write_file(source / "zone" / "all" / "notes.txt", "other")
    write_file(source / "zone" / "english" / "en_mp_turbine.ff", "en mp")
    write_file(source / "zone" / "english" / "en_zm_transit.ff", "en zm")
    write_file(source / "zone" / "english" / "en_ui_mp.ff", "en ui")
    write_file(source / "zone" / "english" / "en_base.ipak", "ipak")
    write_file(source / "zone" / "english" / "en_afghanistan.ff", "sp")
    write_file(source / "zone" / "english" / "en_common.ff", "common")
    write_file(source / "zone" / "english" / "en_so_rts_mp_dockside.ff", "rts")
    return source


EXPECTED_FILES = {
    "binkw32.dll",
    "localization_mp.txt",
    "localization_zm.txt",
    "zone/all/code_post_gfx_zm.ff",
    "zone/all/common_mp.ff",
    "zone/all/mp_turbine.ff",
    "zone/all/so_zclassic_zm_transit.ff",
    "zone/all/weapon_attach_shared.ff",
    "zone/all/weapons.clump",
    "zone/all/weapons.ff",
    "zone/all/zm_transit.ff",
    "zone/english/en_mp_turbine.ff",
    "zone/english/en_ui_mp.ff",
    "zone/english/en_zm_transit.ff",
}


class FilterTests(unittest.TestCase):
    def test_keeps_required_mp_zm_files_and_shared_weapons(self):
        for name in (
            "mp_turbine.ff",
            "zm_transit.ff",
            "common_mp.ff",
            "common_patch_mp.ff",
            "code_post_gfx_zm.ff",
            "patch_mp.ff",
            "patch_zm.ff",
            "so_zclassic_zm_transit.ff",
            "zm_transit_gump_bridge.ff",
            "dlc0_load_mp.ff",
            "dlczm3_load_zm.ff",
            "weapons.ff",
            "weapons.clump",
            "weapon_attach_shared.ff",
        ):
            with self.subTest(name=name):
                self.assertIsNone(deploy_game.skip_reason("all", name))

    def test_keeps_english_mp_zm_files(self):
        for name in (
            "en_common_mp.ff",
            "en_common_zm.ff",
            "en_mp_turbine.ff",
            "en_zm_transit.ff",
            "en_patch_zm.ff",
            "en_ui_mp.ff",
            "en_so_zclassic_zm_transit.ff",
            "en_dlc1_load_zm.ff",
        ):
            with self.subTest(name=name):
                self.assertIsNone(deploy_game.skip_reason("english", name))

    def test_skips_ipak_campaign_rts_tutorial_and_other_files(self):
        cases = (
            ("all", "base.ipak", "ipak"),
            ("all", "mp_nuketown_2020.ipak", "ipak"),
            ("english", "en_base.ipak", "ipak"),
            ("all", "afghanistan.ff", "campaign"),
            ("all", "common.ff", "campaign"),
            ("all", "frontend.ff", "campaign"),
            ("all", "so_cmp_afghanistan.ff", "campaign"),
            ("all", "so_rts_mp_dockside.ff", "campaign"),
            ("all", "su_tut_mp_drone.ff", "campaign"),
            ("english", "en_afghanistan.ff", "campaign"),
            ("english", "en_common.ff", "campaign"),
            ("english", "en_so_rts_mp_dockside.ff", "campaign"),
            ("all", "notes.txt", "other"),
        )
        for zone, name, reason in cases:
            with self.subTest(zone=zone, name=name):
                self.assertEqual(deploy_game.skip_reason(zone, name), reason)


class BuildPlanTests(unittest.TestCase):
    def test_plan_contains_only_server_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            plan = deploy_game.build_plan(source)
            self.assertEqual({item.rel.as_posix() for item in plan.files}, EXPECTED_FILES)
            self.assertEqual(plan.skipped_ipak, 3)
            self.assertEqual(plan.skipped_campaign, 8)
            self.assertEqual(plan.skipped_other, 1)
            self.assertEqual(plan.skipped_total, 12)

    def test_rejects_incomplete_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "incompleto"
            source.mkdir()
            write_file(source / "binkw32.dll", "dll")
            with self.assertRaises(deploy_game.DeployError) as ctx:
                deploy_game.build_plan(source)
            message = str(ctx.exception)
            self.assertIn("localization_mp.txt", message)
            self.assertIn("localization_zm.txt", message)
            self.assertIn("zone/all", message)
            self.assertIn("zone/english", message)

    def test_rejects_zone_without_mp_zm_fastfiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            english = source / "zone" / "english"
            for path in english.iterdir():
                if path.name != "en_base.ipak":
                    path.unlink()
            with self.assertRaises(deploy_game.DeployError) as ctx:
                deploy_game.build_plan(source)
            self.assertIn("nenhum fastfile", str(ctx.exception))


class DeployTests(unittest.TestCase):
    def test_deploy_copies_only_selected_files_and_sets_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            dest = Path(tmp) / "linux" / "game"
            result = deploy_game.deploy_game(source, dest, log=lambda _: None)
            self.assertEqual(result.files, len(EXPECTED_FILES))
            self.assertEqual(result.dest, dest)
            self.assertEqual(result.skipped_ipak, 3)
            self.assertEqual(result.skipped_campaign, 8)
            self.assertEqual(result.skipped_other, 1)
            actual = {
                path.relative_to(dest).as_posix()
                for path in dest.rglob("*")
                if path.is_file()
            }
            self.assertEqual(actual, EXPECTED_FILES)
            for name in ("players", "sound", "video", "zone/french"):
                self.assertFalse((dest / name).exists())
            self.assertEqual((dest / "zone" / "all" / "base.ipak").exists(), False)
            self.assertEqual((dest / "zone" / "all" / "afghanistan.ff").exists(), False)
            self.assertEqual((dest / "sound").exists(), False)
            if os.name == "posix":
                self.assertEqual((dest / "binkw32.dll").stat().st_mode & 0o777, 0o644)
                self.assertEqual((dest / "zone" / "all").stat().st_mode & 0o777, 0o755)
            self.assertTrue((source / "sound" / "audio.sabs").is_file())
            self.assertTrue((source / "zone" / "all" / "base.ipak").is_file())

    def test_refuses_non_empty_destination_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            dest = Path(tmp) / "game"
            write_file(dest / "existente.txt", "manter")
            with self.assertRaises(deploy_game.DeployError) as ctx:
                deploy_game.deploy_game(source, dest, log=lambda _: None)
            self.assertIn("--force", str(ctx.exception))
            self.assertEqual((dest / "existente.txt").read_text(encoding="utf-8"), "manter")
            leftovers = list(dest.parent.glob(".game-deploy-*"))
            self.assertEqual(leftovers, [])

    def test_force_replaces_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            dest = Path(tmp) / "game"
            write_file(dest / "antigo.txt", "antigo")
            result = deploy_game.deploy_game(source, dest, force=True, log=lambda _: None)
            self.assertEqual(result.files, len(EXPECTED_FILES))
            self.assertFalse((dest / "antigo.txt").exists())
            self.assertTrue((dest / "binkw32.dll").is_file())
            self.assertEqual(list(dest.parent.glob(".game-*.backup-*")), [])

    def test_accepts_and_preserves_gitkeep_in_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            dest = Path(tmp) / "game"
            write_file(dest / ".gitkeep", "")
            result = deploy_game.deploy_game(source, dest, log=lambda _: None)
            self.assertEqual(result.files, len(EXPECTED_FILES))
            self.assertTrue((dest / ".gitkeep").is_file())
            self.assertTrue((dest / "binkw32.dll").is_file())
            self.assertEqual(list(dest.parent.glob(".game-*.backup-*")), [])

    def test_dry_run_does_not_write_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            dest = Path(tmp) / "game"
            logs: list[str] = []
            result = deploy_game.deploy_game(source, dest, dry_run=True, log=logs.append)
            self.assertTrue(result.dry_run)
            self.assertEqual(result.files, len(EXPECTED_FILES))
            self.assertFalse(dest.exists())
            self.assertTrue(any("Simulação" in line for line in logs))

    def test_rejects_destination_overlapping_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            with self.assertRaises(deploy_game.DeployError):
                deploy_game.deploy_game(source, source / "game", log=lambda _: None)
            with self.assertRaises(deploy_game.DeployError):
                deploy_game.deploy_game(source, source, force=True, log=lambda _: None)

    def test_rejects_file_as_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            dest = Path(tmp) / "game"
            write_file(dest, "arquivo")
            with self.assertRaises(deploy_game.DeployError):
                deploy_game.deploy_game(source, dest, force=True, log=lambda _: None)

    @unittest.skipIf(os.name == "nt", "guarda específica do WSL/Linux")
    def test_rejects_destination_on_windows_mount(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            with self.assertRaises(deploy_game.DeployError) as ctx:
                deploy_game.deploy_game(
                    source,
                    Path("/mnt/z/t6-server/linux/game"),
                    dry_run=True,
                    log=lambda _: None,
                )
            self.assertIn("WSL", str(ctx.exception))


class CliTests(unittest.TestCase):
    def test_resolve_existing_and_missing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            self.assertEqual(deploy_game.resolve_source_path(str(source)), source.resolve())
            with self.assertRaises(deploy_game.DeployError):
                deploy_game.resolve_source_path(str(Path(tmp) / "nao-existe"))

    def test_main_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_source(tmp)
            dest = Path(tmp) / "game"
            rc = deploy_game.main([str(source), "--dest", str(dest), "--dry-run"])
            self.assertEqual(rc, 0)
            self.assertFalse(dest.exists())

    def test_main_reports_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                deploy_game.main([str(Path(tmp) / "nao-existe")]),
                1,
            )


if __name__ == "__main__":
    unittest.main()
