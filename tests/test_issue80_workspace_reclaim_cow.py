"""Regression tests for Issue #80: workspace cache/attempt inventory, reclamation, and APFS CoW staging."""
from __future__ import annotations

import errno
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parents[0]
SCRIPTS = ROOT / "plugins/app-store-creative/skills/app-store-creative/runtime/scripts"
CLI = ROOT / "plugins/app-store-creative/scripts/app_store_creative.py"

for _p in (str(SCRIPTS), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import artifact_lifecycle as lifecycle
import delivery_lifecycle
import safe_staging
from test_v2_workflow import create_mock_png


class Issue80WorkspaceReclaimCowTests(unittest.TestCase):
    def _config(self, *, diagnostic_days: int = 14) -> dict:
        return {
            "project": {
                "id": "demo",
                "name": "Demo",
                "bundleId": "com.example.demo",
                "defaultLocale": "en-US",
                "locales": ["en-US"],
            },
            "targets": ["mac_16_10"],
            "theme": {"background": {"type": "solid", "colors": ["#0F172A"]}},
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {
                "schema_version": 1,
                "mediaBudgetBytes": 1073741824,
                "diagnosticRetentionDays": diagnostic_days,
            },
            "cards": [{"id": "01", "headline": "Hero", "screenshot": "captures/mac.png"}],
        }

    def test_workspace_inventory_and_safe_reclamation_preserve_cas_diagnostics_and_interrupted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            create_mock_png(root / "captures/mac.png", 2880, 1800)
            cfg = self._config(diagnostic_days=14)
            (root / "creative.config.json").write_text(json.dumps(cfg))
            core = lifecycle.Lifecycle.from_configuration(root)

            # 1. Completed attempt backed by CAS + sealed delivery
            run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
            done_att = core.start_attempt(run["id"], "render", "owner")
            work_done = core.work_path(done_att["id"])
            (work_done / "inputs/captures").mkdir(parents=True)
            (work_done / "inputs/captures/mac.png").write_bytes((root / "captures/mac.png").read_bytes())
            cap_in = core.register(done_att["id"], work_done / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
            create_mock_png(work_done / "shot.png", 2880, 1800)
            shot = core.register(done_att["id"], work_done / "shot.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01.png")
            core.finish_attempt(done_att["id"], "succeeded")
            cand = core.select(run["id"], [shot["id"]])
            val = core.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
            delivery = core.seal(cand["id"], val["id"], d_app["id"])

            # 2. Failed attempt diagnostic (retained by default)
            fail_att = core.start_attempt(run["id"], "render", "owner")
            work_fail = core.work_path(fail_att["id"])
            work_fail.mkdir(parents=True, exist_ok=True)
            diag_file = work_fail / "crash.log"
            diag_file.write_text("stderr diagnostic output")
            core.finish_attempt(fail_att["id"], "failed", reason="simulated render failure")

            # 3. Active / interrupted attempt (no outcome record -> strictly protected)
            active_att = core.start_attempt(run["id"], "capture", "owner")
            work_active = core.work_path(active_att["id"])
            work_active.mkdir(parents=True, exist_ok=True)
            active_file = work_active / "partial.png"
            active_file.write_bytes(b"in-progress-capture")

            # 4. Grouped cache directories under .cache
            ios_walk = core.paths.cache / "ios_walk"
            ios_walk.mkdir(parents=True, exist_ok=True)
            (ios_walk / "walk.bin").write_bytes(b"X" * 4096)

            # Read-only inventory CLI
            inv_res = subprocess.run(
                [sys.executable, str(CLI), "cleanup", "workspace-inventory", "--repo", str(root)],
                capture_output=True, text=True,
            )
            self.assertEqual(inv_res.returncode, 0, inv_res.stderr)
            inv = json.loads(inv_res.stdout)
            self.assertFalse(inv["reclamation_executed"])
            self.assertEqual(inv["cache_groups"][0]["group"], "ios_walk")
            self.assertEqual(inv["cache_groups"][0]["bytes"], 4096)
            self.assertGreater(inv["planned_eligible_bytes"], 4096)

            by_att = {row["attempt_id"]: row for row in inv["attempts"]}
            self.assertEqual(by_att[done_att["id"]]["classification"], "completed_attempt_eligible")
            self.assertEqual(by_att[fail_att["id"]]["classification"], "failed_diagnostic_retained")
            self.assertEqual(by_att[active_att["id"]]["classification"], "protected_active")

            # Execute reclamation CLI
            rec_res = subprocess.run(
                [sys.executable, str(CLI), "cleanup", "reclaim-workspace",
                 "--repo", str(root), "--actor", "owner", "--reason", "free workspace cache", "--confirm", "RECLAIM"],
                capture_output=True, text=True,
            )
            self.assertEqual(rec_res.returncode, 0, rec_res.stderr)
            rec = json.loads(rec_res.stdout)
            self.assertTrue(rec["reclamation_executed"])
            self.assertEqual(rec["reclaimed_bytes"], inv["planned_eligible_bytes"])
            self.assertIn(active_att["id"], rec["protected_attempts"])

            # Verify post-reclamation invariants
            self.assertTrue((core.paths.cache / ".gitignore").is_file())
            self.assertFalse((ios_walk / "walk.bin").exists())
            self.assertFalse(work_done.exists())
            self.assertTrue(diag_file.is_file())
            self.assertTrue(active_file.is_file())

            # Sealed archive verification and delivery status MUST still pass!
            self.assertEqual(core.delivery_status(delivery["id"])["local_status"], "PASS")
            self.assertTrue(delivery_lifecycle.verify_archive(Path(delivery["local_path"]))["package_verified"])

    def test_expired_diagnostics_reclaimed_only_when_explicitly_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cfg = self._config(diagnostic_days=0)
            (root / "creative.config.json").write_text(json.dumps(cfg))
            core = lifecycle.Lifecycle.from_configuration(root)

            run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
            fail_att = core.start_attempt(run["id"], "render", "owner")
            work_fail = core.work_path(fail_att["id"])
            work_fail.mkdir(parents=True, exist_ok=True)
            diag_file = work_fail / "crash.log"
            diag_file.write_text("expired diagnostic")
            core.finish_attempt(fail_att["id"], "failed", reason="boom")

            inv = core.workspace_inventory(keep_failed_diagnostics=False, diagnostic_retention_days=0)
            self.assertEqual(inv["attempts"][0]["classification"], "failed_diagnostic_eligible")
            res = core.reclaim_workspace("owner", "purge expired diag", include_expired_diagnostics=True)
            self.assertGreater(res["reclaimed_bytes"], 0)
            self.assertFalse(diag_file.exists())

    def test_clone_or_copy_preserves_source_isolation_and_falls_back_on_cross_fs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            src = root / "source.bin"
            dst = root / "dest.bin"
            src.write_bytes(b"immutable-cas-payload")

            mode = safe_staging.clone_or_copy(src, dst)
            if sys.platform == "darwin":
                self.assertIn(mode, ("clonefile", "copy"))
            else:
                self.assertEqual(mode, "copy")
            self.assertEqual(dst.read_bytes(), b"immutable-cas-payload")

            # Mutating cloned copy must NEVER alter source bytes (CoW write isolation)
            dst.write_bytes(b"mutated-writable-copy")
            self.assertEqual(src.read_bytes(), b"immutable-cas-payload")

            # Simulated EXDEV fallback produces identical copy
            dst_exdev = root / "dest_exdev.bin"
            with mock.patch("safe_staging.ctypes.CDLL") as cdll_mock, \
                 mock.patch("safe_staging.ctypes.get_errno", return_value=errno.EXDEV):
                cdll_mock.return_value.clonefile.return_value = -1
                fallback_mode = safe_staging.clone_or_copy(src, dst_exdev)
            self.assertEqual(fallback_mode, "copy")
            self.assertEqual(dst_exdev.read_bytes(), b"immutable-cas-payload")

    def test_reclaim_preserves_object_root_inside_cache_and_empty_active_attempt_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            create_mock_png(root / "captures/mac.png", 2880, 1800)
            cfg = self._config()
            cfg["storage"] = {
                "workspaceRoot": ".creative",
                "objectRoot": ".creative/.cache/objects",
                "releaseRoot": "creative-releases",
                "publicationRoot": "creative-publications",
            }
            (root / "creative.config.json").write_text(json.dumps(cfg))
            core = lifecycle.Lifecycle.from_configuration(root)

            # Register CAS artifact while objectRoot lives under .creative/.cache/objects
            run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
            done_att = core.start_attempt(run["id"], "render", "owner")
            work_done = core.work_path(done_att["id"])
            (work_done / "inputs/captures").mkdir(parents=True)
            (work_done / "inputs/captures/mac.png").write_bytes((root / "captures/mac.png").read_bytes())
            cap_in = core.register(done_att["id"], work_done / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
            core.finish_attempt(done_att["id"], "succeeded")

            # Empty completed attempt (excluded when include_completed_attempts=False)
            done_empty_att = core.start_attempt(run["id"], "render", "owner")
            work_done_empty = core.work_path(done_empty_att["id"])
            (work_done_empty / "empty_sub").mkdir(parents=True)
            core.finish_attempt(done_empty_att["id"], "succeeded")

            # Active attempt with empty subdirs (must NEVER be pruned)
            active_att = core.start_attempt(run["id"], "capture", "owner")
            work_active = core.work_path(active_att["id"])
            (work_active / "inputs").mkdir(parents=True)

            # Sibling cache group junk
            sibling = core.paths.cache / "thumbs" / "tmp.bin"
            sibling.parent.mkdir(parents=True, exist_ok=True)
            sibling.write_bytes(b"Z" * 1024)

            inv = core.workspace_inventory()
            group_names = {g["group"] for g in inv["cache_groups"]}
            self.assertEqual(group_names, {"thumbs"})
            self.assertNotIn("objects", group_names)

            # Reclaim with include_cache=False, include_completed_attempts=False preserves empty active & excluded dirs
            rec_noop = core.reclaim_workspace(
                "owner",
                "noop check",
                include_cache=False,
                include_completed_attempts=False,
            )
            self.assertEqual(rec_noop["reclaimed_files"], 0)
            self.assertIn(active_att["id"], rec_noop["protected_attempts"])
            self.assertTrue((work_active / "inputs").is_dir())
            self.assertTrue((work_done_empty / "empty_sub").is_dir())

            # Full reclaim deletes sibling cache and selected completed attempts while leaving objects & active dirs intact
            rec_full = core.reclaim_workspace("owner", "prune cache and completed")
            self.assertGreater(rec_full["reclaimed_files"], 0)
            self.assertFalse(sibling.exists())
            self.assertFalse(work_done.exists())
            self.assertFalse(work_done_empty.exists())
            self.assertTrue((work_active / "inputs").is_dir())
            verified = core.verify_artifact(cap_in["id"])
            self.assertEqual(verified["id"], cap_in["id"])
