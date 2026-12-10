"""Loopback transport for Studio and Agent drivers using the managed recorder."""
import json
import os
import threading
import time

from artifact_lifecycle import Lifecycle
import preview_capture
import preview_story
from record_primitives import identifier, safe_id
from preview_render_cache import fingerprint
from recording_session import CaptureCancelled, validate_observations


ACTIVE = {"starting", "ready", "arming", "driving", "confirming", "holding", "finalizing", "cancelling"}


class CaptureConflict(ValueError):
    pass


class StudioCapture:
    def __init__(self, root, configuration):
        self.root = root
        self.configuration = configuration
        self.lock = threading.Lock()
        self.current = None
        self.worker = None
        self.closed = False

    def _plan(self, name):
        spec = preview_capture.specification(self.root, name)
        core = Lifecycle.from_configuration(self.root, self.configuration)
        _, plan = preview_capture.resolve(core, spec)
        return core, {**plan, "planId": fingerprint([core._configuration_layers.revision, plan])}

    def plan(self, name):
        return self._plan(name)[1]

    def _snapshot(self):
        return dict(self.current) if self.current else None

    def status(self):
        with self.lock:
            return self._snapshot()

    def _set_phase(self, phase, **fields):
        events = {**self.current["events"], phase: round((time.monotonic() - self.started) * 1000)}
        self.current.update(phase=phase, events=events, **fields)

    def start(self, spec, plan_id, shot, window, ready, retake=False, retry_of=None):
        if type(retake) is not bool:
            raise ValueError("Retake must be a boolean")
        preview_story.integer(window, "window ID", 1, 2**32 - 1)
        if retry_of is not None:
            safe_id(retry_of)
        core, plan = self._plan(spec)
        if plan_id != plan["planId"]:
            raise CaptureConflict("Capture plan changed. Reload it and prepare the current task.")
        task = preview_capture.task_for(plan, safe_id(shot))
        if ready != task["ready"]:
            raise ValueError(f"Confirm the prepared checkpoint {task['ready']}")
        if task["status"] == "reuse" and not retake:
            raise ValueError("Select a retake to replace verified footage")
        with self.lock:
            if self.closed or (self.current and self.current["phase"] in ACTIVE):
                raise CaptureConflict("Finish or cancel the current recording before starting another")
            source, sink = os.pipe()
            self.sink = sink
            self.cancelled = threading.Event()
            self.task = task
            self.core = core
            self.token = None
            self.started = time.monotonic()
            self.current = {"id": identifier(), "shot": shot, "variant": plan["variant"], "planId": plan_id,
                            "windowId": window, "outcome": task["outcome"], "events": {},
                            "steps": task.get("steps", []), "holdMs": task["holdMs"], "frameChecks": [],
                            "finishOnFrameCue": task.get("finishOnFrameCue", False)}
            self._set_phase("starting")
            self.worker = threading.Thread(target=self._record, args=(core, plan, task, window,
                                                                      ready, retry_of, retake, source), daemon=False)
            try:
                self.worker.start()
            except RuntimeError:
                os.close(sink)
                os.close(source)
                self._set_phase("failed", error="Could not start the capture worker")
                raise
            return self._snapshot()

    def _notify(self, event, **fields):
        with self.lock:
            if self.cancelled.is_set():
                raise CaptureCancelled("Capture cancelled")
            if event == "attempt":
                self.current.update(runId=fields["runId"], attemptId=fields["attemptId"])
            elif event == "preflight":
                self.current["preflight"] = fields
            elif event == "ready":
                self.token = fields["session"]
                self._set_phase("ready")
            elif event == "action":
                self.action_sent = time.monotonic()
                self._set_phase("driving")
            elif event == "frame-check":
                self.current["frameChecks"] = [*self.current["frameChecks"], fields]
            elif event == "step-action":
                self.current["stepActions"] = [*self.current.get("stepActions", []), fields]
            elif event in ("holding", "finalizing"):
                self._set_phase(event)

    def _record(self, core, plan, task, window, ready, retry_of, retake, source):
        phase, fields = "failed", {"error": "Capture was interrupted"}
        try:
            with os.fdopen(source, "rb") as driver:
                result = preview_capture.record_shot(core, plan, task, window, ready, "studio", retry_of, retake,
                                                      driver=driver, notify=self._notify, cancelled=self.cancelled)
            phase, fields = "succeeded", {"result": result}
        except CaptureCancelled as error:
            phase, fields = "cancelled", {"error": str(error)}
        except Exception as error:
            fields = {"error": str(error) or type(error).__name__}
        finally:
            with self.lock:
                os.close(self.sink)
                self._set_phase(phase, **fields)

    def observe(self, session, event, checkpoint=None, observations=None, *, step=None, dispatched_uptime=None):
        with self.lock:
            if self.current is None or session != self.current["id"]:
                raise CaptureConflict("Select the current capture session")
            phase = self.current["phase"]
            if event == "cancel":
                if phase not in ACTIVE - {"finalizing", "cancelling"}:
                    raise CaptureConflict("This capture can no longer be cancelled")
                self.cancelled.set()
                self._set_phase("cancelling")
                return self._snapshot()
            if (event, phase) not in {("action", "ready"), ("step-action", "driving"), ("result", "driving")}:
                raise CaptureConflict("Wait for the current capture checkpoint")
            message = {"session": self.token, "event": event}
            if event == "step-action":
                if (not isinstance(step, str) or step not in {item["id"] for item in self.task.get("steps", [])}
                        or type(dispatched_uptime) is not int):
                    raise ValueError("Send a planned step ID and its dispatch time on the host clock")
                message.update(step=step, dispatchedUptimeMs=dispatched_uptime)
            if event == "result":
                if self.task.get("finishOnFrameCue"):
                    raise ValueError("The recorder confirms this task from its frame checkpoints")
                if checkpoint != self.task["outcome"]:
                    raise ValueError("Confirm the planned visible result")
                message["checkpoint"] = checkpoint
                if "steps" in self.task:
                    elapsed = round((time.monotonic() - self.action_sent) * 1000)
                    message["observations"] = validate_observations(self.task, observations, elapsed)
                elif observations is not None:
                    raise ValueError("This capture has no declared steps")
            line = json.dumps(message).encode()
            if len(line) > 8192:
                raise ValueError("Capture protocol line is too long")
            try:
                pending = memoryview(line + b"\n")
                while pending:
                    pending = pending[os.write(self.sink, pending):]
            except BrokenPipeError:
                raise CaptureConflict("The recorder has ended; reload the capture status") from None
            if event == "action":
                self._set_phase("arming")
            elif event == "result":
                self._set_phase("confirming")
            return self._snapshot()

    def media(self, session):
        with self.lock:
            if (self.current is None or session != self.current["id"]
                    or self.current["phase"] != "succeeded"):
                raise ValueError("Select a completed capture")
            artifact_id = self.current["result"]["capture_artifact_id"]
            core = self.core
        artifact = core.verify_artifact(artifact_id)
        return core.object_path(artifact["sha256"])

    def perform(self, payload):
        fields = {
            "windows": (("spec", "planId"), ()),
            "start": (("spec", "planId", "shot", "windowId", "ready", "confirm"), ("retake", "retryOf")),
            "action": (("session",), ()),
            "step-action": (("session", "step", "dispatchedUptimeMs"), ()),
            "result": (("session", "checkpoint"), ("observations",)),
            "cancel": (("session",), ()),
        }
        action = payload.get("action")
        if not isinstance(action, str) or action not in fields:
            raise ValueError("Unknown preview capture action")
        values = {key: value for key, value in payload.items() if key != "action"}
        preview_story.record(values, *fields[action], label=f"capture {action}")
        if action == "windows":
            plan = self.plan(values["spec"])
            if values["planId"] != plan["planId"]:
                raise CaptureConflict("Capture plan changed. Reload it before finding windows.")
            return {"windows": preview_capture.windows(plan["application"]["bundleId"])}
        if action == "start":
            if values["confirm"] != "RECORD":
                raise ValueError("Explicit recording confirmation is required")
            return self.start(values["spec"], values["planId"], values["shot"], values["windowId"],
                              values["ready"], values.get("retake", False), values.get("retryOf"))
        return self.observe(values["session"], action, values.get("checkpoint"), values.get("observations"),
                            step=values.get("step"), dispatched_uptime=values.get("dispatchedUptimeMs"))

    def close(self):
        with self.lock:
            self.closed = True
            if self.current and self.current["phase"] in ACTIVE - {"finalizing"}:
                self.cancelled.set()
            worker = self.worker
        if worker is not None:
            worker.join()
