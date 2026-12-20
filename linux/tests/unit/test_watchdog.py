import os
import tempfile
import unittest
from pathlib import Path

from watchdog import MAX_PARTIAL, Watchdog


class FakeClock:
    def __init__(self):
        self.mono = 100.0
        self.wall = 1_700_000_000.0

    def monotonic(self):
        return self.mono

    def time(self):
        return self.wall

    def advance(self, seconds):
        self.mono += seconds
        self.wall += seconds


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.log = self.root / "main" / "logs" / "test.log"
        self.log.parent.mkdir(parents=True)
        self.clock = FakeClock()

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, startup=10.0, heartbeat=4.0, map_load=3.0):
        return Watchdog(
            str(self.log),
            startup_timeout=startup,
            heartbeat_timeout=heartbeat,
            map_load_timeout=map_load,
            monotonic=self.clock.monotonic,
            wall=self.clock.time,
        )

    def append(self, text: str):
        with open(self.log, "ab") as handle:
            handle.write(text.encode("latin-1"))

    def test_old_heartbeats_never_count_and_timeout(self):
        self.append("  0:00 T6_WATCHDOG_HEARTBEAT 99\r\n")
        wd = self.make(startup=10.0, heartbeat=4.0)
        self.assertEqual(wd.snapshot()["state"], "STARTING")
        self.assertIsNone(wd.snapshot()["last_heartbeat"])
        self.clock.advance(1.0)
        self.assertEqual(wd.poll()["state"], "STARTING")

        self.append("  0:01 T6_WATCHDOG_HEARTBEAT 1\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["reason"], "heartbeat")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 1)
        self.assertEqual(snap["last_heartbeat"]["at_unix"], self.clock.wall)
        self.assertTrue(snap["last_heartbeat"]["at"].endswith("Z"))
        self.assertEqual(snap["last_heartbeat"]["age_seconds"], 0.0)

        self.clock.advance(3.0)
        self.assertEqual(wd.poll()["state"], "HEALTHY")
        self.clock.advance(1.1)
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "heartbeat_timeout")
        self.assertTrue(wd.is_terminal_failure)
        self.assertAlmostEqual(snap["last_heartbeat"]["age_seconds"], 4.1)

        # terminal: heartbeats posteriores não recuperam o watchdog
        self.append("  0:02 T6_WATCHDOG_HEARTBEAT 2\r\n")
        self.assertEqual(wd.poll()["state"], "UNHEALTHY")
        wd.stop("signal")
        self.assertEqual(wd.snapshot()["state"], "UNHEALTHY")

    def test_startup_timeout_and_missing_file(self):
        wd = self.make(startup=10.0)
        self.clock.advance(9.9)
        self.assertEqual(wd.poll()["state"], "STARTING")
        self.clock.advance(0.2)
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "startup_timeout")

    def test_existing_old_log_startup_timeout(self):
        self.append("T6_WATCHDOG_HEARTBEAT 7\r\n")
        wd = self.make(startup=2.0, heartbeat=1.0)
        self.clock.advance(2.1)
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "startup_timeout")
        self.assertIsNone(snap["last_heartbeat"])

    def test_partial_lines_and_long_partial(self):
        wd = self.make(startup=10.0, heartbeat=5.0)
        self.append("  0:00 T6_WATCHDOG_HEART")
        self.clock.advance(0.5)
        self.assertEqual(wd.poll()["state"], "STARTING")
        self.append("BEAT 1\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 1)

        self.append("  0:02 T6_WATCHDOG_HEARTBEAT 2\r")  # sem \n ainda
        self.clock.advance(0.5)
        self.assertEqual(wd.poll()["last_heartbeat"]["sequence"], 1)
        self.append("\n")
        self.assertEqual(wd.poll()["last_heartbeat"]["sequence"], 2)

        # linha enorme sem newline não cresce o buffer indefinidamente
        self.append("x" * (MAX_PARTIAL + 50_000))
        self.clock.advance(0.1)
        wd.poll()
        self.assertLessEqual(len(wd._partial), MAX_PARTIAL)
        self.append("\r\n  0:03 T6_WATCHDOG_HEARTBEAT 3\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 3)

    def test_map_transition_tolerance_and_reset(self):
        self.log.touch()
        wd = self.make(startup=10.0, heartbeat=2.0, map_load=5.0)
        self.append("T6_WATCHDOG_HEARTBEAT 5\r\n")
        self.assertEqual(wd.poll()["state"], "HEALTHY")

        self.append("ShutdownGame: 123\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "LOADING_MAP")
        self.assertEqual(snap["reason"], "map_change")
        self.assertEqual(snap["map_changes"], 1)

        # Em LOADING_MAP vale MAP_LOAD_TIMEOUT, não HEARTBEAT_TIMEOUT.
        self.clock.advance(2.5)
        self.assertEqual(wd.poll()["state"], "LOADING_MAP")
        self.clock.advance(2.6)
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "map_load_timeout")

    def test_map_transition_recovers_with_new_heartbeat_and_initgame(self):
        self.log.touch()
        wd = self.make(startup=10.0, heartbeat=2.0, map_load=5.0)
        self.append("T6_WATCHDOG_HEARTBEAT 6\r\n")
        self.assertEqual(wd.poll()["state"], "HEALTHY")

        self.append("ShutdownGame:\r\n----\r\nInitGame: \\gametype\\tdm\r\nInitGame: \\gametype\\tdm\r\n")
        self.clock.advance(1.0)
        snap = wd.poll()
        self.assertEqual(snap["state"], "LOADING_MAP")
        self.assertEqual(snap["map_changes"], 1)

        self.append("T6_WATCHDOG_HEARTBEAT 1\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 1)
        self.assertEqual(snap["map_changes"], 1)

        # InitGame estando HEALTHY também inicia transição
        self.clock.advance(1.0)
        self.append("InitGame: \\mapname\\mp_turbine\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "LOADING_MAP")
        self.assertEqual(snap["map_changes"], 2)
        self.clock.advance(5.1)
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "map_load_timeout")

    def test_empty_server_no_false_positive(self):
        self.log.touch()
        wd = self.make(startup=5.0, heartbeat=4.0, map_load=3.0)
        for seq in range(1, 121):
            self.clock.advance(2.0)
            self.append(f"  0:02 T6_WATCHDOG_HEARTBEAT {seq}\r\n")
            snap = wd.poll()
            self.assertEqual(snap["state"], "HEALTHY", seq)
            self.assertEqual(snap["last_heartbeat"]["sequence"], seq)

    def test_copytruncate_resets_offset(self):
        self.log.touch()
        wd = self.make(startup=10.0, heartbeat=3.0)
        for seq in range(1, 5):
            self.append(f"  0:00 T6_WATCHDOG_HEARTBEAT {seq}\r\n")
            self.assertEqual(wd.poll()["state"], "HEALTHY")
        inode_before = self.log.stat().st_ino
        old_size = self.log.stat().st_size

        # copytruncate: mesmo inode, arquivo volta a 0 e escreve linha menor
        with open(self.log, "wb") as handle:
            handle.write(b"  0:00 T6_WATCHDOG_HEARTBEAT 1\r\n")
        self.assertLess(self.log.stat().st_size, old_size)
        self.assertEqual(self.log.stat().st_ino, inode_before)
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 1)

        # truncar sem bytes novos não mascara timeout
        self.clock.advance(3.1)
        with open(self.log, "wb"):
            pass
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "heartbeat_timeout")

    def test_truncate_then_continue_writing_same_inode(self):
        self.log.touch()
        wd = self.make(startup=10.0, heartbeat=10.0)
        self.append("T6_WATCHDOG_HEARTBEAT 10\r\n")
        self.assertEqual(wd.poll()["last_heartbeat"]["sequence"], 10)
        with open(self.log, "wb"):
            pass
        self.clock.advance(0.1)
        self.assertEqual(wd.poll()["state"], "HEALTHY")
        self.append("T6_WATCHDOG_HEARTBEAT 2\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 2)

    def test_rotation_rename_new_inode(self):
        self.log.touch()
        wd = self.make(startup=10.0, heartbeat=5.0)
        self.append("T6_WATCHDOG_HEARTBEAT 4\r\n")
        self.assertEqual(wd.poll()["last_heartbeat"]["sequence"], 4)

        old = self.log.with_suffix(".old")
        os.rename(self.log, old)
        self.clock.advance(0.2)
        self.assertEqual(wd.poll()["state"], "HEALTHY")
        self.append_to(old, "T6_WATCHDOG_HEARTBEAT 99\r\n")
        self.assertEqual(wd.poll()["last_heartbeat"]["sequence"], 4)

        self.clock.advance(0.2)
        self.append("T6_WATCHDOG_HEARTBEAT 1\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 1)

    def append_to(self, path: Path, text: str):
        with open(path, "ab") as handle:
            handle.write(text.encode("latin-1"))

    def test_recreated_stale_file_is_ignored_until_eof(self):
        wd = self.make(startup=10.0, heartbeat=10.0)
        self.clock.advance(0.1)
        # arquivo antigo recriado com mtime anterior ao watchdog
        path = self.log
        path.write_bytes(b"T6_WATCHDOG_HEARTBEAT 7\r\n")
        old_ts = self.clock.wall - 100.0
        os.utime(path, (old_ts, old_ts))
        snap = wd.poll()
        self.assertEqual(snap["state"], "STARTING")
        self.assertIsNone(snap["last_heartbeat"])

        self.append("T6_WATCHDOG_HEARTBEAT 1\r\n")
        snap = wd.poll()
        self.assertEqual(snap["state"], "HEALTHY")
        self.assertEqual(snap["last_heartbeat"]["sequence"], 1)

    def test_missing_after_healthy_times_out(self):
        self.log.touch()
        wd = self.make(startup=10.0, heartbeat=4.0)
        self.append("T6_WATCHDOG_HEARTBEAT 1\r\n")
        self.assertEqual(wd.poll()["state"], "HEALTHY")
        self.log.unlink()
        self.clock.advance(1.0)
        self.assertEqual(wd.poll()["state"], "HEALTHY")
        self.clock.advance(3.1)
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "heartbeat_timeout")

    def test_stop_prevents_further_evaluation(self):
        wd = self.make(startup=1.0, heartbeat=1.0)
        wd.stop("signal")
        self.assertEqual(wd.snapshot()["state"], "STOPPING")
        self.assertEqual(wd.snapshot()["reason"], "signal")
        self.clock.advance(1000.0)
        snap = wd.poll()
        self.assertEqual(snap["state"], "STOPPING")
        self.assertFalse(wd.is_terminal_failure)

    def test_non_regular_or_directory_path_does_not_crash(self):
        self.log.unlink(missing_ok=True)
        self.log.mkdir()
        wd = self.make(startup=2.0)
        self.clock.advance(1.0)
        self.assertEqual(wd.poll()["state"], "STARTING")
        self.clock.advance(1.1)
        snap = wd.poll()
        self.assertEqual(snap["state"], "UNHEALTHY")
        self.assertEqual(snap["reason"], "startup_timeout")


if __name__ == "__main__":
    unittest.main()
