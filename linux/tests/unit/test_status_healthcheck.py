import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

import support
from support import read_json, write_file

import healthcheck
import status as status_mod


def valid_payload(**overrides):
    payload = {
        "schema_version": 1,
        "state": "HEALTHY",
        "reason": "heartbeat",
        "pid": 123,
        "exit_code": None,
        "mode": "t6mp",
        "net_port": 4976,
        "log_path": "/data/main/logs/test.log",
        "timeouts": {"startup": 120.0, "heartbeat": 15.0, "map_load": 60.0, "stop_grace": 15.0},
        "started_at": "2026-12-20T00:00:00.000Z",
        "started_at_unix": 100.0,
        "updated_at": "2026-12-20T00:00:10.000Z",
        "updated_at_unix": 200.0,
        "last_heartbeat": {
            "at": "2026-12-20T00:00:09.000Z",
            "at_unix": 199.0,
            "age_seconds": 1.0,
            "sequence": 5,
        },
        "map_changes": 2,
    }
    payload.update(overrides)
    return payload


class StatusModuleTests(unittest.TestCase):
    def test_iso_utc(self):
        self.assertEqual(status_mod.iso_utc(0), "1970-01-01T00:00:00.000Z")
        parsed = datetime.fromisoformat(status_mod.iso_utc(1700000000.5).replace("Z", "+00:00"))
        self.assertEqual(parsed.timestamp(), 1700000000.5)

    def test_atomic_write_json_mode_and_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "status.json"
            status_mod.atomic_write_json(str(path), {"b": 1, "a": 2}, mode=0o600)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(read_json(path), {"a": 2, "b": 1})
            self.assertEqual([p.name for p in path.parent.iterdir()], ["status.json"])
            status_mod.atomic_write_json(str(path), {"a": 3}, mode=0o644)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
            self.assertEqual(read_json(path), {"a": 3})
            self.assertEqual([p.name for p in path.parent.iterdir()], ["status.json"])

    def test_atomic_write_replaces_symlink_itself(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.json"
            target.write_text('{"velho": true}', encoding="utf-8")
            link = Path(tmp) / "status.json"
            os.symlink(target, link)
            status_mod.atomic_write_json(str(link), {"novo": True})
            self.assertFalse(link.is_symlink())
            self.assertEqual(read_json(link), {"novo": True})
            self.assertEqual(read_json(target), {"velho": True})

    def test_build_payload(self):
        snap = {
            "state": "HEALTHY",
            "reason": "heartbeat",
            "last_heartbeat": valid_payload()["last_heartbeat"],
            "map_changes": 3,
        }
        payload = status_mod.build_payload(
            snapshot=snap,
            pid=4321,
            exit_code=None,
            mode="t6zm",
            net_port=4976,
            log_path="/data/main/logs/zm.log",
            timeouts={"startup": 1.0, "heartbeat": 2.0, "map_load": 3.0, "stop_grace": 4.0},
            started_wall=100.0,
            updated_wall=250.5,
        )
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["state"], "HEALTHY")
        self.assertEqual(payload["reason"], "heartbeat")
        self.assertEqual(payload["pid"], 4321)
        self.assertIsNone(payload["exit_code"])
        self.assertEqual(payload["mode"], "t6zm")
        self.assertEqual(payload["map_changes"], 3)
        self.assertEqual(payload["started_at"], status_mod.iso_utc(100.0))
        self.assertEqual(payload["started_at_unix"], 100.0)
        self.assertEqual(payload["updated_at_unix"], 250.5)
        self.assertEqual(payload["last_heartbeat"], snap["last_heartbeat"])

        overridden = status_mod.build_payload(
            snapshot=snap,
            state="UNHEALTHY",
            reason="process_exit",
            pid=4321,
            exit_code=3,
            mode="t6zm",
            net_port=4976,
            log_path="/x",
            timeouts={},
            started_wall=100.0,
            updated_wall=260.0,
        )
        self.assertEqual(overridden["state"], "UNHEALTHY")
        self.assertEqual(overridden["reason"], "process_exit")
        self.assertEqual(overridden["exit_code"], 3)
        self.assertEqual(overridden["last_heartbeat"], snap["last_heartbeat"])


class HealthcheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "status.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, payload=None, raw=None):
        if raw is not None:
            self.path.write_text(raw, encoding="utf-8")
        else:
            self.path.write_text(json.dumps(payload), encoding="utf-8")

    def check(self, now=210.0, max_age=15.0):
        return healthcheck.check_status(str(self.path), max_age=max_age, now=now)

    def test_healthy_states_accepted(self):
        for state in ("STARTING", "HEALTHY", "LOADING_MAP"):
            payload = valid_payload(state=state, updated_at_unix=200.0)
            if state == "STARTING":
                payload["last_heartbeat"] = None
            with self.subTest(state=state):
                self.write(payload)
                ok, msg = self.check()
                self.assertTrue(ok, msg)
                self.assertIn(f"state={state}", msg)

    def test_unhealthy_stopping_and_bad_heartbeat_rejected(self):
        for state in ("UNHEALTHY", "STOPPING"):
            self.write(valid_payload(state=state))
            ok, msg = self.check()
            self.assertFalse(ok)
            self.assertIn(f"state={state}", msg)
        self.write(valid_payload(state="HEALTHY", last_heartbeat=None))
        ok, _ = self.check()
        self.assertFalse(ok)
        self.write(valid_payload(state="LOADING_MAP", last_heartbeat=None))
        self.assertFalse(self.check()[0])

    def test_missing_file(self):
        ok, msg = self.check()
        self.assertFalse(ok)
        self.assertIn("ausente", msg)

    def test_invalid_json_and_schema(self):
        self.write(raw="{nao json")
        self.assertFalse(self.check()[0])
        self.write(raw="[]")
        self.assertFalse(self.check()[0])
        self.write(valid_payload(schema_version=2))
        self.assertFalse(self.check()[0])
        self.write(valid_payload(state="BAD"))
        self.assertFalse(self.check()[0])
        self.write(valid_payload(reason=""))
        self.assertFalse(self.check()[0])
        self.write(valid_payload(reason=None))
        self.assertFalse(self.check()[0])

    def test_invalid_timestamps_and_staleness(self):
        self.write(valid_payload(updated_at_unix=200.0))
        self.assertFalse(healthcheck.check_status(str(self.path), max_age=15.0, now=215.1)[0])
        self.assertTrue(healthcheck.check_status(str(self.path), max_age=15.0, now=215.0)[0])
        self.assertFalse(healthcheck.check_status(str(self.path), max_age=15.0, now=194.9)[0])
        self.assertTrue(healthcheck.check_status(str(self.path), max_age=15.0, now=195.1)[0])
        for bad in (None, True, "200", float("nan"), float("inf")):
            self.write(valid_payload(updated_at_unix=bad))
            with self.subTest(bad=bad):
                self.assertFalse(self.check()[0])
        payload = valid_payload()
        del payload["updated_at_unix"]
        self.write(payload)
        self.assertFalse(self.check()[0])

    def test_oversized_file_rejected(self):
        payload = valid_payload(padding="x" * (healthcheck.MAX_STATUS_BYTES + 10))
        self.write(payload)
        ok, msg = self.check()
        self.assertFalse(ok)
        self.assertIn("grande demais", msg)

    def test_cli_exit_codes(self):
        script = str(support.SRC / "healthcheck.py")
        now = time.time()
        self.write(valid_payload(updated_at_unix=now))
        good = subprocess.run(
            [sys.executable, script, "--status-file", str(self.path), "--max-age", "15"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(good.returncode, 0)
        self.assertIn("ok state=HEALTHY", good.stdout)

        self.write(valid_payload(state="UNHEALTHY", reason="heartbeat_timeout", updated_at_unix=now))
        bad = subprocess.run(
            [sys.executable, script, "--status-file", str(self.path), "--max-age", "15"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(bad.returncode, 1)
        self.assertIn("state=UNHEALTHY", bad.stderr)

        stale = valid_payload(updated_at_unix=now - 100)
        self.write(stale)
        result = subprocess.run(
            [sys.executable, script, "--status-file", str(self.path), "--max-age", "15"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("desatualizado", result.stderr)

        missing = subprocess.run(
            [sys.executable, script, "--status-file", str(self.root / "nao-existe.json")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(missing.returncode, 1)


if __name__ == "__main__":
    unittest.main()
