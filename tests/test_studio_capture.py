"""Exercise interactive Studio's managed capture transport over loopback."""
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from test_preview_capture import brief
from test_preview_story import example_story
import recording_session
from studio_server import make_handler


class StudioCaptureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.config = self.root / "creative.config.json"
        story = example_story()
        story.update(takes={}, variants={})
        story["shots"][0]["holdMs"] = 500
        self.config.write_text(json.dumps({
            "project": {"id": "capture-fixture", "defaultLocale": "zh-Hans", "locales": ["zh-Hans"]},
            "targets": ["mac_16_10"], "cards": [], "previewStory": story,
            "previewVideo": {"enabled": True, "targets": {"mac_16_10": {}}},
        }))
        self.spec = brief()
        self.spec["tasks"][0]["steps"] = [
            {"id": "copy", "action": "Copy the question", "checkpoint": "copied",
             "visibleResult": "Copy confirmation is visible", "holdMs": 0}
        ]
        (self.root / "capture.json").write_text(json.dumps(self.spec))
        handler = make_handler(self.root, self.config, capture_enabled=True)
        self.addCleanup(handler.capture.close)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}/api/preview-capture"
        recorder = patch("preview_capture.record_shot", side_effect=self.fake_recorder)
        self.record = recorder.start()
        self.capture = handler.capture
        self.addCleanup(recorder.stop)

    def fake_recorder(self, core, plan, task, window, ready, owner, retry_of, retake, *, driver, notify, cancelled):
        attempt = "attempt-" + str(self.record.call_count)
        notify("attempt", runId="run", attemptId=attempt)
        flag = self.root / (attempt + ".stop")
        code = ("from pathlib import Path\nimport sys,time\n"
                "print('RECORDING_STARTED',file=sys.stderr,flush=True)\n"
                "while not Path(sys.argv[-1]).exists(): time.sleep(0.005)\n")
        self.timing = recording_session.record([sys.executable, "-c", code], flag, task, driver,
                                               notify=notify, cancelled=cancelled)
        return {"capture_artifact_id": "fixture-movie", "evidence_artifact_id": "fixture-receipt"}

    def call(self, payload=None, suffix="", status=200, headers=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.url + suffix, data, {"Content-Type": "application/json", **(headers or {})})
        try:
            with urlopen(request, timeout=3) as response:
                self.assertEqual(response.status, status)
                return json.load(response)
        except HTTPError as error:
            with error:
                self.assertEqual(error.code, status)
                return json.load(error)

    def wait_for(self, phase):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            capture = self.call()["capture"]
            if capture["phase"] == phase:
                return capture
            if capture["phase"] in {"failed", "cancelled", "succeeded"}:
                self.fail(capture)
            time.sleep(0.02)
        self.fail(f"Expected {phase}, received {capture}")

    def start_payload(self):
        plan = self.call(suffix="/plan")
        return {"action": "start", "spec": "capture.json", "planId": plan["planId"], "shot": "prepare",
                "windowId": 42, "ready": "open", "confirm": "RECORD"}

    def test_formal_route_records_ordered_observations_and_the_last_hold(self):
        payload = self.start_payload()
        session = self.call(payload)["id"]
        self.wait_for("ready")
        self.call(payload, status=409)
        result = {"action": "result", "session": session, "checkpoint": "copied",
                  "observations": [{"step": "copy", "checkpoint": "copied", "actionMs": 0, "resultMs": 0}]}
        self.call(result, status=409)
        self.call({"action": "action", "session": "stale"}, status=409)
        self.call({"action": "action", "session": session})
        self.wait_for("driving")
        self.call(dict(result, observations=[]), status=400)
        self.call(result)
        capture = self.wait_for("succeeded")
        self.assertEqual(capture["result"]["capture_artifact_id"], "fixture-movie")
        self.assertEqual(self.timing["observations"], result["observations"])
        self.assertGreaterEqual(self.timing["stopAfterOutcomeMs"], self.timing["holdMs"] + self.timing["tailMs"])

    def test_driver_waits_for_the_monitor_to_accept_action(self):
        accepted = threading.Event()
        proceed = threading.Event()
        self.addCleanup(proceed.set)
        notify = self.capture._notify

        def slow_acknowledgement(event, **fields):
            if event == "action":
                accepted.set()
                if not proceed.wait(timeout=2):
                    raise RuntimeError("Test did not release acknowledgement")
            notify(event, **fields)

        with patch.object(self.capture, "_notify", side_effect=slow_acknowledgement):
            session = self.call(self.start_payload())["id"]
            self.wait_for("ready")
            action = self.call({"action": "action", "session": session})
            self.assertTrue(accepted.wait(timeout=1))
            try:
                self.assertEqual(action["phase"], "arming")
                self.assertEqual(self.call()["capture"]["phase"], "arming")
                self.assertFalse(self.capture.worker.daemon)
            finally:
                proceed.set()
            self.wait_for("driving")
            self.call({"action": "cancel", "session": session})
            self.wait_for("cancelled")

    def test_cancel_and_retry_keep_attempt_identity_and_reset_readiness(self):
        payload = self.start_payload()
        session = self.call(payload)["id"]
        self.wait_for("ready")
        self.call({"action": "cancel", "session": session})
        cancelled = self.wait_for("cancelled")
        retake = self.call(dict(payload, retryOf=cancelled["attemptId"]))
        self.assertNotEqual(retake["id"], session)
        self.wait_for("ready")
        self.assertEqual(self.record.call_args.args[6], cancelled["attemptId"])
        self.call({"action": "cancel", "session": retake["id"]})
        self.wait_for("cancelled")

    def test_start_rechecks_plan_and_rejects_untrusted_requests(self):
        payload = self.start_payload()
        self.call(payload, headers={"Origin": "https://example.com"}, status=403)
        self.call(dict(payload, confirm="preview"), status=400)
        self.call(dict(payload, ready="unverified"), status=400)
        self.call(suffix="/plan?spec=../capture.json", status=400)
        self.spec["tasks"][0]["fixture"] = "new-fixture"
        (self.root / "capture.json").write_text(json.dumps(self.spec))
        self.call(payload, status=409)
        self.record.assert_not_called()
