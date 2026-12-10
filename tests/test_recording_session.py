"""Exercise the recorder handshake with actual pipes and bounded process shutdown."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from test_preview_story import SCRIPTS
sys.path.insert(0, str(SCRIPTS))
import recording_session


class RecordingSessionTests(unittest.TestCase):
    def _drive(self, checkpoint, minimum=0):
        task = {"shot": "copy", "ready": "preview-visible", "outcome": "copied",
                "leadMs": 40, "actionTimeoutMs": 650, "holdMs": 100, "tailMs": 50}
        if minimum:
            task["editPlan"] = {"durationMs": minimum}
        read_fd, write_fd = os.pipe()
        with tempfile.TemporaryDirectory() as directory, os.fdopen(read_fd, "rb") as driver, os.fdopen(write_fd, "wb") as sink:
            flag = Path(directory).resolve() / "capture.stop"
            script = ("from pathlib import Path\nimport sys,time\n"
                      "print('RECORDING_STARTED',file=sys.stderr,flush=True)\n"
                      "while not Path(sys.argv[-1]).exists(): time.sleep(0.005)\n")
            times = {}

            def status(event, **data):
                times[event] = time.monotonic()
                if event == "ready":
                    session = data["session"]
                    sink.write(json.dumps({"session": session, "event": "action"}).encode() + b"\n")
                    if checkpoint is not None:
                        sink.write(json.dumps({"session": session, "event": "result",
                                               "checkpoint": checkpoint}).encode() + b"\n")
                    sink.flush()

            with patch.object(recording_session, "report", side_effect=status):
                command = [sys.executable, "-c", script]
                if checkpoint == "copied":
                    evidence = recording_session.record(command, flag, task, driver=driver)
                    if minimum:
                        elapsed = sum(evidence[field] for field in (
                            "readyAfterNativeStartMs", "outcomeReceivedMs", "stopAfterOutcomeMs",
                        ))
                        # The receipt rounds three intervals independently to milliseconds.
                        self.assertGreaterEqual(elapsed, minimum - 1)
                    self.assertEqual(evidence["clock"], "driver-receipt-monotonic")
                    self.assertEqual(evidence["outcome"], "copied")
                    self.assertGreaterEqual(time.monotonic() - times["holding"], 0.14)
                else:
                    with self.assertRaisesRegex(ValueError, "visible outcome|planned visible result"):
                        recording_session.record(command, flag, task, driver=driver)
                    self.assertNotIn("holding", times)
            self.assertTrue(flag.exists(), "Finalize the recorder after success or failure")

    def test_stops_after_confirmed_outcome_holds(self):
        self._drive("copied")

    def test_does_not_stop_before_the_planned_source_duration(self):
        self._drive("copied", minimum=450)

    def test_wrong_outcome_stops_without_claiming_success(self):
        self._drive("wrong-checkpoint")

    def test_missing_outcome_has_a_deadline(self):
        self._drive(None)

    def test_step_observations_reject_drift_skipped_holds_and_wrong_checkpoints(self):
        task = {"steps": [{"id": "preview", "checkpoint": "shown", "holdMs": 650},
                          {"id": "copy", "checkpoint": "copied", "holdMs": 0}]}
        observations = [{"step": "preview", "checkpoint": "shown", "actionMs": 0, "resultMs": 200},
                        {"step": "copy", "checkpoint": "copied", "actionMs": 850, "resultMs": 1100}]
        self.assertEqual(recording_session.validate_observations(task, observations, 1101), observations)
        for invalid in ({"actionMs": 849}, {"resultMs": 1102}, {"resultMs": True}, {"checkpoint": "unexpected"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                recording_session.validate_observations(task, [observations[0], dict(observations[1], **invalid)], 1101)

    def _drive_live_cue(self, finish_on_frame, dispatch_step=False):
        task = {"shot": "copy", "ready": "preview-visible", "outcome": "copied",
                "leadMs": 20, "actionTimeoutMs": 1200, "holdMs": 110, "tailMs": 20,
                "steps": [{"id": "copy", "checkpoint": "copied", "holdMs": 0, "frameCues": [{}]}],
                "finishOnFrameCue": finish_on_frame}
        read_fd, write_fd = os.pipe()
        with tempfile.TemporaryDirectory() as directory, os.fdopen(read_fd, "rb") as driver, os.fdopen(write_fd, "wb") as sink:
            flag = Path(directory).resolve() / "capture.stop"
            script = (
                "from pathlib import Path\nimport json,sys,time\n"
                "print('RECORDING_STARTED',file=sys.stderr,flush=True)\n"
                "begin=Path(sys.argv[-1]).with_name('action')\n"
                "while not begin.exists(): time.sleep(.005)\n"
                "time.sleep(.08)\n"
                "wall=round(time.time()*1000)\n"
                "print('FRAME_CUE '+json.dumps(dict(step='copy',checkpoint='copied',"
                "displayUptimeMs=round(time.monotonic()*1000),displayUnixMs=wall,observedUnixMs=wall)),"
                "file=sys.stderr,flush=True)\n"
                "while not Path(sys.argv[-1]).exists(): time.sleep(.005)\n"
            )
            events = {}

            def status(event, **fields):
                events[event] = time.monotonic()
                if event == "ready":
                    session = fields["session"]
                    events["session"] = session
                    messages = [{"event": "action", "session": session}]
                    if not finish_on_frame:
                        messages.append({"event": "result", "session": session, "checkpoint": "copied",
                                         "observations": [{"step": "copy", "checkpoint": "copied",
                                                           "actionMs": 0, "resultMs": 0}]})
                    sink.write("".join(json.dumps(item) + "\n" for item in messages).encode())
                    sink.flush()
                elif event == "action":
                    if dispatch_step:
                        message = {"event": "step-action", "session": events["session"], "step": "copy",
                                   "dispatchedUptimeMs": round(time.monotonic() * 1000)}
                        sink.write(json.dumps(message).encode() + b"\n")
                        sink.flush()
                    flag.with_name("action").touch()

            receipt = recording_session.record([sys.executable, "-c", script], flag, task, driver, notify=status)
            self.assertEqual(receipt["frameChecks"][0]["checkpoint"], "copied")
            self.assertGreaterEqual(events["holding"], events["frame-check"])
            self.assertGreaterEqual(events["finalizing"] - events["holding"], .13)
            return receipt

    def test_live_cues_gate_the_hold_even_after_the_driver_reports(self):
        self.assertIn("observations", self._drive_live_cue(False))

    def test_recorder_can_finish_on_the_last_checked_frame_without_driver_readback(self):
        receipt = self._drive_live_cue(True)
        self.assertEqual(receipt["resultSource"], "frame-cue")
        self.assertNotIn("observations", receipt)

    def test_step_dispatch_is_retained_separately_from_the_visible_checkpoint(self):
        receipt = self._drive_live_cue(True, dispatch_step=True)
        dispatch, = receipt["stepActions"]
        shown, = receipt["frameChecks"]
        self.assertEqual(dispatch["step"], shown["step"])
        self.assertLess(dispatch["dispatchedUptimeMs"], shown["displayUptimeMs"])

    def test_frame_checks_reject_incomplete_stale_or_out_of_order_results(self):
        task = {"steps": [{"id": "scope", "checkpoint": "selected", "holdMs": 650, "frameCues": [{}]},
                          {"id": "copy", "checkpoint": "copied", "holdMs": 0, "frameCues": [{}]}]}
        scope = {"step": "scope", "checkpoint": "selected", "displayUptimeMs": 5000,
                 "displayUnixMs": 10000, "observedUnixMs": 10035}
        copied = {"step": "copy", "checkpoint": "copied", "displayUptimeMs": 5650,
                  "displayUnixMs": 10650, "observedUnixMs": 10680}
        recording_session.validate_frame_checks(task, [scope, copied])
        for invalid in ([scope], [copied, scope], [scope, dict(copied, displayUptimeMs=5649)]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                recording_session.validate_frame_checks(task, invalid)
