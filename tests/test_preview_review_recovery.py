"""Exercise review configuration recovery against real local lifecycle records."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_preview_story import ENTRY, example_story

from artifact_lifecycle import Lifecycle
import preview_review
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
            reopened = preview_review.status(Lifecycle.from_configuration(root))
            self.assertEqual(reopened["proposals"][0]["decision"], "restored")
            self.assertEqual(preview_review.status(Lifecycle.from_configuration(root))["proposals"], reopened["proposals"])
