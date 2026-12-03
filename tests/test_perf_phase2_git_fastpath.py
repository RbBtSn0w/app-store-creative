"""Regression tests for Phase 2 Git fast-path lookup and layered verification."""
from __future__ import annotations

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

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import configuration_layers
import storage_git_policy


class Phase2GitFastPathTests(unittest.TestCase):
    def test_repository_for_skips_git_subprocess_outside_git_repos(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp).resolve() / "project" / "sub" / "file.json"
            outside.parent.mkdir(parents=True)
            with mock.patch.object(storage_git_policy.subprocess, "run", side_effect=AssertionError("git must not run")):
                self.assertIsNone(storage_git_policy.repository_for(outside))

    def test_repository_for_detects_git_repo_and_worktree_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            main_repo = base / "repo"
            main_repo.mkdir()
            subprocess.run(["git", "-C", str(main_repo), "init", "-q"], check=True)
            subprocess.run(["git", "-C", str(main_repo), "config", "user.name", "Test"], check=True)
            subprocess.run(["git", "-C", str(main_repo), "config", "user.email", "t@example.invalid"], check=True)
            (main_repo / "README.md").write_text("hi\n")
            subprocess.run(["git", "-C", str(main_repo), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(main_repo), "commit", "-qm", "init"], check=True)

            wt = base / "worktree"
            subprocess.run(["git", "-C", str(main_repo), "worktree", "add", "-q", str(wt)], check=True)

            self.assertEqual(storage_git_policy.repository_for(main_repo / "sub/file.json"), main_repo)
            self.assertEqual(storage_git_policy.repository_for(wt / "nested/file.json"), wt)

    def test_verify_local_git_protection_still_enforces_rules_with_cached_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
            (repo / ".gitignore").write_text("/creative.config.local.json\n")
            (repo / "creative.config.json").write_text(json.dumps({"project": {"id": "demo"}, "cards": []}))
            local_cfg = repo / "creative.config.local.json"
            local_cfg.write_text(json.dumps({"schema_version": 1, "project_id": "demo", "storage": {"workspaceRoot": "w"}}))
            layers = configuration_layers.load(repo, repo / "creative.config.json")
            self.assertEqual(layers.sources["workspaceRoot"], "local")

    def test_load_rediscovers_nested_git_repo_initialized_during_compose(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent_repo = Path(tmp).resolve()
            sub = parent_repo / "subproject"
            sub.mkdir()
            subprocess.run(["git", "-C", str(parent_repo), "init", "-q"], check=True)
            (parent_repo / ".gitignore").write_text("/subproject/creative.config.local.json\n")
            cfg_path = sub / "creative.config.json"
            local_path = sub / "creative.config.local.json"
            cfg_path.write_text(json.dumps({"project": {"id": "demo"}, "cards": []}))
            local_path.write_text(json.dumps({"schema_version": 1, "project_id": "demo", "storage": {"workspaceRoot": "w"}}))

            original_compose = configuration_layers.compose
            def compose_and_init_nested(*args, **kwargs):
                subprocess.run(["git", "-C", str(sub), "init", "-q"], check=True)
                subprocess.run(["git", "-C", str(sub), "add", "-f", "creative.config.local.json"], check=True)
                return original_compose(*args, **kwargs)

            with mock.patch.object(configuration_layers, "compose", side_effect=compose_and_init_nested):
                with self.assertRaisesRegex(ValueError, "Host-local configuration is tracked by Git"):
                    configuration_layers.load(sub, cfg_path)

    def test_load_reuses_repository_once_when_git_marker_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
            (repo / ".gitignore").write_text("/creative.config.local.json\n")
            cfg_path = repo / "creative.config.json"
            local_path = repo / "creative.config.local.json"
            cfg_path.write_text(json.dumps({"project": {"id": "demo"}, "cards": []}))
            local_path.write_text(json.dumps({"schema_version": 1, "project_id": "demo", "storage": {"workspaceRoot": "w"}}))

            rev_parse_calls = 0
            original_run = storage_git_policy.subprocess.run
            def counting_run(cmd, *args, **kwargs):
                nonlocal rev_parse_calls
                if "rev-parse" in cmd:
                    rev_parse_calls += 1
                return original_run(cmd, *args, **kwargs)

            with mock.patch.object(storage_git_policy.subprocess, "run", side_effect=counting_run):
                configuration_layers.load(repo, cfg_path)
            self.assertEqual(rev_parse_calls, 1)
