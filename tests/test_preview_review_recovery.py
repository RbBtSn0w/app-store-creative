"""Exercise review configuration recovery against real local lifecycle records."""
from copy import deepcopy
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_preview_story import ENTRY, example_story

from artifact_lifecycle import Lifecycle
import preview_review
import preview_review_apply
from record_primitives import digest, identifier


class PreviewReviewRecoveryTests(unittest.TestCase):
    def test_reopen_finishes_legacy_restore_after_the_config_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "take.mp4"
            source.write_bytes(b"verified source bytes for a configuration-only test")
            story = example_story()
            story["takes"]["original"].update(source="take.mp4", sha256=digest(source))
            key = ENTRY["key"]
            before = deepcopy(story["variants"][key])
            story["variants"][key]["poster"]["sourceMs"] = 30500
            config = {"project": {"id": "restore-interrupted-review", "locales": ["zh-Hans"]},
                      "targets": ["mac_16_10"], "previewVideo": {"enabled": True, "duration": 24,
                                                                 "targets": {"mac_16_10": {}}},
                      "previewStory": story}
            config_file = root / "creative.config.json"
            config_file.write_text(json.dumps(config))
            core = Lifecycle.from_configuration(root)
            revision = core._configuration_layers.revision
            proposal = identifier()
            with core.transaction():
                core._record(preview_review.REVISIONS, {"id": proposal, "story": story["id"], "key": key,
                                                        "before": before, "after": story["variants"][key],
                                                        "baseRevision": revision})
                core._record(preview_review.DECISIONS, {"id": identifier(), "proposal": proposal, "decision": "accepted"})
            record = core._record

            def interrupted(category, data, *args, **kwargs):
                if category == preview_review.DECISIONS and data.get("decision") == "restored":
                    raise KeyboardInterrupt
                return record(category, data, *args, **kwargs)

            with patch.object(core, "_record", side_effect=interrupted), self.assertRaises(KeyboardInterrupt):
                preview_review.decide(core, proposal, revision, "restored")
            self.assertEqual(json.loads(config_file.read_text())["previewStory"]["variants"][key], before)
            config_file.with_name("creative.config.local.json").write_text(json.dumps({
                "schema_version": 1, "project_id": config["project"]["id"], "storage": {},
            }))
            reopened = preview_review.status(Lifecycle.from_configuration(root))
            self.assertEqual(reopened["proposals"][0]["decision"], "restored")
            self.assertEqual(preview_review.status(Lifecycle.from_configuration(root))["proposals"], reopened["proposals"])


    def test_pending_application_rejects_changed_reviewed_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, audio = root / "take.mp4", root / "audio.m4a"
            source.write_bytes(b"take bytes")
            audio.write_bytes(b"original narration")
            story = example_story()
            story["takes"]["original"].update(source=source.name, sha256=digest(source))
            config = {"project": {"id": "audio-recovery", "locales": ["zh-Hans"]},
                      "targets": ["mac_16_10"], "previewVideo": {"enabled": True, "duration": 24,
                          "audioSource": audio.name, "targets": {"mac_16_10": {}}}, "previewStory": story}
            config_file = root / "creative.config.json"
            before = json.dumps(config)
            config_file.write_text(before)
            core = Lifecycle.from_configuration(root)
            variant = deepcopy(story["variants"][ENTRY["key"]])
            variant["poster"]["sourceMs"] = 30500
            change = {"id": identifier(), "proposal": identifier(), "story": story["id"], "variant": ENTRY["key"],
                      "beforeVariant": story["variants"][ENTRY["key"]], "afterVariant": variant,
                      "reviewedAudio": {"path": audio.name, "sha256": digest(audio)}}
            with patch.object(preview_review_apply, "_resume", side_effect=KeyboardInterrupt), core.transaction():
                with self.assertRaises(KeyboardInterrupt):
                    preview_review_apply.commit_locked(core, change)
            audio.write_bytes(b"unreviewed replacement")
            reopened = preview_review_apply.recover(Lifecycle.from_configuration(root))
            self.assertEqual(config_file.read_text(), before)
            outcome, = preview_review_apply.outcomes(reopened)
            self.assertEqual(outcome["status"], "conflict")
            self.assertIn("Reviewed audio bytes changed", outcome["reason"])

    def test_cli_reports_recovery_conflict_as_a_failure(self):
        import app_store_creative

        result = {"status": "conflict", "reason": "Reviewed source changed"}
        arguments = ["preview", "apply", "--proposal", "proposal", "--reviewed-revision", "revision",
                     "--operation-id", "operation", "--preview-digest", "digest"]
        with patch.object(app_store_creative, "run", return_value=result), redirect_stdout(io.StringIO()) as out:
            self.assertNotEqual(app_store_creative.main(arguments), 0)
        self.assertEqual(json.loads(out.getvalue()), result)

    def test_replacement_uses_compact_json_or_rejects_oversize(self):
        project = {"value": "x" * 128}
        compact = json.dumps(project, separators=(",", ":")).encode()
        with patch("configuration_layers.MAX_CONFIG_BYTES", len(compact)):
            self.assertEqual(preview_review_apply._config_bytes(project), compact)
        with patch("configuration_layers.MAX_CONFIG_BYTES", len(compact) - 1):
            with self.assertRaisesRegex(ValueError, "configuration limit"):
                preview_review_apply._config_bytes(project)
