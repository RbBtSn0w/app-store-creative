"""Regression tests for Issue #79: manifest-anchored clean-clone publications and consolidated .creative control plane."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parents[0]
SCRIPTS = ROOT / "plugins/app-store-creative/skills/app-store-creative/runtime/scripts"
CLI = ROOT / "plugins/app-store-creative/scripts/app_store_creative.py"

for _p in (str(SCRIPTS), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import artifact_lifecycle as lifecycle
import configuration_layers
import storage_paths
from test_v2_workflow import create_mock_png


class Issue79PortableControlPlaneTests(unittest.TestCase):
    def _git(self, repo: Path, *args: str) -> str:
        res = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

    def _consolidated_config(self) -> dict:
        return {
            "project": {
                "id": "keytales",
                "name": "KeyTales",
                "bundleId": "com.example.keytales",
                "defaultLocale": "en-US",
                "locales": ["en-US"],
            },
            "targets": ["mac_16_10"],
            "theme": {"background": {"type": "solid", "colors": ["#0F172A"]}},
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "cards": [
                {
                    "id": "01-hero",
                    "headline": "Type & Play",
                    "screenshot": "captures/mac.png",
                }
            ],
        }

    def test_consolidated_layout_discovery_external_state_and_worktree_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            state_dir = base / "state-root"
            repo_a = base / "wt-a"
            repo_b = base / "wt-b"
            for r in (repo_a, repo_b):
                (r / ".creative").mkdir(parents=True)
                (r / ".creative/config.json").write_text(json.dumps(self._consolidated_config()))

            old_env = os.environ.get("CREATIVE_STATE_DIR")
            os.environ["CREATIVE_STATE_DIR"] = str(state_dir)
            try:
                core_a = lifecycle.Lifecycle.from_configuration(repo_a)
                core_b = lifecycle.Lifecycle.from_configuration(repo_b)
                self.assertEqual(core_a.paths.releases, repo_a / ".creative/releases")
                self.assertEqual(core_a.paths.publications, repo_a / ".creative/publications")
                self.assertTrue(core_a.paths.workspace.is_relative_to(state_dir))
                self.assertTrue(core_b.paths.workspace.is_relative_to(state_dir))
                self.assertNotEqual(core_a.paths.workspace, core_b.paths.workspace)

                policy = core_a.git_policy("git")
                self.assertIn("/.creative/config.local.json", policy["gitignore"])
                self.assertNotIn("/.creative/", policy["gitignore"])
                self.assertEqual(
                    sorted(policy["tracked_roots"]),
                    [".creative/publications", ".creative/releases"],
                )

                # Dual-config conflict must reject without --config
                (repo_a / "creative.config.json").write_text(json.dumps(self._consolidated_config()))
                with self.assertRaisesRegex(ValueError, "Conflicting project configurations"):
                    configuration_layers.discover_config_path(repo_a)
                # Explicit --config resolves cleanly
                explicit = configuration_layers.discover_config_path(repo_a, ".creative/config.json")
                self.assertEqual(explicit, (repo_a / ".creative/config.json").resolve())
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env

    def test_squash_merged_clean_clone_discovers_and_verifies_publication_without_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            state_dir = base / "creative-state"
            prod_repo = base / "prod"
            bare_remote = base / "remote.git"
            clean_clone = base / "clean-clone"
            prod_repo.mkdir()
            (prod_repo / ".creative").mkdir()
            create_mock_png(prod_repo / "captures/mac.png", 2880, 1800)
            cfg = self._consolidated_config()
            (prod_repo / ".creative/config.json").write_text(json.dumps(cfg))

            self._git(prod_repo, "init", "-b", "main")
            self._git(prod_repo, "config", "user.name", "Test")
            self._git(prod_repo, "config", "user.email", "test@example.invalid")
            (prod_repo / ".gitignore").write_text("/.creative/config.local.json\n")
            self._git(prod_repo, "add", ".creative/config.json", "captures/mac.png", ".gitignore")
            self._git(prod_repo, "commit", "-m", "chore: initial app config")
            self._git(prod_repo, "checkout", "-b", "feat/creative-pack")

            env = {**os.environ, "CREATIVE_STATE_DIR": str(state_dir)}
            old_env = os.environ.get("CREATIVE_STATE_DIR")
            os.environ["CREATIVE_STATE_DIR"] = str(state_dir)
            try:
                core = lifecycle.Lifecycle.from_configuration(prod_repo)
                run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
                attempt = core.start_attempt(run["id"], "render", "test")
                work = core.work_path(attempt["id"])
                (work / "inputs/captures").mkdir(parents=True)
                (work / "inputs/captures/mac.png").write_bytes((prod_repo / "captures/mac.png").read_bytes())
                cap_in = core.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
                create_mock_png(work / "out.png", 2880, 1800)
                shot = core.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01-hero.png")
                core.finish_attempt(attempt["id"], "succeeded")
                cand = core.select(run["id"], [shot["id"]])
                val = core.validate_candidate(cand["id"])
                self.assertEqual(val["status"], "PASS", val["errors"])
                d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
                delivery = core.seal(cand["id"], val["id"], d_app["id"])

                self._git(prod_repo, "add", ".creative/releases")
                self._git(prod_repo, "commit", "-m", "chore: commit sealed delivery")
                delivery_commit = self._git(prod_repo, "rev-parse", "HEAD")

                target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v-mac", "platform": "MAC_OS"}
                plan = core.plan_publication(delivery["id"], archive_commit=delivery_commit, remote_target=target)
                core.approve_upload(plan["id"], "owner", "msg:upload")
                raw_ev = b'{"status":"COMPLETE"}'
                core.record_observation(
                    plan["id"],
                    {
                        "plan_sha256": hashlib.sha256(lifecycle.canonical(plan)).hexdigest(),
                        "target": target,
                        "artifact_id": plan["assets"][0]["artifact_id"],
                        "remote_id": "remote-shot-1",
                        "gate": "processing",
                        "source": "asc-cli",
                        "observed_at": datetime.now(timezone.utc).isoformat(),
                        "evidence_reference": "asc:screenshots:list:v-mac",
                        "evidence_sha256": hashlib.sha256(raw_ev).hexdigest(),
                        "facts": {"processing_state": "COMPLETE"},
                    },
                    raw_ev,
                )
                core.export_publication(plan["id"], write=True)

                # Simulate cache purge inside external state before squash (#79 acceptance #3)
                cache_file = core.paths.cache / "ios_walk" / "temp.bin"
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(b"regenerable-cache")
                for p in list(core.paths.cache.rglob("*")):
                    if p.is_file() and p.name != ".gitignore":
                        p.unlink()
                self.assertEqual(core.delivery_status(delivery["id"])["local_status"], "PASS")

                # Commit publication and squash-merge onto main, removing delivery_commit from main history!
                self._git(prod_repo, "add", ".creative/publications")
                self._git(prod_repo, "commit", "-m", "chore: commit publication")
                self._git(prod_repo, "checkout", "main")
                self._git(prod_repo, "merge", "--squash", "feat/creative-pack")
                self._git(prod_repo, "commit", "-m", "feat: squash creative artifacts into main")
                self._git(prod_repo, "branch", "-D", "feat/creative-pack")

                subprocess.run(["git", "init", "--bare", str(bare_remote)], check=True, capture_output=True)
                self._git(prod_repo, "remote", "add", "origin", str(bare_remote))
                self._git(prod_repo, "push", "origin", "main")

                # Clean single-branch clone with fresh empty CREATIVE_STATE_DIR (NO producer workspace!)
                subprocess.run(
                    ["git", "clone", "--no-local", "--single-branch", "-b", "main", str(bare_remote), str(clean_clone)],
                    check=True, capture_output=True,
                )
                clean_state = base / "clean-state"
                clean_env = {**os.environ, "CREATIVE_STATE_DIR": str(clean_state)}

                listed = subprocess.run(
                    [sys.executable, str(CLI), "publication", "list", "--repo", str(clean_clone)],
                    capture_output=True, text=True, env=clean_env,
                )
                self.assertEqual(listed.returncode, 0, listed.stderr)
                listed_data = json.loads(listed.stdout)
                self.assertEqual(len(listed_data["publications"]), 1)
                self.assertEqual(listed_data["publications"][0]["id"], plan["id"])

                status_res = subprocess.run(
                    [sys.executable, str(CLI), "publication", "status", "--repo", str(clean_clone), "--id", plan["id"]],
                    capture_output=True, text=True, env=clean_env,
                )
                self.assertEqual(status_res.returncode, 0, status_res.stderr)
                status_data = json.loads(status_res.stdout)
                self.assertTrue(status_data["content_verified"])
                self.assertFalse(status_data["archive_commit_present"])
                self.assertTrue(status_data["historical_approval_verified"])
                self.assertEqual(status_data["upload_approval"], "approved")
                proc_gate = next(g for g in status_data["gates"] if g["gate"] == "processing")
                self.assertEqual(proc_gate["status"], "PASS")

                pub_dir = clean_clone / ".creative/publications" / plan["id"]
                inspect_res = subprocess.run(
                    [sys.executable, str(CLI), "publication", "inspect", "--repo", str(clean_clone), "--path", str(pub_dir)],
                    capture_output=True, text=True, env=clean_env,
                )
                self.assertEqual(inspect_res.returncode, 0, inspect_res.stderr)
                inspect_data = json.loads(inspect_res.stdout)
                self.assertTrue(inspect_data["content_verified"])
                self.assertEqual(inspect_data["source_mode"], "portable-publication")
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env

    def test_unexported_workspace_plan_discovery_target_validation_and_consolidated_save_relocate(self):
        import shutil
        import urllib.request
        import export_engine
        import publication_lifecycle
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            state_dir = base / "state-root"
            repo = base / "repo"
            (repo / ".creative").mkdir(parents=True)
            create_mock_png(repo / "captures/mac.png", 2880, 1800)
            cfg = self._consolidated_config()
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "local"}
            cfg_path = repo / ".creative/config.json"
            cfg_path.write_text(json.dumps(cfg))

            old_env = os.environ.get("CREATIVE_STATE_DIR")
            os.environ["CREATIVE_STATE_DIR"] = str(state_dir)
            try:
                core = lifecycle.Lifecycle.from_configuration(repo, cfg_path)
                run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
                attempt = core.start_attempt(run["id"], "render", "test")
                work = core.work_path(attempt["id"])
                (work / "inputs/captures").mkdir(parents=True)
                (work / "inputs/captures/mac.png").write_bytes((repo / "captures/mac.png").read_bytes())
                cap_in = core.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
                create_mock_png(work / "out.png", 2880, 1800)
                shot = core.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01-hero.png")
                core.finish_attempt(attempt["id"], "succeeded")
                cand = core.select(run["id"], [shot["id"]])
                val = core.validate_candidate(cand["id"])
                self.assertEqual(val["status"], "PASS", val["errors"])
                d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
                delivery = core.seal(cand["id"], val["id"], d_app["id"])

                target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v-mac", "platform": "MAC_OS"}
                plan = core.plan_publication(delivery["id"], remote_target=target, local_delivery=True)

                # 1) Unexported workspace plan must be discoverable via list_publications()
                listed = core.list_publications()
                self.assertEqual(listed["source"], "workspace")
                self.assertEqual([row["id"] for row in listed["publications"]], [plan["id"]])

                # Export passing portable publication for observation target tampering check
                core.approve_upload(plan["id"], "owner", "msg:upload")
                raw_ev = b'{"status":"COMPLETE"}'
                ev_sha = hashlib.sha256(raw_ev).hexdigest()
                plan_sha = hashlib.sha256(lifecycle.canonical(plan)).hexdigest()
                shot_id = plan["assets"][0]["artifact_id"]
                now_iso = datetime.now(timezone.utc).isoformat()
                for gate, facts in (
                    ("upload", {"found": True, "source_checksum": plan["assets"][0]["source_checksum"]}),
                    ("processing", {"processing_state": "COMPLETE"}),
                    ("media", {"media_verified": True, "image_width": 2880, "image_height": 1800}),
                ):
                    core.record_observation(
                        plan["id"],
                        {
                            "plan_sha256": plan_sha,
                            "target": target,
                            "artifact_id": shot_id,
                            "remote_id": "remote-shot-1",
                            "gate": gate,
                            "source": "human-review" if gate == "media" else "asc-cli",
                            "observed_at": now_iso,
                            "evidence_reference": f"asc:{gate}:1",
                            "evidence_sha256": ev_sha,
                            "facts": facts,
                        },
                        raw_ev,
                    )
                core.export_publication(plan["id"], write=True)

                # 2) Tamper exported observation target -> inspect_portable_publication must reject it
                tampered_dir = base / "tampered-pub"
                shutil.copytree(core.paths.publications / plan["id"], tampered_dir)
                for obs_file in sorted((tampered_dir / "observations").glob("*.json")):
                    doc = json.loads(obs_file.read_text())
                    doc["target"] = {**doc["target"], "app_id": "999-foreign"}
                    obs_file.write_bytes(lifecycle.canonical(doc))
                inspected = publication_lifecycle.inspect_portable_publication(repo, tampered_dir)
                self.assertNotEqual(inspected["status"], "PASS")
                self.assertFalse(inspected["remote_verified"])
                self.assertTrue(any("target differs from publication plan" in err for err in inspected["errors"]), inspected["errors"])

                # 3) Studio POST /api/config on consolidated .creative/config.json with owned workspace succeeds
                with export_engine.LocalServerContext(repo, cfg_path) as ctx:
                    get_req = urllib.request.Request(f"http://127.0.0.1:{ctx.port}/api/config")
                    with urllib.request.urlopen(get_req, timeout=5) as resp:
                        etag = resp.headers["ETag"]
                    save_req = urllib.request.Request(
                        f"http://127.0.0.1:{ctx.port}/api/config",
                        data=json.dumps({**cfg, "connectedTrack": True}).encode("utf-8"),
                        headers={"Content-Type": "application/json", "If-Match": etag},
                        method="POST",
                    )
                    with urllib.request.urlopen(save_req, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)

                # 4) Relocation planning with only workspaceRoot keeps consolidated releases/publications consistently
                layers = configuration_layers.load(repo, cfg_path)
                req_storage = {"workspaceRoot": str(base / "moved-ws")}
                reloc_plan = configuration_layers.plan_storage_change(layers, req_storage)
                reloc_target, _ = core._relocation_targets(req_storage, layers.config)
                self.assertEqual(reloc_target.binding(), reloc_plan["target_binding"])
                self.assertEqual(reloc_target.releases, repo / ".creative/releases")
                self.assertEqual(reloc_target.publications, repo / ".creative/publications")
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env

    def test_studio_default_discovery_merged_publication_pagination_and_consolidated_ppo_handoff(self):
        from unittest import mock
        import studio_server
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            state_dir = base / "state-root"
            repo = base / "repo"
            (repo / ".creative").mkdir(parents=True)
            create_mock_png(repo / "captures/mac.png", 1320, 2868)
            cfg = {
                "project": {
                    "id": "demo",
                    "name": "Demo",
                    "bundleId": "com.example.demo",
                    "appStoreId": "111",
                    "defaultLocale": "en-US",
                    "locales": ["en-US"],
                },
                "targets": ["iphone_6_9"],
                "publishing": {"platform": "IOS", "version": "1.0.0", "appId": "111"},
                "theme": {"background": {"type": "solid", "colors": ["#0F172A"]}},
                "archivePolicy": {"schema_version": 1, "mediaMode": "local"},
                "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
                "cards": [{"id": "01-hero", "headline": "Hero", "screenshot": "captures/mac.png"}],
                "experiments": {
                    "exp-1": {
                        "name": "Contrast test",
                        "trafficProportion": 50,
                        "hypothesis": "Bold contrast improves conversion",
                        "platform": "IOS",
                        "policy": {"testedChange": "background", "locales": ["en-US"], "targets": ["iphone_6_9"]},
                        "treatments": {
                            "warm": {"name": "Warm", "theme": {"background": {"type": "solid", "colors": ["#1E293B"]}}}
                        },
                    }
                },
            }
            cfg_path = repo / ".creative/config.json"
            cfg_path.write_text(json.dumps(cfg))

            # 1) Default Studio startup discovers .creative/config.json without explicit config_path
            captured = {}
            def fake_httpd(address, handler):
                captured["handler"] = handler
                srv = mock.MagicMock()
                srv.serve_forever.side_effect = KeyboardInterrupt
                return srv

            with mock.patch.object(studio_server, "ThreadingHTTPServer", side_effect=fake_httpd):
                studio_server.run_studio_server(port=0, repo_root=repo, config_path=None)
            self.assertEqual(captured["handler"].config_path, cfg_path)

            old_env = os.environ.get("CREATIVE_STATE_DIR")
            os.environ["CREATIVE_STATE_DIR"] = str(state_dir)
            try:
                core = lifecycle.Lifecycle.from_configuration(repo)
                run = core.start_run({"platform": "IOS", "version": "1.0.0"})
                attempt = core.start_attempt(run["id"], "render", "test")
                work = core.work_path(attempt["id"])
                (work / "inputs/captures").mkdir(parents=True)
                (work / "inputs/captures/mac.png").write_bytes((repo / "captures/mac.png").read_bytes())
                cap_in = core.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
                create_mock_png(work / "out.png", 1320, 2868)
                shot = core.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/iphone_6_9/01-hero.png")
                core.finish_attempt(attempt["id"], "succeeded")
                cand = core.select(run["id"], [shot["id"]])
                val = core.validate_candidate(cand["id"])
                self.assertEqual(val["status"], "PASS", val["errors"])
                d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
                delivery = core.seal(cand["id"], val["id"], d_app["id"])

                # 2) Merged & deduplicated pagination across workspace + portable publications
                target = {"app_id": "111", "bundle_id": "com.example.demo", "version_id": "v1", "platform": "IOS"}
                pub_ids = []
                for idx in range(3):
                    plan = core.plan_publication(delivery["id"], remote_target=target, local_delivery=True)
                    core.export_publication(plan["id"], write=True)
                    pub_ids.append(plan["id"])

                seen_ws = []
                cursor = None
                while True:
                    page = core.list_publications(limit=1, cursor=cursor)
                    self.assertLessEqual(len(page["publications"]), 1)
                    seen_ws.extend([row["id"] for row in page["publications"]])
                    cursor = page["next_cursor"]
                    if cursor is None:
                        break
                self.assertEqual(len(seen_ws), 3)
                self.assertEqual(set(seen_ws), set(pub_ids))

                # Portable-only clean-clone pagination (empty CREATIVE_STATE_DIR)
                os.environ["CREATIVE_STATE_DIR"] = str(base / "clean-state-pagination")
                clean_core = lifecycle.Lifecycle.from_configuration(repo)
                seen_portable = []
                cursor = None
                while True:
                    page = clean_core.list_publications(limit=1, cursor=cursor)
                    self.assertEqual(page["source"], "portable-publication")
                    self.assertLessEqual(len(page["publications"]), 1)
                    seen_portable.extend([row["id"] for row in page["publications"]])
                    cursor = page["next_cursor"]
                    if cursor is None:
                        break
                self.assertEqual(len(seen_portable), 3)
                self.assertEqual(set(seen_portable), set(pub_ids))

                # 3) PPO handoff & deployed_assets preserve consolidated .creative/releases path
                os.environ["CREATIVE_STATE_DIR"] = str(state_dir)
                handoff_path = repo / "handoff.json"
                handoff_res = subprocess.run(
                    [sys.executable, str(CLI), "ppo", "handoff", "--repo", str(repo),
                     "--experiment", "exp-1",
                     "--baseline-delivery", delivery["id"],
                     "--treatment-delivery", f"warm:{delivery['id']}",
                     "--output", str(handoff_path)],
                    capture_output=True, text=True, env={**os.environ, "CREATIVE_STATE_DIR": str(state_dir)},
                )
                self.assertEqual(handoff_res.returncode, 0, handoff_res.stderr)
                handoff = json.loads(handoff_path.read_text())
                self.assertTrue(handoff["control"]["delivery_exists"], handoff["control"])
                self.assertTrue(handoff["treatments"][0]["delivery_exists"], handoff["treatments"])
                self.assertIn(".creative/releases", handoff["control"]["delivery_path"])

                import ppo_assessment
                assets = ppo_assessment.deployed_assets(repo, cfg, handoff, handoff["control"], consolidated_layout=True)
                self.assertIn("en-US/iphone_6_9/01-hero.png", assets)
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env

    def test_symlinked_config_rejected_future_observation_rejected_and_named_archive_repo_resolved(self):
        import shutil
        import publication_lifecycle
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            # 1) Symlinked config rejection (both default discovery and explicit config path)
            target_dir = base / "external-target"
            target_dir.mkdir()
            (target_dir / "creative.config.json").write_text(json.dumps(self._consolidated_config()))
            (target_dir / "creative.config.local.json").write_text(
                json.dumps({"schema_version": 1, "project_id": "keytales", "storage": {"workspaceRoot": "ext-ws"}})
            )
            sym_repo = base / "sym-repo"
            sym_repo.mkdir()
            sym_cfg = sym_repo / "creative.config.json"
            sym_cfg.symlink_to(target_dir / "creative.config.json")
            self.assertEqual(configuration_layers.discover_config_path(sym_repo), sym_cfg)
            self.assertEqual(configuration_layers.discover_config_path(sym_repo, "creative.config.json"), sym_cfg)
            with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                configuration_layers.load(sym_repo, sym_cfg)
            with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                lifecycle.Lifecycle.from_configuration(sym_repo)

            # Consolidated symlink also rejected without falling back
            con_repo = base / "con-sym-repo"
            (con_repo / ".creative").mkdir(parents=True)
            (con_repo / ".creative/config.json").symlink_to(target_dir / "creative.config.json")
            self.assertFalse(configuration_layers.is_consolidated_config_path(con_repo, con_repo / ".creative/config.json"))
            with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                lifecycle.Lifecycle.from_configuration(con_repo)

            # 2) & 3) Future-dated portable observation rejection + named archive_repository fallback
            repo = base / "prod-repo"
            archive_wt = base / "archive-wt"
            repo.mkdir()
            archive_wt.mkdir()
            (repo / ".creative").mkdir()
            create_mock_png(repo / "captures/mac.png", 2880, 1800)
            cfg = self._consolidated_config()
            (repo / ".creative/config.json").write_text(json.dumps(cfg))
            (repo / ".gitignore").write_text("/.creative/config.local.json\n")

            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.name", "Test")
            self._git(repo, "config", "user.email", "test@example.invalid")
            self._git(repo, "add", ".creative/config.json", "captures/mac.png", ".gitignore")
            self._git(repo, "commit", "-m", "init repo")

            self._git(archive_wt, "init", "-b", "main")
            self._git(archive_wt, "config", "user.name", "Test")
            self._git(archive_wt, "config", "user.email", "test@example.invalid")

            local_cfg_path = repo / ".creative/config.local.json"
            local_cfg = {
                "schema_version": 1,
                "project_id": "keytales",
                "storage": {},
                "archiveRepositories": {"pub_store": {"root": str(archive_wt)}},
            }
            local_cfg_path.write_text(json.dumps(local_cfg))

            old_env = os.environ.get("CREATIVE_STATE_DIR")
            state_dir = base / "state-named"
            os.environ["CREATIVE_STATE_DIR"] = str(state_dir)
            try:
                core = lifecycle.Lifecycle.from_configuration(repo)
                run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
                attempt = core.start_attempt(run["id"], "render", "test")
                work = core.work_path(attempt["id"])
                (work / "inputs/captures").mkdir(parents=True)
                (work / "inputs/captures/mac.png").write_bytes((repo / "captures/mac.png").read_bytes())
                cap_in = core.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
                create_mock_png(work / "out.png", 2880, 1800)
                shot = core.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01-hero.png")
                core.finish_attempt(attempt["id"], "succeeded")
                cand = core.select(run["id"], [shot["id"]])
                val = core.validate_candidate(cand["id"])
                self.assertEqual(val["status"], "PASS", val["errors"])
                d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
                delivery = core.seal(cand["id"], val["id"], d_app["id"])

                # Copy sealed delivery into the named archive worktree and commit it there (NOT in main repo)
                rel_pkg = Path(delivery["local_path"]).relative_to(core.paths.releases)
                archive_rel = Path("archives") / rel_pkg
                dest_pkg = archive_wt / archive_rel
                dest_pkg.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(delivery["local_path"], dest_pkg)
                self._git(archive_wt, "add", str(archive_rel))
                self._git(archive_wt, "commit", "-m", "commit sealed archive in named repo")
                archive_commit = self._git(archive_wt, "rev-parse", "HEAD")

                target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v-mac", "platform": "MAC_OS"}
                plan = core.plan_publication(
                    delivery["id"],
                    archive_commit=archive_commit,
                    remote_target=target,
                    archive_repository="pub_store",
                    archive_path=archive_rel.as_posix(),
                )
                core.approve_upload(plan["id"], "owner", "msg:upload")
                raw_ev = b'{"status":"COMPLETE"}'
                ev_sha = hashlib.sha256(raw_ev).hexdigest()
                plan_sha = hashlib.sha256(lifecycle.canonical(plan)).hexdigest()
                shot_id = plan["assets"][0]["artifact_id"]
                now_iso = datetime.now(timezone.utc).isoformat()
                for gate, facts in (
                    ("upload", {"found": True, "source_checksum": plan["assets"][0]["source_checksum"]}),
                    ("processing", {"processing_state": "COMPLETE"}),
                    ("media", {"media_verified": True, "image_width": 2880, "image_height": 1800}),
                ):
                    core.record_observation(
                        plan["id"],
                        {
                            "plan_sha256": plan_sha,
                            "target": target,
                            "artifact_id": shot_id,
                            "remote_id": "remote-shot-1",
                            "gate": gate,
                            "source": "human-review" if gate == "media" else "asc-cli",
                            "observed_at": now_iso,
                            "evidence_reference": f"asc:{gate}:1",
                            "evidence_sha256": ev_sha,
                            "facts": facts,
                        },
                        raw_ev,
                    )
                core.export_publication(plan["id"], write=True)

                # Reject future-dated and naive exported observations
                future_dir = base / "future-pub"
                shutil.copytree(core.paths.publications / plan["id"], future_dir)
                for obs_file in sorted((future_dir / "observations").glob("*.json")):
                    doc = json.loads(obs_file.read_text())
                    doc["observed_at"] = "2099-01-01T00:00:00+00:00"
                    obs_file.write_bytes(lifecycle.canonical(doc))
                future_inspected = publication_lifecycle.inspect_portable_publication(archive_wt, future_dir, max_age_seconds=1)
                self.assertNotEqual(future_inspected["status"], "PASS")
                self.assertFalse(future_inspected["remote_verified"])
                self.assertTrue(any("not in the future" in err for err in future_inspected["errors"]), future_inspected["errors"])

                # Portable status fallback with fresh CREATIVE_STATE_DIR resolves named archive_repository
                os.environ["CREATIVE_STATE_DIR"] = str(base / "clean-named-state")
                clean_core = lifecycle.Lifecycle.from_configuration(repo)
                fallback_status = clean_core.publication_status(plan["id"])
                self.assertEqual(fallback_status["source_mode"], "portable-publication")
                self.assertTrue(fallback_status["content_verified"], fallback_status)
                self.assertTrue(fallback_status["archive_commit_present"], fallback_status)
                self.assertEqual(fallback_status["status"], "PASS", fallback_status)

                # Missing archiveRepositories entry fails closed instead of reading project root
                local_cfg["archiveRepositories"] = {}
                local_cfg_path.write_text(json.dumps(local_cfg))
                missing_core = lifecycle.Lifecycle.from_configuration(repo)
                missing_status = missing_core.publication_status(plan["id"])
                self.assertFalse(missing_status["content_verified"])
                self.assertNotEqual(missing_status["status"], "PASS")
                self.assertTrue(
                    any("Named archive repository has no host-local access configuration" in err for err in missing_status["errors"]),
                    missing_status["errors"],
                )
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env

    def test_unresolved_workspace_authority_parity_and_tampered_portable_assets_or_supersession_rejected(self):
        import shutil
        import publication_lifecycle
        with tempfile.TemporaryDirectory() as raw_tmp:
            # Verify unresolved parent (e.g. /var/folders/... on macOS) matches resolved authority
            raw_root = Path(raw_tmp)
            res_root = raw_root.resolve()
            (res_root / "captures").mkdir(parents=True)
            create_mock_png(res_root / "captures/mac.png", 2880, 1800)
            cfg = self._consolidated_config()
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "local"}
            (res_root / "creative.config.json").write_text(json.dumps(cfg))

            core_raw = lifecycle.Lifecycle(raw_root, cfg, raw_root / "creative.config.json")
            core_resolved = lifecycle.Lifecycle.from_configuration(res_root, res_root / "creative.config.json")
            self.assertEqual(core_raw.config_path, core_resolved.config_path)
            with core_raw.transaction():
                pass
            with core_resolved.transaction():
                pass

            # Symlink config still rejected in direct Lifecycle(...)
            sym_cfg = res_root / "sym.json"
            sym_cfg.symlink_to(res_root / "creative.config.json")
            with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                lifecycle.Lifecycle(res_root, cfg, sym_cfg)

            # Build real sealed portable publication to test asset tamper and cross-gate supersession
            run = core_resolved.start_run({"platform": "MAC_OS", "version": "1.0.0"})
            attempt = core_resolved.start_attempt(run["id"], "render", "test")
            work = core_resolved.work_path(attempt["id"])
            (work / "inputs/captures").mkdir(parents=True)
            (work / "inputs/captures/mac.png").write_bytes((res_root / "captures/mac.png").read_bytes())
            cap_in = core_resolved.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
            create_mock_png(work / "out.png", 2880, 1800)
            shot = core_resolved.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01-hero.png")
            core_resolved.finish_attempt(attempt["id"], "succeeded")
            cand = core_resolved.select(run["id"], [shot["id"]])
            val = core_resolved.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = core_resolved.approve_design(cand["id"], val["id"], "owner", "msg:design")
            delivery = core_resolved.seal(cand["id"], val["id"], d_app["id"])

            target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v-mac", "platform": "MAC_OS"}
            plan = core_resolved.plan_publication(delivery["id"], remote_target=target, local_delivery=True)
            core_resolved.approve_upload(plan["id"], "owner", "msg:upload")
            raw_ev = b'{"status":"OK"}'
            ev_sha = hashlib.sha256(raw_ev).hexdigest()
            plan_sha = hashlib.sha256(lifecycle.canonical(plan)).hexdigest()
            shot_id = plan["assets"][0]["artifact_id"]
            now_iso = datetime.now(timezone.utc).isoformat()
            media_fail = core_resolved.record_observation(
                plan["id"],
                {
                    "plan_sha256": plan_sha,
                    "target": target,
                    "artifact_id": shot_id,
                    "remote_id": "remote-shot-1",
                    "gate": "media",
                    "source": "human-review",
                    "observed_at": now_iso,
                    "evidence_reference": "asc:media:fail",
                    "evidence_sha256": ev_sha,
                    "facts": {"media_verified": False},
                },
                raw_ev,
            )
            for gate, facts in (
                ("upload", {"found": True, "source_checksum": plan["assets"][0]["source_checksum"]}),
                ("processing", {"processing_state": "COMPLETE"}),
            ):
                core_resolved.record_observation(
                    plan["id"],
                    {
                        "plan_sha256": plan_sha,
                        "target": target,
                        "artifact_id": shot_id,
                        "remote_id": "remote-shot-1",
                        "gate": gate,
                        "source": "asc-cli",
                        "observed_at": now_iso,
                        "evidence_reference": f"asc:{gate}:1",
                        "evidence_sha256": ev_sha,
                        "facts": facts,
                    },
                    raw_ev,
                )
            core_resolved.export_publication(plan["id"], write=True)

            # 2) Cross-gate supersession in portable observations must be rejected (cannot hide media failure)
            cross_dir = res_root / "cross-gate-pub"
            shutil.copytree(core_resolved.paths.publications / plan["id"], cross_dir)
            for obs_file in sorted((cross_dir / "observations").glob("*.json")):
                doc = json.loads(obs_file.read_text())
                if doc.get("gate") == "processing":
                    doc["supersedes"] = [media_fail["id"]]
                    obs_file.write_bytes(lifecycle.canonical(doc))
            cross_inspected = publication_lifecycle.inspect_portable_publication(res_root, cross_dir)
            self.assertNotEqual(cross_inspected["status"], "PASS")
            self.assertFalse(cross_inspected["remote_verified"])
            self.assertTrue(
                any("supersession crosses observation scope" in err for err in cross_inspected["errors"]),
                cross_inspected["errors"],
            )

            # 3) Tampered plan assets with re-hashed plan_sha256 across approvals & observations must fail content check
            asset_dir = res_root / "tampered-assets-pub"
            shutil.copytree(core_resolved.paths.publications / plan["id"], asset_dir)
            tampered_plan = json.loads((asset_dir / "plan.json").read_text())
            bogus_csum = "f" * 32
            tampered_plan["assets"][0]["source_checksum"] = bogus_csum
            (asset_dir / "plan.json").write_bytes(lifecycle.canonical(tampered_plan))
            tampered_plan_sha = hashlib.sha256(lifecycle.canonical(tampered_plan)).hexdigest()
            for app_file in sorted((asset_dir / "approvals").glob("*.json")):
                doc = json.loads(app_file.read_text())
                doc["plan_sha256"] = tampered_plan_sha
                app_file.write_bytes(lifecycle.canonical(doc))
            for obs_file in sorted((asset_dir / "observations").glob("*.json")):
                doc = json.loads(obs_file.read_text())
                doc["plan_sha256"] = tampered_plan_sha
                if doc.get("gate") == "upload":
                    doc["facts"]["source_checksum"] = bogus_csum
                elif doc.get("gate") == "media":
                    doc["facts"] = {"media_verified": True, "image_width": 2880, "image_height": 1800}
                obs_file.write_bytes(lifecycle.canonical(doc))
            tampered_inspected = publication_lifecycle.inspect_portable_publication(res_root, asset_dir)
            self.assertFalse(tampered_inspected["content_verified"])
            self.assertEqual(tampered_inspected["status"], "FAIL")
            self.assertTrue(
                any("Publication assets differ from sealed archive" in err for err in tampered_inspected["errors"]),
                tampered_inspected["errors"],
            )

    def test_portable_observation_fact_validation_archive_symlinks_and_consolidated_cli_consumers(self):
        import argparse
        import shutil
        import app_store_creative as cli
        import apply_critique
        import companion_generator
        import production_lifecycle
        import publication_lifecycle
        import remote_observations

        # Unit guard: integer 1 must never coerce to PASS in gate_result
        dummy_asset = {"artifact_id": "a" * 32, "role": "screenshot", "source_checksum": "b" * 32}
        self.assertEqual(
            remote_observations.gate_result(dummy_asset, "media", {"media_verified": 1}, "human-review"),
            "UNKNOWN",
        )

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            repo = base / "repo"
            repo.mkdir()
            (repo / ".creative").mkdir()
            (repo / "captures").mkdir()
            create_mock_png(repo / "captures/mac.png", 2880, 1800)

            cfg = self._consolidated_config()
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "git"}
            (repo / ".creative/config.json").write_text(json.dumps(cfg, indent=2))
            (repo / ".gitignore").write_text("/.creative/config.local.json\n")

            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.name", "Test")
            self._git(repo, "config", "user.email", "test@example.invalid")
            self._git(repo, "add", ".creative/config.json", "captures/mac.png", ".gitignore")
            self._git(repo, "commit", "-m", "init consolidated repo")

            old_env = os.environ.get("CREATIVE_STATE_DIR")
            os.environ["CREATIVE_STATE_DIR"] = str(base / "state")
            try:
                core = lifecycle.Lifecycle.from_configuration(repo)
                run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
                attempt = core.start_attempt(run["id"], "render", "test")
                work = core.work_path(attempt["id"])
                (work / "inputs/captures").mkdir(parents=True)
                (work / "inputs/captures/mac.png").write_bytes((repo / "captures/mac.png").read_bytes())
                cap_in = core.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
                create_mock_png(work / "out.png", 2880, 1800)
                shot = core.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01-hero.png")
                core.finish_attempt(attempt["id"], "succeeded")
                cand = core.select(run["id"], [shot["id"]])
                val = core.validate_candidate(cand["id"])
                self.assertEqual(val["status"], "PASS", val["errors"])
                d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
                delivery = core.seal(cand["id"], val["id"], d_app["id"])

                # latest() discovers .creative/config.json without --config
                latest_info = production_lifecycle.latest(repo)
                self.assertEqual(latest_info["candidate_id"], cand["id"])

                archive_rel = Path(delivery["local_path"]).relative_to(repo)
                self._git(repo, "add", archive_rel.as_posix())
                self._git(repo, "commit", "-m", "commit sealed archive")
                archive_commit = self._git(repo, "rev-parse", "HEAD")

                target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v-mac", "platform": "MAC_OS"}
                plan = core.plan_publication(
                    delivery["id"],
                    archive_commit=archive_commit,
                    remote_target=target,
                )
                core.approve_upload(plan["id"], "owner", "msg:upload")
                raw_ev = b'{"status":"COMPLETE"}'
                ev_sha = hashlib.sha256(raw_ev).hexdigest()
                plan_sha = hashlib.sha256(lifecycle.canonical(plan)).hexdigest()
                shot_id = plan["assets"][0]["artifact_id"]
                now_iso = datetime.now(timezone.utc).isoformat()
                for gate, facts in (
                    ("upload", {"found": True, "source_checksum": plan["assets"][0]["source_checksum"]}),
                    ("processing", {"processing_state": "COMPLETE"}),
                    ("media", {"media_verified": True, "image_width": 2880, "image_height": 1800}),
                ):
                    core.record_observation(
                        plan["id"],
                        {
                            "plan_sha256": plan_sha,
                            "target": target,
                            "artifact_id": shot_id,
                            "remote_id": "remote-shot-1",
                            "gate": gate,
                            "source": "human-review" if gate == "media" else "asc-cli",
                            "observed_at": now_iso,
                            "evidence_reference": f"asc:{gate}:1",
                            "evidence_sha256": ev_sha,
                            "facts": facts,
                        },
                        raw_ev,
                    )
                core.export_publication(plan["id"], write=True)

                # 1) Malformed portable observation facts (integer 1 instead of bool True) must not verify
                int_fact_dir = base / "int-fact-pub"
                shutil.copytree(core.paths.publications / plan["id"], int_fact_dir)
                for obs_file in sorted((int_fact_dir / "observations").glob("*.json")):
                    doc = json.loads(obs_file.read_text())
                    if doc.get("gate") == "media":
                        doc["facts"] = {"media_verified": 1}
                        obs_file.write_bytes(lifecycle.canonical(doc))
                int_inspected = publication_lifecycle.inspect_portable_publication(repo, int_fact_dir)
                self.assertEqual(int_inspected["status"], "FAIL", int_inspected)
                self.assertFalse(int_inspected["remote_verified"])
                self.assertTrue(
                    any("invalid facts" in err for err in int_inspected["errors"]),
                    int_inspected["errors"],
                )

                # 2) Intra-repo archive symlink (leaf and ancestor) must be rejected before .resolve()
                sym_repo = base / "sym-archive-repo"
                shutil.copytree(repo, sym_repo, symlinks=True)
                moved_pkg = sym_repo / "relocated_pkg"
                (sym_repo / archive_rel).rename(moved_pkg)
                (sym_repo / archive_rel).symlink_to(moved_pkg)
                with self.assertRaisesRegex(ValueError, "symlink"):
                    publication_lifecycle.inspect_portable_publication(sym_repo, sym_repo / ".creative/publications" / plan["id"])

                anc_repo = base / "anc-symlink-repo"
                shutil.copytree(repo, anc_repo, symlinks=True)
                moved_root = anc_repo / "relocated_releases"
                (anc_repo / ".creative/releases").rename(moved_root)
                (anc_repo / ".creative/releases").symlink_to(moved_root)
                with self.assertRaisesRegex(ValueError, "symlink"):
                    publication_lifecycle.inspect_portable_publication(anc_repo, anc_repo / ".creative/publications" / plan["id"])

                # 3) Consolidated .creative/config.json consumers work without --config
                comp_res = cli.run(
                    argparse.Namespace(
                        repo=repo,
                        command="companion",
                        config=None,
                        output=None,
                        target=None,
                        locale=None,
                        platform="MAC_OS",
                    )
                )
                self.assertEqual(comp_res["status"], "ok")
                self.assertTrue(Path(comp_res["path"]).is_file())

                directive_payload = json.dumps({
                    "card_id": "01-hero",
                    "target": "mac_16_10",
                    "locale": "en-US",
                    "patch": {"headline": "Updated via consolidated config"},
                })
                crit_res = cli.run(
                    argparse.Namespace(
                        repo=repo,
                        command="apply-critique",
                        config=None,
                        file=None,
                        json=directive_payload,
                    )
                )
                self.assertEqual(crit_res["status"], "ok")
                self.assertEqual(crit_res["config_path"], str((repo / ".creative/config.json").resolve()))
                self.assertEqual(crit_res["updated_cards"], ["01-hero"])
                updated_cfg = json.loads((repo / ".creative/config.json").read_text())
                self.assertEqual(updated_cfg["cards"][0]["variants"]["mac_16_10"]["headline"], "Updated via consolidated config")

                # Direct helper calls also resolve .creative/config.json and still reject symlinks
                direct_comp = companion_generator.generate_companion(repo, platform="MAC_OS")
                self.assertEqual(direct_comp["status"], "ok")
                self.assertTrue(Path(direct_comp["path"]).is_file())
                direct_crit = apply_critique.apply_critique(
                    repo,
                    directives_json=json.dumps({
                        "card_id": "01-hero",
                        "target": "mac_16_10",
                        "locale": "en-US",
                        "patch": {"headline": "Direct helper update"},
                    }),
                )
                self.assertEqual(direct_crit["config_path"], str((repo / ".creative/config.json").resolve()))

                # Symlinked .creative/config.json still rejected in both helpers
                sym_con_repo = base / "sym-con-helpers"
                (sym_con_repo / ".creative").mkdir(parents=True)
                (sym_con_repo / ".creative/config.json").symlink_to(repo / ".creative/config.json")
                with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                    companion_generator.generate_companion(sym_con_repo, platform="MAC_OS")
                with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                    apply_critique.apply_critique(
                        sym_con_repo,
                        directives_json=json.dumps({"card_id": "01-hero", "patch": {"headline": "x"}}),
                    )
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env

    def test_supersession_dag_cycles_self_supersession_and_fail_closed_portable_integrity(self):
        import shutil
        from datetime import timedelta
        import publication_lifecycle

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            repo = base / "repo"
            repo.mkdir()
            (repo / ".creative").mkdir()
            (repo / "captures").mkdir()
            create_mock_png(repo / "captures/mac.png", 2880, 1800)

            cfg = self._consolidated_config()
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "local"}
            (repo / ".creative/config.json").write_text(json.dumps(cfg, indent=2))

            old_env = os.environ.get("CREATIVE_STATE_DIR")
            os.environ["CREATIVE_STATE_DIR"] = str(base / "state")
            try:
                core = lifecycle.Lifecycle.from_configuration(repo)
                run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
                attempt = core.start_attempt(run["id"], "render", "test")
                work = core.work_path(attempt["id"])
                (work / "inputs/captures").mkdir(parents=True)
                (work / "inputs/captures/mac.png").write_bytes((repo / "captures/mac.png").read_bytes())
                cap_in = core.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
                create_mock_png(work / "out.png", 2880, 1800)
                shot = core.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01-hero.png")
                core.finish_attempt(attempt["id"], "succeeded")
                cand = core.select(run["id"], [shot["id"]])
                val = core.validate_candidate(cand["id"])
                self.assertEqual(val["status"], "PASS", val["errors"])
                d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
                delivery = core.seal(cand["id"], val["id"], d_app["id"])

                target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v-mac", "platform": "MAC_OS"}
                plan = core.plan_publication(delivery["id"], remote_target=target, local_delivery=True)
                core.approve_upload(plan["id"], "owner", "msg:upload")
                raw_ev = b'{"status":"COMPLETE"}'
                ev_sha = hashlib.sha256(raw_ev).hexdigest()
                plan_sha = hashlib.sha256(lifecycle.canonical(plan)).hexdigest()
                shot_id = plan["assets"][0]["artifact_id"]
                t1 = datetime.now(timezone.utc) - timedelta(seconds=30)
                t2 = datetime.now(timezone.utc)
                t1_iso = t1.isoformat()
                t2_iso = t2.isoformat()

                # Record passing baseline upload + media, plus failing processing superseded by passing processing
                core.record_observation(
                    plan["id"],
                    {
                        "plan_sha256": plan_sha,
                        "target": target,
                        "artifact_id": shot_id,
                        "remote_id": "remote-shot-1",
                        "gate": "upload",
                        "source": "asc-cli",
                        "observed_at": t1_iso,
                        "evidence_reference": "asc:upload:1",
                        "evidence_sha256": ev_sha,
                        "facts": {"found": True, "source_checksum": plan["assets"][0]["source_checksum"]},
                    },
                    raw_ev,
                )
                core.record_observation(
                    plan["id"],
                    {
                        "plan_sha256": plan_sha,
                        "target": target,
                        "artifact_id": shot_id,
                        "remote_id": "remote-shot-1",
                        "gate": "media",
                        "source": "human-review",
                        "observed_at": t1_iso,
                        "evidence_reference": "asc:media:1",
                        "evidence_sha256": ev_sha,
                        "facts": {"media_verified": True, "image_width": 2880, "image_height": 1800},
                    },
                    raw_ev,
                )
                proc_fail_1 = core.record_observation(
                    plan["id"],
                    {
                        "plan_sha256": plan_sha,
                        "target": target,
                        "artifact_id": shot_id,
                        "remote_id": "remote-shot-1",
                        "gate": "processing",
                        "source": "asc-cli",
                        "observed_at": t1_iso,
                        "evidence_reference": "asc:proc:fail1",
                        "evidence_sha256": ev_sha,
                        "facts": {"processing_state": "FAILED"},
                    },
                    raw_ev,
                )
                proc_fail_2 = core.record_observation(
                    plan["id"],
                    {
                        "plan_sha256": plan_sha,
                        "target": target,
                        "artifact_id": shot_id,
                        "remote_id": "remote-shot-1",
                        "gate": "processing",
                        "source": "asc-cli",
                        "observed_at": t1_iso,
                        "evidence_reference": "asc:proc:fail2",
                        "evidence_sha256": ev_sha,
                        "facts": {"processing_state": "FAILED"},
                    },
                    raw_ev,
                )
                core.record_observation(
                    plan["id"],
                    {
                        "plan_sha256": plan_sha,
                        "target": target,
                        "artifact_id": shot_id,
                        "remote_id": "remote-shot-1",
                        "gate": "processing",
                        "source": "asc-cli",
                        "observed_at": t2_iso,
                        "evidence_reference": "asc:proc:pass",
                        "evidence_sha256": ev_sha,
                        "facts": {"processing_state": "COMPLETE"},
                        "supersedes": [proc_fail_1["id"], proc_fail_2["id"]],
                    },
                    raw_ev,
                )
                core.export_publication(plan["id"], write=True)

                # 1) Valid acyclic supersession passes with zero errors
                ok_pub = base / "ok-acyclic-pub"
                shutil.copytree(core.paths.publications / plan["id"], ok_pub)
                ok_res = publication_lifecycle.inspect_portable_publication(repo, ok_pub)
                self.assertEqual(ok_res["status"], "PASS", ok_res)
                self.assertTrue(ok_res["remote_verified"])
                self.assertEqual(ok_res["errors"], [])

                # 2) Self-superseding failing observation alongside passing observation -> CONFLICT + error
                self_pub = base / "self-supersede-pub"
                shutil.copytree(core.paths.publications / plan["id"], self_pub)
                for obs_file in sorted((self_pub / "observations").glob("*.json")):
                    doc = json.loads(obs_file.read_text())
                    if doc["gate"] == "processing" and doc["facts"] == {"processing_state": "COMPLETE"}:
                        doc["supersedes"] = [proc_fail_2["id"]]
                        obs_file.write_bytes(lifecycle.canonical(doc))
                    elif doc["id"] == proc_fail_1["id"]:
                        doc["supersedes"] = [proc_fail_1["id"]]
                        obs_file.write_bytes(lifecycle.canonical(doc))
                self_res = publication_lifecycle.inspect_portable_publication(repo, self_pub)
                self.assertEqual(self_res["status"], "CONFLICT", self_res)
                self.assertFalse(self_res["remote_verified"])
                self.assertTrue(any("cannot reference itself" in err for err in self_res["errors"]), self_res["errors"])

                # 3) Mutual 2-cycle at identical timestamps -> CONFLICT + cycle error
                cycle_pub = base / "cycle-supersede-pub"
                shutil.copytree(core.paths.publications / plan["id"], cycle_pub)
                for obs_file in sorted((cycle_pub / "observations").glob("*.json")):
                    doc = json.loads(obs_file.read_text())
                    if doc["gate"] == "processing" and doc["facts"] == {"processing_state": "COMPLETE"}:
                        doc["supersedes"] = []
                        obs_file.write_bytes(lifecycle.canonical(doc))
                    elif doc["id"] == proc_fail_1["id"]:
                        doc["supersedes"] = [proc_fail_2["id"]]
                        obs_file.write_bytes(lifecycle.canonical(doc))
                    elif doc["id"] == proc_fail_2["id"]:
                        doc["supersedes"] = [proc_fail_1["id"]]
                        obs_file.write_bytes(lifecycle.canonical(doc))
                cycle_res = publication_lifecycle.inspect_portable_publication(repo, cycle_pub)
                self.assertEqual(cycle_res["status"], "CONFLICT", cycle_res)
                self.assertFalse(cycle_res["remote_verified"])
                self.assertTrue(any("cycle" in err for err in cycle_res["errors"]), cycle_res["errors"])

                # 4) Tampered observation (verdict mismatch) fails closed even when valid passing observations exist
                tamper_obs_pub = base / "tamper-obs-pub"
                shutil.copytree(core.paths.publications / plan["id"], tamper_obs_pub)
                proc_fail_1_path = tamper_obs_pub / "observations" / f"{proc_fail_1['id']}.json"
                tampered_obs = json.loads(proc_fail_1_path.read_text())
                tampered_obs["verdict"] = "PASS"
                proc_fail_1_path.write_bytes(lifecycle.canonical(tampered_obs))
                tamper_obs_res = publication_lifecycle.inspect_portable_publication(repo, tamper_obs_pub)
                self.assertEqual(tamper_obs_res["status"], "CONFLICT", tamper_obs_res)
                self.assertFalse(tamper_obs_res["remote_verified"])
                self.assertTrue(
                    any("verdict differs" in err for err in tamper_obs_res["errors"]),
                    tamper_obs_res["errors"],
                )

                # Extra corrupted observation file alongside an otherwise all-PASS gate set still fails closed
                extra_bad_pub = base / "extra-bad-obs-pub"
                shutil.copytree(core.paths.publications / plan["id"], extra_bad_pub)
                (extra_bad_pub / "observations" / f"{'a' * 32}.json").write_text('{"id": "tampered"}')
                extra_bad_res = publication_lifecycle.inspect_portable_publication(repo, extra_bad_pub)
                self.assertEqual(extra_bad_res["status"], "FAIL", extra_bad_res)
                self.assertFalse(extra_bad_res["remote_verified"])
                self.assertTrue(
                    any("Invalid exported observation schema" in err for err in extra_bad_res["errors"]),
                    extra_bad_res["errors"],
                )

                # 5) Tampered exported approval (leaked raw authorization_reference) fails closed
                tamper_app_pub = base / "tamper-app-pub"
                shutil.copytree(core.paths.publications / plan["id"], tamper_app_pub)
                app_file = next((tamper_app_pub / "approvals").glob("*.json"))
                tampered_app = json.loads(app_file.read_text())
                tampered_app["authorization_reference"] = "raw-secret-ref"
                app_file.write_bytes(lifecycle.canonical(tampered_app))
                tamper_app_res = publication_lifecycle.inspect_portable_publication(repo, tamper_app_pub)
                self.assertEqual(tamper_app_res["status"], "FAIL", tamper_app_res)
                self.assertFalse(tamper_app_res["remote_verified"])
                self.assertTrue(
                    any("Invalid exported upload approval" in err for err in tamper_app_res["errors"]),
                    tamper_app_res["errors"],
                )
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env

    def test_tarjan_scc_target_binding_state_dir_and_ppo_consolidated_boundaries(self):
        import shutil
        from datetime import timedelta
        import ppo_experiment
        import publication_lifecycle
        import remote_observations
        import studio_server

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            repo = base / "repo"
            repo.mkdir()
            (repo / ".creative").mkdir()
            (repo / "captures").mkdir()
            create_mock_png(repo / "captures/mac.png", 2880, 1800)

            cfg = self._consolidated_config()
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "git"}
            cfg["experiments"] = {
                "exp_one": {
                    "name": "Exp One",
                    "trafficProportion": 50,
                    "platform": "MAC_OS",
                    "treatments": {
                        "treat_a": {"name": "Treatment A", "cardOverrides": {"01-hero": {"headline": "Alt"}}}
                    },
                }
            }
            (repo / ".creative/config.json").write_text(json.dumps(cfg, indent=2))
            (repo / ".gitignore").write_text("/.creative/config.local.json\n")

            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.name", "Test")
            self._git(repo, "config", "user.email", "test@example.invalid")
            self._git(repo, "add", ".creative/config.json", "captures/mac.png", ".gitignore")
            self._git(repo, "commit", "-m", "init repo")

            old_env = os.environ.get("CREATIVE_STATE_DIR")
            try:
                # 8) CREATIVE_STATE_DIR must be absolute and outside repository checkout
                os.environ["CREATIVE_STATE_DIR"] = "relative-state"
                with self.assertRaisesRegex(ValueError, "explicit absolute path"):
                    storage_paths.external_state_root(repo)
                os.environ["CREATIVE_STATE_DIR"] = str(repo / ".creative/state")
                with self.assertRaisesRegex(ValueError, "outside the repository"):
                    storage_paths.external_state_root(repo)

                state_root = base / "state"
                os.environ["CREATIVE_STATE_DIR"] = str(state_root)

                # 11) derive_treatment_config with consolidated_layout keeps state outside repo
                derived = ppo_experiment.derive_treatment_config(
                    cfg, "exp_one", "treat_a", repo_root=repo, consolidated_layout=True
                )
                self.assertTrue(Path(derived["storage"]["workspaceRoot"]).is_relative_to(state_root))
                self.assertEqual(derived["storage"]["releaseRoot"], ".creative/releases")
                self.assertEqual(derived["storage"]["publicationRoot"], ".creative/publications")

                # 9) is_consolidated_config_path rejects legacy alias when .creative/config.json symlinks to legacy
                alias_repo = base / "alias-repo"
                (alias_repo / ".creative").mkdir(parents=True)
                legacy_cfg = alias_repo / "creative.config.json"
                legacy_cfg.write_text(json.dumps(cfg))
                (alias_repo / ".creative/config.json").symlink_to(legacy_cfg)
                self.assertFalse(configuration_layers.is_consolidated_config_path(alias_repo, "creative.config.json"))

                # 10) studio_server rejects symlinked config directly in make_handler & run_studio_server
                with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                    studio_server.make_handler(alias_repo, alias_repo / ".creative/config.json")
                with self.assertRaisesRegex(ValueError, "regular file without symlinks"):
                    studio_server.run_studio_server(port=0, repo_root=alias_repo, config_path=Path(".creative/config.json"))

                core = lifecycle.Lifecycle.from_configuration(repo)
                run = core.start_run({"platform": "MAC_OS", "version": "1.0.0"})
                attempt = core.start_attempt(run["id"], "render", "test")
                work = core.work_path(attempt["id"])
                (work / "inputs/captures").mkdir(parents=True)
                (work / "inputs/captures/mac.png").write_bytes((repo / "captures/mac.png").read_bytes())
                cap_in = core.register(attempt["id"], work / "inputs/captures/mac.png", "capture", logical_path="captures/mac.png")
                create_mock_png(work / "out.png", 2880, 1800)
                shot = core.register(attempt["id"], work / "out.png", "screenshot", inputs=[cap_in["id"]], logical_path="en-US/mac_16_10/01-hero.png")
                core.finish_attempt(attempt["id"], "succeeded")
                cand = core.select(run["id"], [shot["id"]])
                val = core.validate_candidate(cand["id"])
                d_app = core.approve_design(cand["id"], val["id"], "owner", "msg:design")
                delivery = core.seal(cand["id"], val["id"], d_app["id"])

                archive_rel = Path(delivery["local_path"]).relative_to(repo)
                self._git(repo, "add", archive_rel.as_posix())
                self._git(repo, "commit", "-m", "commit sealed archive")
                archive_commit = self._git(repo, "rev-parse", "HEAD")

                target = {"app_id": "111", "bundle_id": cfg["project"]["bundleId"], "version_id": "v-mac", "platform": "MAC_OS"}
                plan = core.plan_publication(delivery["id"], archive_commit=archive_commit, remote_target=target)
                core.approve_upload(plan["id"], "owner", "msg:upload")
                raw_ev = b'{"status":"COMPLETE"}'
                ev_sha = hashlib.sha256(raw_ev).hexdigest()
                plan_sha = hashlib.sha256(lifecycle.canonical(plan)).hexdigest()
                shot_id = plan["assets"][0]["artifact_id"]
                t1 = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
                for gate, facts in (
                    ("upload", {"found": True, "source_checksum": plan["assets"][0]["source_checksum"]}),
                    ("processing", {"processing_state": "COMPLETE"}),
                    ("media", {"media_verified": True, "image_width": 2880, "image_height": 1800}),
                ):
                    core.record_observation(
                        plan["id"],
                        {
                            "plan_sha256": plan_sha,
                            "target": target,
                            "artifact_id": shot_id,
                            "remote_id": "remote-shot-1",
                            "gate": gate,
                            "source": "human-review" if gate == "media" else "asc-cli",
                            "observed_at": t1,
                            "evidence_reference": f"asc:{gate}:1",
                            "evidence_sha256": ev_sha,
                            "facts": facts,
                        },
                        raw_ev,
                    )
                core.export_publication(plan["id"], write=True)

                # 3) Non-local (git) portable checkout reports content_verified=True but retrieval_verified=False
                git_res = publication_lifecycle.inspect_portable_publication(repo, core.paths.publications / plan["id"])
                self.assertEqual(git_res["status"], "PASS", git_res)
                self.assertTrue(git_res["content_verified"])
                self.assertFalse(git_res["retrieval_verified"])

                # 1) Missing manifest_sha256 in portable plan.json fails content check
                no_sha_dir = base / "no-sha-pub"
                shutil.copytree(core.paths.publications / plan["id"], no_sha_dir)
                no_sha_plan = json.loads((no_sha_dir / "plan.json").read_text())
                no_sha_plan.pop("manifest_sha256", None)
                (no_sha_dir / "plan.json").write_bytes(lifecycle.canonical(no_sha_plan))
                no_sha_res = publication_lifecycle.inspect_portable_publication(repo, no_sha_dir)
                self.assertFalse(no_sha_res["content_verified"])
                self.assertEqual(no_sha_res["status"], "FAIL")

                # 2) Tampered portable target (wrong bundle_id / platform) rejected by check_remote_target
                bad_tgt_dir = base / "bad-target-pub"
                shutil.copytree(core.paths.publications / plan["id"], bad_tgt_dir)
                bad_tgt_plan = json.loads((bad_tgt_dir / "plan.json").read_text())
                bad_tgt_plan["target"]["bundle_id"] = "com.example.wrong"
                (bad_tgt_dir / "plan.json").write_bytes(lifecycle.canonical(bad_tgt_plan))
                bad_tgt_res = publication_lifecycle.inspect_portable_publication(repo, bad_tgt_dir)
                self.assertFalse(bad_tgt_res["content_verified"])
                self.assertEqual(bad_tgt_res["status"], "FAIL")

                # 5) Symlinked observation file inside portable dir is reported in errors -> FAIL (not unhandled raise)
                sym_obs_dir = base / "sym-obs-pub"
                shutil.copytree(core.paths.publications / plan["id"], sym_obs_dir)
                first_obs = next((sym_obs_dir / "observations").glob("*.json"))
                moved_obs = sym_obs_dir / "moved.json"
                first_obs.rename(moved_obs)
                first_obs.symlink_to(moved_obs)
                sym_obs_res = publication_lifecycle.inspect_portable_publication(repo, sym_obs_dir)
                self.assertEqual(sym_obs_res["status"], "FAIL")
                self.assertTrue(any("Exported observation" in err for err in sym_obs_res["errors"]), sym_obs_res["errors"])

                # 4) Tarjan SCC catches overlapping cycle C -> [B, D] alongside A <-> B regardless of visit order
                base_obs = [
                    {
                        "id": "b_node",
                        "artifact_id": shot_id,
                        "gate": "processing",
                        "plan_sha256": plan_sha,
                        "publication_id": plan["id"],
                        "observed_at": t1,
                        "facts": {"processing_state": "COMPLETE"},
                        "supersedes": ["a_node"],
                    },
                    {
                        "id": "a_node",
                        "artifact_id": shot_id,
                        "gate": "processing",
                        "plan_sha256": plan_sha,
                        "publication_id": plan["id"],
                        "observed_at": t1,
                        "facts": {"processing_state": "COMPLETE"},
                        "supersedes": ["b_node", "c_node"],
                    },
                    {
                        "id": "c_node",
                        "artifact_id": shot_id,
                        "gate": "processing",
                        "plan_sha256": plan_sha,
                        "publication_id": plan["id"],
                        "observed_at": t1,
                        "facts": {"processing_state": "COMPLETE"},
                        "supersedes": ["b_node", "d_fail"],
                    },
                    {
                        "id": "d_fail",
                        "artifact_id": shot_id,
                        "gate": "processing",
                        "plan_sha256": plan_sha,
                        "publication_id": plan["id"],
                        "observed_at": t1,
                        "facts": {"processing_state": "FAILED"},
                        "supersedes": [],
                    },
                ]
                active_nodes, scc_errors = remote_observations.reduce_observation_supersession(base_obs)
                self.assertIn("d_fail", [item["id"] for item in active_nodes])
                for cyclic_id in ("a_node", "b_node", "c_node"):
                    self.assertTrue(any(cyclic_id in err and "cycle" in err for err in scc_errors), scc_errors)

                # 10b) CLI publication inspect --path <symlink> rejects symlink instead of resolving it away
                sym_pub_link = repo / ".creative/publications/symlink_pub"
                sym_pub_link.symlink_to(core.paths.publications / plan["id"])
                cli_sym = subprocess.run(
                    [sys.executable, str(CLI), "publication", "inspect", "--repo", str(repo), "--path", ".creative/publications/symlink_pub"],
                    capture_output=True, text=True, env={**os.environ, "CREATIVE_STATE_DIR": str(state_root)},
                )
                self.assertNotEqual(cli_sym.returncode, 0)
                self.assertIn("symlink", cli_sym.stderr.lower())
                sym_pub_link.unlink()

                # 6) & 7) Portable fallback checks plan id == dir name & truncated JSON gracefully; list_publications skips bad rows
                clean_state = base / "clean-fallback-state"
                os.environ["CREATIVE_STATE_DIR"] = str(clean_state)
                clean_core = lifecycle.Lifecycle.from_configuration(repo)
                bad_id = "f" * 32
                bad_dir = repo / ".creative/publications" / bad_id
                shutil.copytree(core.paths.publications / plan["id"], bad_dir)
                # Keep original plan["id"] inside bad_dir/plan.json -> id mismatch
                mismatch_status = clean_core.publication_status(bad_id)
                self.assertEqual(mismatch_status["status"], "FAIL")

                # Truncated plan.json in portable fallback returns structured FAIL
                (bad_dir / "plan.json").write_text("{truncated")
                trunc_status = clean_core.publication_status(bad_id)
                self.assertEqual(trunc_status["status"], "FAIL")

                # Mismatched id or invalid created_at rows skipped cleanly by list_publications()
                bad_ts_dir = repo / ".creative/publications" / ("e" * 32)
                shutil.copytree(core.paths.publications / plan["id"], bad_ts_dir)
                bad_ts_plan = json.loads((bad_ts_dir / "plan.json").read_text())
                bad_ts_plan["id"] = "e" * 32
                bad_ts_plan["created_at"] = 12345
                (bad_ts_dir / "plan.json").write_bytes(lifecycle.canonical(bad_ts_plan))
                listed = clean_core.list_publications()
                self.assertEqual([row["id"] for row in listed["publications"]], [plan["id"]])
            finally:
                if old_env is None:
                    os.environ.pop("CREATIVE_STATE_DIR", None)
                else:
                    os.environ["CREATIVE_STATE_DIR"] = old_env
