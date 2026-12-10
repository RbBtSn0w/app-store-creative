"""Capture orchestration uses visible task outcomes and scoped source identity."""
import base64
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from test_preview_story import ENTRY, example_story
from record_primitives import digest
import preview_capture


def brief():
    return {
        "schemaVersion": 1,
        "variant": ENTRY["key"],
        "sourceRevision": "build-1",
        "application": {"bundleId": "example.preview", "width": 2560, "height": 1600, "fps": 24},
        "tasks": [{"shot": "prepare", "fixture": "saved-range", "ready": "open",
                   "outcome": "copied", "actionTimeoutMs": 5000}],
    }


class PreviewCapturePlanTests(unittest.TestCase):
    def test_one_recording_can_cover_shared_story_beats_with_the_final_hold(self):
        with tempfile.TemporaryDirectory() as directory:
            story = example_story()
            base = story['shots'][0]
            story['shots'] = [{**base, 'id': name, 'holdMs': hold}
                              for name, hold in [('prepare', 650), ('review', 1500), ('copy', 1700)]]
            spec = brief()
            spec['tasks'][0].update(covers=['prepare', 'review', 'copy'], steps=[
                {'id': name, 'action': name, 'checkpoint': checkpoint, 'visibleResult': checkpoint, 'holdMs': hold}
                for name, checkpoint, hold in [('prepare', 'prepared', 650), ('review', 'shown', 1500),
                                               ('copy', spec['tasks'][0]['outcome'], 0)]])
            captured = preview_capture.plan(Path(directory).resolve(), story, ENTRY, spec)['tasks'][0]
            story['shots'][1]['result'] = 'A revised visible result'
            changed = preview_capture.plan(Path(directory).resolve(), story, ENTRY, spec)['tasks'][0]
            self.assertNotEqual(changed['fingerprint'], captured['fingerprint'])
            story['shots'][1]['purpose'] = 'An editorial-only change'
            edited = preview_capture.plan(Path(directory).resolve(), story, ENTRY, spec)['tasks'][0]
            self.assertEqual(edited['fingerprint'], changed['fingerprint'])
            self.assertEqual(captured['covers'], ['prepare', 'review', 'copy'])
            self.assertEqual([preview_capture.result_hold_ms(captured, i) for i in range(3)], [650, 1500, 1700])
            spec['tasks'][0]['covers'] = ['prepare', 'copy', 'review']
            with self.assertRaisesRegex(ValueError, 'story order'):
                preview_capture.plan(Path(directory).resolve(), story, ENTRY, spec)

    def test_capture_publishes_the_assembly_minimum_intermediate_hold(self):
        story, spec = example_story(), brief()
        spec["tasks"][0]["steps"] = [
            {"id": name, "action": name, "checkpoint": checkpoint, "visibleResult": checkpoint, "holdMs": 0}
            for name, checkpoint in [("open", "shown"), ("copy", "copied")]
        ]
        with tempfile.TemporaryDirectory() as directory:
            task = preview_capture.plan(Path(directory).resolve(), story, ENTRY, spec)["tasks"][0]
        self.assertEqual([step["holdMs"] for step in task["steps"]], [500, 0])

    def test_reuses_only_verified_compatible_footage(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve()
            story = example_story()
            take = story["takes"]["original"]
            source = project / take["source"]
            source.parent.mkdir()
            source.write_bytes(b"synthetic capture bytes")
            take.update(sha256=digest(source), revision="build-1")
            specification = brief()
            task = preview_capture.plan(project, story, ENTRY, specification)["tasks"][0]
            self.assertEqual(task["status"], "review-existing")
            take["captureFingerprint"] = task["fingerprint"]
            task = preview_capture.plan(project, story, ENTRY, specification)["tasks"][0]
            self.assertEqual(task["status"], "reuse")
            story["variants"][ENTRY["key"]]["shots"][0]["captions"] = [
                {"id": "copy", "position": "top", "text": "Copy the question", "startMs": 0, "endMs": 2000}
            ]
            self.assertEqual(preview_capture.plan(project, story, ENTRY, specification)["tasks"][0]["status"], "reuse")
            source.write_bytes(b"changed capture bytes")
            self.assertEqual(preview_capture.plan(project, story, ENTRY, specification)["tasks"][0]["status"], "capture")

    def test_dependency_changes_are_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve()
            story = example_story()
            dep = project / "interaction.swift"
            dep.write_text("// fixed journey")
            specification = brief()
            specification["tasks"][0]["sourceInputs"] = ["interaction.swift"]
            story["shots"].append({**story["shots"][0], "id": "copy"})
            specification["tasks"].append({**specification["tasks"][0], "shot": "copy", "outcome": "done",
                                           "after": ["prepare"]})
            first = preview_capture.plan(project, story, ENTRY, specification)
            specification["sourceRevision"] = "build-2"
            second = preview_capture.plan(project, story, ENTRY, specification)
            self.assertEqual([item["fingerprint"] for item in first["tasks"]],
                             [item["fingerprint"] for item in second["tasks"]])
            with dep.open("a") as stream:
                stream.write("\n// changed outcome")
            third = preview_capture.plan(project, story, ENTRY, specification)
            self.assertNotEqual(first["tasks"][1]["fingerprint"], third["tasks"][1]["fingerprint"])
            invalid = deepcopy(specification)
            invalid["tasks"][0]["after"] = ["copy"]
            with self.assertRaisesRegex(ValueError, "earlier shot"):
                preview_capture.plan(project, story, ENTRY, invalid)

    def test_ordered_capture_steps_define_the_acquisition_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            story = example_story()
            specification = brief()
            original = preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]
            steps = [
                {"id": "scope", "action": "Select a range", "checkpoint": "selected",
                 "visibleResult": "The range changes", "holdMs": 650},
                {"id": "copy", "action": "Copy", "checkpoint": "copied",
                 "visibleResult": "Copied is visible", "holdMs": 0},
            ]
            specification["tasks"][0]["steps"] = steps
            compiled = preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]
            self.assertEqual(compiled["steps"], steps)
            self.assertNotEqual(compiled["fingerprint"], original["fingerprint"])
            steps[0]["holdMs"] = 750
            self.assertNotEqual(preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]["fingerprint"],
                                compiled["fingerprint"])
            steps.reverse()
            with self.assertRaisesRegex(ValueError, "final capture step"):
                preview_capture.plan(root, story, ENTRY, specification)

    def test_frame_cues_require_distinct_reviewed_states_inside_the_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            specification = brief()
            before = base64.b64encode(bytes(512)).decode()
            after = base64.b64encode(bytes([70]) * 512).decode()
            cue = {"region": [12, 40, 80, 30], "before": before, "after": after,
                   "reference": {"sha256": "a" * 64, "beforeMs": 200, "afterMs": 500}}
            specification["tasks"][0]["steps"] = [
                {"id": "copy", "action": "Copy", "checkpoint": "copied",
                 "visibleResult": "Copied is visible", "holdMs": 0, "frameCues": [cue]}
            ]
            story = example_story()
            normal = preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]
            specification["tasks"][0]["finishOnFrameCue"] = True
            automatic = preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]
            self.assertTrue(automatic["finishOnFrameCue"])
            self.assertNotEqual(automatic["fingerprint"], normal["fingerprint"])
            cue["region"] = [2550, 40, 80, 30]
            with self.assertRaisesRegex(ValueError, "width"):
                preview_capture.plan(root, story, ENTRY, specification)
            cue.update(region=[12, 40, 80, 30], after=before)
            with self.assertRaisesRegex(ValueError, "too similar"):
                preview_capture.plan(root, story, ENTRY, specification)
            specification["tasks"][0]["steps"][0].pop("frameCues")
            with self.assertRaisesRegex(ValueError, "every step"):
                preview_capture.plan(root, story, ENTRY, specification)

    def test_edit_budget_is_checked_before_recording_and_keeps_acquisition_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            specification = brief()
            task = specification["tasks"][0]
            task["actionTimeoutMs"] = 20000
            cue = {"region": [12, 40, 80, 30], "before": base64.b64encode(bytes(512)).decode(),
                   "after": base64.b64encode(bytes([70]) * 512).decode(),
                   "reference": {"sha256": "a" * 64, "beforeMs": 200, "afterMs": 500}}
            task["steps"] = [{"id": "copy", "action": "Copy", "checkpoint": "copied",
                              "visibleResult": "Copied is visible", "holdMs": 0, "frameCues": [cue]}]
            story = example_story()
            original = preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]
            edit = {"durationMs": 15000, "shots": [{"step": "copy", "durationMs": 15000,
                                                   "leadMs": 12000, "coverage": "Review the question before copying."}]}
            task["editPlan"] = edit
            planned = preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]
            self.assertEqual(planned["editPlan"], edit)
            self.assertEqual(planned["fingerprint"], original["fingerprint"])

            edit.update(continuous=True, camera=[{"atMs": 0, "center": [1280, 800], "zoom": 1}])
            directed = preview_capture.plan(root, story, ENTRY, specification)["tasks"][0]
            self.assertEqual(directed["fingerprint"], original["fingerprint"])
            edit["camera"][0]["center"] = [2560, 800]
            with self.assertRaisesRegex(ValueError, "decoded source pixel"):
                preview_capture.plan(root, story, ENTRY, specification)
            edit["camera"][0]["center"] = [1280, 800]

            automatic = deepcopy(specification)
            automatic["tasks"][0]["editPlan"] = {"durationMs": 15000, "strategy": "evidence",
                                                   "brief": "Show the real result after copying the question."}
            auto_task = preview_capture.plan(root, story, ENTRY, automatic)["tasks"][0]
            self.assertEqual(auto_task["fingerprint"], original["fingerprint"])
            automatic["tasks"][0]["editPlan"]["camera"] = edit["camera"]
            with self.assertRaisesRegex(ValueError, "frame-directed edit plan"):
                preview_capture.plan(root, story, ENTRY, automatic)

            for changes, error in [({"step": "prepare"}, "in order"),
                                   ({"leadMs": 13500}, "full result hold"),
                                   ({"durationMs": 14999}, "frame grid"),
                                   ({"durationMs": 14900}, "add up"),
                                   ({"leadMs": True}, "copy lead"),
                                   ({"captionWindow": {"startMs": 12500, "endMs": 15100}}, "endMs"),
                                   ({"contextRegions": [[2550, 40, 80, 30]]}, "width")]:
                with self.subTest(changes=changes):
                    invalid = deepcopy(specification)
                    invalid["tasks"][0]["editPlan"]["shots"][0].update(changes)
                    with self.assertRaisesRegex(ValueError, error):
                        preview_capture.plan(root, story, ENTRY, invalid)
            task["steps"][0].pop("frameCues")
            with self.assertRaisesRegex(ValueError, "frame cues for every step"):
                preview_capture.plan(root, story, ENTRY, specification)
