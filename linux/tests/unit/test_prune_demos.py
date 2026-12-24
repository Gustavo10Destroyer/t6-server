"""Testes do script de limpeza de demos."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import prune_demos  # noqa: E402

from support import write_file  # noqa: E402


class PruneDemosTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "demos"
        self.root.mkdir()
        self.now = 2_000_000_000.0
        self.old = self.now - 15 * 86400
        self.fresh = self.now - 1 * 86400

    def tearDown(self):
        self.tmp.cleanup()

    def make_demo(
        self,
        relative: str,
        *,
        content: str = "demo",
        mtime: float | None = None,
    ) -> Path:
        path = write_file(self.root / relative, content)
        stamp = self.fresh if mtime is None else mtime
        os.utime(path, (stamp, stamp))
        return path

    def test_removes_only_expired_demo_groups(self):
        old_demo = self.make_demo("mp-1/old_match.demo", mtime=self.old)
        old_meta = self.make_demo("mp-1/old_match.json", mtime=self.old)
        new_demo = self.make_demo("mp-1/new_match.demo")
        new_meta = self.make_demo("mp-1/new_match.json")
        note = self.make_demo("mp-1/notes.txt", mtime=self.old)
        orphan = self.make_demo("mp-1/orphan.data", mtime=self.old)

        result = prune_demos.prune_demos(self.root, days=14, now=self.now)

        self.assertFalse(old_demo.exists())
        self.assertFalse(old_meta.exists())
        self.assertFalse(orphan.exists())
        self.assertTrue(new_demo.exists())
        self.assertTrue(new_meta.exists())
        self.assertTrue(note.exists())
        self.assertEqual(result["groups"], 2)
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["bytes"], 12)
        self.assertEqual(result["errors"], [])

    def test_group_is_kept_when_any_member_is_recent(self):
        demo = self.make_demo("zm-1/active.demo", mtime=self.old)
        meta = self.make_demo("zm-1/active.json", mtime=self.fresh)

        result = prune_demos.prune_demos(self.root, days=14, now=self.now)

        self.assertTrue(demo.exists())
        self.assertTrue(meta.exists())
        self.assertEqual(result["files"], 0)

    def test_dry_run_does_not_delete(self):
        demo = self.make_demo("mp-1/old.demo", content="1234", mtime=self.old)
        meta = self.make_demo("mp-1/old.json", content="12", mtime=self.old)

        logs: list[str] = []
        original_log = prune_demos._log
        prune_demos._log = logs.append
        try:
            result = prune_demos.prune_demos(
                self.root, days=14, dry_run=True, now=self.now, verbose=True
            )
        finally:
            prune_demos._log = original_log

        self.assertTrue(demo.exists())
        self.assertTrue(meta.exists())
        self.assertEqual(result["groups"], 1)
        self.assertEqual(result["files"], 2)
        self.assertEqual(result["bytes"], 6)
        self.assertEqual(len(logs), 2)

    def test_symlinks_are_not_followed_or_deleted(self):
        outside = Path(self.tmp.name) / "outside.demo"
        write_file(outside, "manter")
        os.utime(outside, (self.old, self.old))
        link = self.root / "link.demo"
        os.symlink(outside, link)

        result = prune_demos.prune_demos(self.root, days=14, now=self.now)

        self.assertTrue(link.is_symlink())
        self.assertTrue(outside.exists())
        self.assertEqual(result["files"], 0)

    def test_missing_root_is_noop(self):
        result = prune_demos.prune_demos(
            self.root / "inexistente", days=14, now=self.now
        )
        self.assertTrue(result["missing"])
        self.assertEqual(result["files"], 0)


if __name__ == "__main__":
    unittest.main()
