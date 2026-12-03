"""Regression tests for Issue #81 & Issue #76 archive/publication closure."""
from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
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
import production_lifecycle
import validator
from test_v2_workflow import create_mock_png


class Issue81And76ClosureTests(unittest.TestCase):
    def _build_universal_config(self, root: Path, *, imported_shot: str | None = None, preview_rel: str = "captures/ios_preview.mov"):
        create_mock_png(root / "captures/mac.png", 2880, 1800)
        create_mock_png(root / "captures/ios.png", 1320, 2868)
        create_mock_png(root / "captures/clip.png", 1800, 1200)
        (root / preview_rel).parent.mkdir(parents=True, exist_ok=True)
        (root / preview_rel).write_bytes(b"fake-preview-video")
        return {
            "project": {
                "id": "univ",
                "name": "UniversalApp",
                "bundleId": "com.example.univ",
                "defaultLocale": "en-US",
                "locales": ["en-US", "zh-Hans"],
            },
            "targets": ["mac_16_10", "iphone_6_9", "app_clip_header"],
            "publishing": {
                "platforms": {
                    "MAC_OS": {"version": "1.0.0", "targets": ["mac_16_10"]},
                    "IOS": {"version": "1.0.0", "targets": ["iphone_6_9", "app_clip_header"]},
                }
            },
            "theme": {"background": {"type": "solid", "colors": ["#0F172A"]}},
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "cards": [
                {
                    "id": "mac-only",
                    "headline": "Mac Hero",
                    "screenshot": "captures/mac.png",
                    "targets": ["mac_16_10"],
                    "localizations": {"zh-Hans": {"headline": "Mac 首页", "inheritDefault": True}},
                },
                {
                    "id": "ios-only",
                    "headline": "iOS Hero",
                    "screenshot": imported_shot or "captures/ios.png",
                    "targets": ["iphone_6_9"],
                    "localizations": {"zh-Hans": {"headline": "iOS 首页", "inheritDefault": True}},
                },
                {
                    "id": "clip-card",
                    "headline": "Clip Header",
                    "screenshot": "captures/clip.png",
                    "targets": ["app_clip_header"],
                    "localizations": {"zh-Hans": {"headline": "轻应用", "inheritDefault": True}},
                },
            ],
            "previewVideo": {
                "enabled": False,
                "source": preview_rel,
            },
        }

    def test_verify_archive_scopes_to_manifest_platform_and_sanitizes_internal_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".creative/inputs/video").mkdir(parents=True, exist_ok=True)
            create_mock_png(root / "raw_ios.png", 1320, 2868)
            raw_cfg = self._build_universal_config(root, preview_rel=".creative/inputs/video/source.mov")
            cfg_path = root / "creative.config.json"
            cfg_path.write_text(json.dumps(raw_cfg))

            core = lifecycle.Lifecycle.from_configuration(root, cfg_path)
            imported = core.import_capture((root / "raw_ios.png").read_bytes(), "raw_ios.png", actor="owner")
            raw_cfg["cards"][1]["screenshot"] = imported["path"]
            cfg_path.write_text(json.dumps(raw_cfg))

            # Run a real seal on IOS only (no mac_16_10 in IOS).
            def fake_export(repo_root, config_file, output_dir=None, targets=None, locales=None, progress=None):
                cfg = json.loads(Path(config_file).read_text())
                dims = {"iphone_6_9": (1320, 2868), "app_clip_header": (1800, 1200)}
                artifacts = []
                for loc in locales or cfg["project"]["locales"]:
                    for tgt in targets or cfg["targets"]:
                        for card in cfg["cards"]:
                            if tgt in card.get("targets", []):
                                rel = f"{loc}/{tgt}/{card['id']}.png"
                                p = Path(output_dir) / rel
                                w, h = dims[tgt]
                                create_mock_png(p, w, h)
                                artifacts.append({"name": rel, "path": str(p)})
                return {"status": "PASS", "artifacts": artifacts, "errors": []}

            with mock.patch("production_lifecycle.export_engine") as mocked_export, \
                 mock.patch.object(validator, "run_validation", return_value={"errors": [], "assets": {}, "source_hashes": {}}):
                mocked_export.run_export.side_effect = fake_export
                produced = production_lifecycle.produce(root, cfg_path, platform="IOS")

            core = lifecycle.Lifecycle.from_configuration(root, cfg_path)
            approval = core.approve_design(
                produced["candidate_id"], produced["validation"]["id"], "owner", "msg:design-ok"
            )
            delivery = core.seal(produced["candidate_id"], produced["validation"]["id"], approval["id"])
            package = Path(delivery["local_path"])
            manifest = json.loads((package / "manifest.json").read_text())

            # Verify normal sealed archive passes directly
            verified = delivery_lifecycle.verify_archive(package)
            self.assertTrue(verified["package_verified"])
            self.assertTrue(verified["producer_implementations"])
            self.assertIn("sha256", verified["validator_implementation"])

            # Verify internal namespace paths were sanitized to managed/* (#81-4)
            input_paths = [row["path"] for row in manifest["recipe_inputs"]]
            self.assertTrue(any(p.startswith("recipe/inputs/managed/imports/") for p in input_paths), input_paths)
            self.assertFalse(any("api/inputs" in p for p in input_paths), input_paths)
            recipe = json.loads((package / "recipe/config.json").read_text())
            self.assertTrue(recipe["cards"][1]["screenshot"].startswith("inputs/managed/imports/"))

            # Verify platform-only target fallback in verify_archive (when target omits 'targets' key)
            import shutil
            alt = root / "platform-only-pkg"
            shutil.copytree(package, alt)
            alt_approval = json.loads((alt / "evidence/design-approval.json").read_text())
            alt_approval["target"].pop("targets", None)
            (alt / "evidence/design-approval.json").write_bytes(lifecycle.canonical(alt_approval))
            alt_manifest = json.loads((alt / "manifest.json").read_text())
            alt_manifest["target"].pop("targets", None)
            for row in alt_manifest["files"]:
                if row["path"] == "evidence/design-approval.json":
                    p = alt / "evidence/design-approval.json"
                    row["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
                    row["size_bytes"] = p.stat().st_size
            (alt / "manifest.json").write_bytes(lifecycle.canonical(alt_manifest))
            alt_verified = delivery_lifecycle.verify_archive(alt)
            self.assertTrue(alt_verified["package_verified"])

    def test_aggregate_localizations_and_batch_observe_and_handoff_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".creative").mkdir(exist_ok=True)
            cfg = {
                "project": {"id": "demo", "name": "Demo", "bundleId": "com.example.demo", "defaultLocale": "en-US", "locales": ["en-US"]},
                "targets": ["iphone_duo_outer", "app_clip_header"],
                "theme": {"background": {"type": "solid", "colors": ["#0F172A"]}},
                "archivePolicy": {"schema_version": 1, "mediaMode": "local"},
                "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
                "cards": [
                    {"id": "01", "headline": "Duo", "screenshot": "cap.png", "targets": ["iphone_duo_outer"]},
                    {"id": "02", "headline": "Clip", "screenshot": "clip.png", "targets": ["app_clip_header"]},
                ],
            }
            (root / "creative.config.json").write_text(json.dumps(cfg))
            store = lifecycle.Lifecycle(root, cfg)
            # Create valid PNG inputs & run normal production/seal in local mode
            create_mock_png(root / "cap.png", 1398, 2034)
            create_mock_png(root / "clip.png", 1800, 1200)
            run = store.start_run({"platform": "IOS", "version": "1.0.0", "targets": ["iphone_duo_outer", "app_clip_header"]})
            attempt = store.start_attempt(run["id"], "render", "test")
            work = store.work_path(attempt["id"])
            (work / "inputs").mkdir(parents=True)
            (work / "inputs/cap.png").write_bytes((root / "cap.png").read_bytes())
            (work / "inputs/clip.png").write_bytes((root / "clip.png").read_bytes())
            cap_in = store.register(attempt["id"], work / "inputs/cap.png", "capture", logical_path="cap.png")
            clip_in = store.register(attempt["id"], work / "inputs/clip.png", "capture", logical_path="clip.png")
            create_mock_png(work / "duo.png", 1398, 2034)
            create_mock_png(work / "clip_out.png", 1800, 1200)
            duo_out = store.register(attempt["id"], work / "duo.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/iphone_duo_outer/01.png")
            clip_out = store.register(attempt["id"], work / "clip_out.png", "screenshot", inputs=[clip_in["id"]], logical_path="en-US/app_clip_header/02.png")
            store.finish_attempt(attempt["id"], "succeeded")
            cand = store.select(run["id"], [duo_out["id"], clip_out["id"]])
            val = store.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = store.approve_design(cand["id"], val["id"], "owner", "msg:design")
            delivery = store.seal(cand["id"], val["id"], d_app["id"])

            target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v1", "platform": "IOS"}
            plan = store.plan_publication(delivery["id"], remote_target=target, local_delivery=True)
            store.approve_upload(plan["id"], "owner", "msg:upload-secret-ref")

            shot_asset = plan["assets"][0]
            # Multi-locale aggregate ASC response (#81-1)
            aggregate_response = {
                "localizations": [
                    {
                        "id": "loc-zh",
                        "locale": "zh-Hans",
                        "sets": [{"screenshots": [{"type": "appScreenshots", "id": "other-remote", "attributes": {"sourceFileChecksum": "0" * 32, "assetDeliveryState": {"state": "COMPLETE"}}}]}],
                    },
                    {
                        "id": "loc-en",
                        "locale": "en-US",
                        "sets": [{"screenshots": [{"type": "appScreenshots", "id": "remote-duo-1", "attributes": {"sourceFileChecksum": shot_asset["source_checksum"], "assetDeliveryState": {"state": "COMPLETE"}, "imageAsset": {"width": 1398, "height": 2034}}}]}],
                    },
                ]
            }
            resp_path = root / "agg-screenshots.json"
            resp_bytes = json.dumps(aggregate_response).encode("utf-8")
            resp_path.write_bytes(resp_bytes)
            scope = {
                "target": target,
                "artifact_id": shot_asset["artifact_id"],
                "localization_id": "loc-en",
                "remote_id": "remote-duo-1",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "evidence_reference": "asc:screenshots:list:v1",
            }
            scope_path = root / "scope.json"
            scope_path.write_text(json.dumps(scope))

            norm = subprocess.run(
                [sys.executable, str(CLI), "publication", "normalize-asc-screenshots",
                 "--repo", str(root), "--id", plan["id"],
                 "--response", str(resp_path), "--scope", str(scope_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(norm.returncode, 0, norm.stderr)
            normalized = json.loads(norm.stdout)
            expected_sha = hashlib.sha256(resp_bytes).hexdigest()
            self.assertEqual([o["gate"] for o in normalized["observations"]], ["upload", "processing", "media"])
            self.assertTrue(all(o["evidence_sha256"] == expected_sha for o in normalized["observations"]))

            # Negative fixtures: duplicate localization or mixed envelope must fail
            dup_resp = {"localizations": [aggregate_response["localizations"][1], aggregate_response["localizations"][1]]}
            (root / "dup.json").write_text(json.dumps(dup_resp))
            bad_dup = subprocess.run(
                [sys.executable, str(CLI), "publication", "normalize-asc-screenshots",
                 "--repo", str(root), "--id", plan["id"],
                 "--response", str(root / "dup.json"), "--scope", str(scope_path)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(bad_dup.returncode, 0)
            self.assertIn("Ambiguous ASC response localization", bad_dup.stderr + bad_dup.stdout)

            # Batch consume + idempotent retry (#81-2)
            norm_path = root / "normalized.json"
            norm_path.write_text(norm.stdout)
            batch1 = subprocess.run(
                [sys.executable, str(CLI), "publication", "observe-batch",
                 "--repo", str(root), "--id", plan["id"],
                 "--observations", str(norm_path), "--evidence", str(resp_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(batch1.returncode, 0, batch1.stderr + batch1.stdout)
            b1 = json.loads(batch1.stdout)
            self.assertEqual(b1["recorded_count"], 3)
            self.assertEqual(b1["error_count"], 0)

            batch2 = subprocess.run(
                [sys.executable, str(CLI), "publication", "observe-batch",
                 "--repo", str(root), "--id", plan["id"],
                 "--observations", str(norm_path), "--evidence", str(resp_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(batch2.returncode, 0, batch2.stderr)
            b2 = json.loads(batch2.stdout)
            self.assertEqual(b2["duplicate_count"], 3)
            self.assertEqual(b2["recorded_count"], 0)

            # Partial error batch must return non-zero exit code + structured JSON
            mixed = {"observations": [normalized["observations"][0], {"bad": "field"}]}
            (root / "mixed.json").write_text(json.dumps(mixed))
            batch_err = subprocess.run(
                [sys.executable, str(CLI), "publication", "observe-batch",
                 "--repo", str(root), "--id", plan["id"],
                 "--observations", str(root / "mixed.json"), "--evidence", str(resp_path)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(batch_err.returncode, 0)
            b_err = json.loads(batch_err.stdout)
            self.assertEqual(b_err["error_count"], 1)
            self.assertEqual(b_err["results"][0]["status"], "duplicate")
            self.assertEqual(b_err["results"][1]["status"], "error")

            # Publication status exposes freshness & missing visual evidence
            status = store.publication_status(plan["id"])
            media_gate = next(g for g in status["gates"] if g["artifact_id"] == shot_asset["artifact_id"] and g["gate"] == "media")
            self.assertEqual(media_gate["status"], "UNKNOWN")
            self.assertTrue(media_gate["fresh"])
            self.assertTrue(media_gate["missing_evidence"])

            # Export writes sanitized handoff-summary.json (#81-3)
            exported = store.export_publication(plan["id"], write=True)
            summary_path = Path(exported["handoff_path"]).parent / "handoff-summary.json"
            self.assertTrue(summary_path.is_file())
            summary_text = summary_path.read_text()
            self.assertNotIn("msg:upload-secret-ref", summary_text)
            summary = json.loads(summary_text)
            self.assertFalse(summary["remote_write"])
            self.assertEqual(summary["asc_guidance"]["targets"][0]["target"], "iphone_duo_outer")
            self.assertEqual(len(summary["upload_approvals"]), 1)
            self.assertIn("authorization_reference_sha256", summary["upload_approvals"][0])

    def test_reexport_updates_handoff_summary_supersession_dedup_and_batch_type_errors(self):
        from datetime import timedelta
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".creative").mkdir(exist_ok=True)
            cfg = {
                "project": {"id": "demo", "name": "Demo", "bundleId": "com.example.demo", "defaultLocale": "en-US", "locales": ["en-US"]},
                "targets": ["iphone_duo_outer"],
                "theme": {"background": {"type": "solid", "colors": ["#0F172A"]}},
                "archivePolicy": {"schema_version": 1, "mediaMode": "local"},
                "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
                "cards": [
                    {"id": "01", "headline": "Duo", "screenshot": "cap.png", "targets": ["iphone_duo_outer"]},
                ],
            }
            (root / "creative.config.json").write_text(json.dumps(cfg))
            store = lifecycle.Lifecycle(root, cfg)
            create_mock_png(root / "cap.png", 1398, 2034)
            run = store.start_run({"platform": "IOS", "version": "1.0.0", "targets": ["iphone_duo_outer"]})
            attempt = store.start_attempt(run["id"], "render", "test")
            work = store.work_path(attempt["id"])
            (work / "inputs").mkdir(parents=True)
            (work / "inputs/cap.png").write_bytes((root / "cap.png").read_bytes())
            cap_in = store.register(attempt["id"], work / "inputs/cap.png", "capture", logical_path="cap.png")
            create_mock_png(work / "duo.png", 1398, 2034)
            duo_out = store.register(attempt["id"], work / "duo.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/iphone_duo_outer/01.png")
            store.finish_attempt(attempt["id"], "succeeded")
            cand = store.select(run["id"], [duo_out["id"]])
            val = store.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = store.approve_design(cand["id"], val["id"], "owner", "msg:design")
            delivery = store.seal(cand["id"], val["id"], d_app["id"])

            target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v1", "platform": "IOS"}
            plan = store.plan_publication(delivery["id"], remote_target=target, local_delivery=True)
            plan_sha = hashlib.sha256(lifecycle.canonical(plan)).hexdigest()
            shot_asset = plan["assets"][0]

            # 1) Initial export before upload approval or observations
            exp1 = store.export_publication(plan["id"], write=True)
            summary_path = Path(exp1["handoff_path"]).parent / "handoff-summary.json"
            s1 = json.loads(summary_path.read_text())
            self.assertEqual(s1["upload_approvals"], [])
            processing_gate_s1 = next(g for g in s1["assets"][0]["gates"] if g["gate"] == "processing")
            self.assertEqual(processing_gate_s1["status"], "UNKNOWN")

            # Unchanged re-export skips write cleanly
            mtime_before = summary_path.stat().st_mtime_ns
            store.export_publication(plan["id"], write=True)
            self.assertEqual(summary_path.stat().st_mtime_ns, mtime_before)

            # 2) Record FAIL obs A and PASS obs B -> processing gate CONFLICT
            evidence = b'{"ok": true}'
            ev_sha = hashlib.sha256(evidence).hexdigest()
            t0 = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
            t1 = datetime.now(timezone.utc).isoformat()
            fail_obs = {
                "plan_sha256": plan_sha,
                "target": target,
                "artifact_id": shot_asset["artifact_id"],
                "remote_id": "remote-1",
                "gate": "processing",
                "source": "asc-api",
                "observed_at": t0,
                "evidence_reference": "asc:proc:1",
                "evidence_sha256": ev_sha,
                "facts": {"processing_state": "FAILED"},
            }
            pass_obs = {
                "plan_sha256": plan_sha,
                "target": target,
                "artifact_id": shot_asset["artifact_id"],
                "remote_id": "remote-1",
                "gate": "processing",
                "source": "asc-api",
                "observed_at": t1,
                "evidence_reference": "asc:proc:2",
                "evidence_sha256": ev_sha,
                "facts": {"processing_state": "COMPLETE"},
            }
            obs_a = store.record_observation(plan["id"], fail_obs, evidence)
            store.record_observation(plan["id"], pass_obs, evidence)
            proc_conflict = next(g for g in store.publication_status(plan["id"])["gates"] if g["gate"] == "processing")
            self.assertEqual(proc_conflict["status"], "CONFLICT")

            # Batch resubmit of PASS obs WITH supersedes=[obs_a['id']] must NOT dedup to old B
            pass_superseding = {**pass_obs, "supersedes": [obs_a["id"]]}
            batch_sup = store.record_observations_batch(plan["id"], {"observations": [pass_superseding]}, evidence)
            self.assertEqual(batch_sup["recorded_count"], 1)
            self.assertEqual(batch_sup["duplicate_count"], 0)
            proc_resolved = next(g for g in store.publication_status(plan["id"])["gates"] if g["gate"] == "processing")
            self.assertEqual(proc_resolved["status"], "PASS")

            # Retry with identical supersedes deduplicates cleanly
            batch_sup_retry = store.record_observations_batch(plan["id"], {"observations": [pass_superseding]}, evidence)
            self.assertEqual(batch_sup_retry["duplicate_count"], 1)
            self.assertEqual(batch_sup_retry["recorded_count"], 0)

            # 3) Batch with malformed observed_at: None followed by valid item continues and preserves item errors
            malformed = {**pass_obs, "gate": "upload", "observed_at": None, "facts": {"found": True, "source_checksum": shot_asset["source_checksum"]}}
            valid_upload = {**pass_obs, "gate": "upload", "facts": {"found": True, "source_checksum": shot_asset["source_checksum"]}}
            batch_mixed = store.record_observations_batch(plan["id"], {"observations": [malformed, valid_upload]}, evidence)
            self.assertFalse(batch_mixed["all_succeeded"])
            self.assertEqual(batch_mixed["error_count"], 1)
            self.assertEqual(batch_mixed["recorded_count"], 1)
            self.assertEqual(batch_mixed["results"][0]["status"], "error")
            self.assertEqual(batch_mixed["results"][1]["status"], "recorded")

            # Omitted supersedes vs [] deduplicates cleanly on valid_upload
            batch_empty_sup = store.record_observations_batch(plan["id"], {"observations": [{**valid_upload, "supersedes": []}]}, evidence)
            self.assertEqual(batch_empty_sup["duplicate_count"], 1)
            self.assertEqual(batch_empty_sup["recorded_count"], 0)

            # Unknown supersedes ID is reported as per-item error and does not abort following valid items
            unknown_sup = {**pass_obs, "supersedes": ["0" * 32]}
            batch_unknown_sup = store.record_observations_batch(plan["id"], {"observations": [unknown_sup, valid_upload]}, evidence)
            self.assertFalse(batch_unknown_sup["all_succeeded"])
            self.assertEqual(batch_unknown_sup["error_count"], 1)
            self.assertEqual(batch_unknown_sup["duplicate_count"], 1)
            self.assertEqual(batch_unknown_sup["results"][0]["status"], "error")
            self.assertIn("Unknown superseded observation identity", batch_unknown_sup["results"][0]["error"])
            self.assertEqual(batch_unknown_sup["results"][1]["status"], "duplicate")

            # 4) Subsequent export after upload approval + observations atomically updates handoff-summary.json
            store.approve_upload(plan["id"], "owner", "msg:upload-after")
            store.export_publication(plan["id"], write=True)
            s2 = json.loads(summary_path.read_text())
            self.assertEqual(len(s2["upload_approvals"]), 1)
            proc_s2 = next(g for g in s2["assets"][0]["gates"] if g["gate"] == "processing")
            self.assertEqual(proc_s2["status"], "PASS")

            # Symlink guard remains enforced on handoff-summary.json
            summary_path.unlink()
            summary_path.symlink_to(root / "cap.png")
            with self.assertRaisesRegex(ValueError, "symlink"):
                store.export_publication(plan["id"], write=True)
