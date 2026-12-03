"""Regression tests for Phase 1 performance quick wins."""
from __future__ import annotations

import json
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parents[0]
SCRIPTS = ROOT / "plugins/app-store-creative/skills/app-store-creative/runtime/scripts"
GITHUB = ROOT / ".github"

for _p in (str(SCRIPTS), str(GITHUB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_engine
import run_sharded_tests
import runtime_identity


class Phase1QuickWinsTests(unittest.TestCase):
    def test_local_server_binds_ephemeral_port_skips_fqdn_and_exits_quickly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cfg = root / "creative.config.json"
            cfg.write_text(json.dumps({"project": {"id": "demo"}, "cards": []}))

            t0 = time.monotonic()
            with mock.patch.object(socket, "getfqdn", side_effect=AssertionError("getfqdn must not be called")):
                with export_engine.LocalServerContext(root, cfg) as ctx:
                    self.assertGreater(ctx.port, 0)
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 1.0, f"LocalServerContext start+stop took {elapsed:.2f}s")

    def test_runtime_identity_default_snapshot_caches_and_returns_isolated_copy(self):
        first = runtime_identity.snapshot()
        second = runtime_identity.snapshot()
        self.assertEqual(first, second)
        first["sha256"] = "0" * 64
        self.assertEqual(runtime_identity.snapshot(), second)

    def test_lpt_weighted_sharding_balances_heavy_files_across_shards(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            names = [
                "test_heavy_a.py",
                "test_heavy_b.py",
                "test_heavy_c.py",
                "test_heavy_d.py",
                "test_light_1.py",
                "test_light_2.py",
                "test_light_3.py",
                "test_light_4.py",
            ]
            for name in names:
                (tdir / name).write_text("import unittest\n")
            weights = {
                "test_heavy_a.py": 90.0,
                "test_heavy_b.py": 80.0,
                "test_heavy_c.py": 70.0,
                "test_heavy_d.py": 60.0,
            }
            shards = [
                run_sharded_tests.discover_and_shard(tdir, "test_*.py", s, 4, weights=weights)
                for s in (1, 2, 3, 4)
            ]
            heavy_set = {"test_heavy_a.py", "test_heavy_b.py", "test_heavy_c.py", "test_heavy_d.py"}
            for shard_files in shards:
                self.assertEqual(len([f for f in shard_files if f.name in heavy_set]), 1)
            all_assigned = [f.name for s in shards for f in s]
            self.assertEqual(sorted(all_assigned), sorted(names))
