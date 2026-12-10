"""Drive one bounded recorder from a consumer's live readiness and outcome observations."""
import json
import os
import secrets
import selectors
import signal
import subprocess
import sys
import time

from safe_staging import staged_file


class CaptureCancelled(Exception):
    pass


def report(event, **fields):
    print("CAPTURE_EVENT " + json.dumps({"event": event, **fields}), file=sys.stderr, flush=True)


def _lines(selector, key, pending):
    data = os.read(key.fd, 4096)
    if not data:
        selector.unregister(key.fileobj)
        if key.data == "driver":
            raise ValueError("The capture driver disconnected before observing the result")
        return []
    lines = (pending[key.data] + data).split(b"\n")
    pending[key.data] = lines.pop()
    if key.data == "driver" and any(len(line) > 8192 for line in [pending[key.data], *lines]):
        raise ValueError("Capture protocol line is too long")
    return [line.rstrip(b"\r") for line in lines]


def _stop(flag):
    with staged_file(flag.parent) as staged:
        staged.publish(flag)


def validate_observations(task, observations, elapsed_ms):
    steps = task.get("steps")
    if not steps or not isinstance(observations, list) or len(observations) != len(steps):
        raise ValueError("Confirm every planned capture step in order")
    earliest_action = 0
    for index, (step, item) in enumerate(zip(steps, observations)):
        if (not isinstance(item, dict) or set(item) != {"step", "checkpoint", "actionMs", "resultMs"}
                or (item["step"], item["checkpoint"]) != (step["id"], step["checkpoint"])):
            raise ValueError("Confirm every planned capture step in order")
        action, result = item["actionMs"], item["resultMs"]
        if (type(action) is not int or type(result) is not int or
                (index == 0 and action != 0) or not earliest_action <= action <= result <= elapsed_ms):
            raise ValueError("Step timing must include the planned holds and fit inside the live capture")
        earliest_action = result + step["holdMs"]
    return observations


def validate_frame_checks(task, checks, *, complete=True):
    expected = [step for step in task.get("steps", []) if "frameCues" in step]
    if (not isinstance(checks, list) or len(checks) > len(expected)
            or (complete and len(checks) != len(expected))):
        raise ValueError("The recorder must confirm every planned frame checkpoint")
    earliest = 0
    for step, check in zip(expected, checks):
        if (not isinstance(check, dict)
                or set(check) != {"step", "checkpoint", "displayUptimeMs", "displayUnixMs", "observedUnixMs"}
                or (check["step"], check["checkpoint"]) != (step["id"], step["checkpoint"])):
            raise ValueError("Frame checkpoints must follow the planned step order")
        display, wall, observed = (check[key] for key in ("displayUptimeMs", "displayUnixMs", "observedUnixMs"))
        if (any(type(val) is not int for val in (display, wall, observed)) or display < earliest
                or wall <= 0 or not -2 <= observed - wall <= 1500):
            raise ValueError("Frame checkpoint timing must preserve the planned holds")
        earliest = display + max(1, step["holdMs"])


def validate_step_actions(task, actions, ready, stopped, frame_checks):
    order = {step["id"]: index for index, step in enumerate(task.get("steps", []))}
    displayed = {check["step"]: check["displayUptimeMs"] for check in frame_checks}
    if (not isinstance(actions, list) or len(actions) > len(order) or type(ready) is not int
            or type(stopped) is not int or not 0 <= ready <= stopped):
        raise ValueError("Step dispatches must refer to the live capture window")
    previous_index, previous_time = -1, ready - 1
    for entry in actions:
        if not isinstance(entry, dict) or set(entry) != {"step", "dispatchedUptimeMs"}:
            raise ValueError("Step dispatch requires the step ID and monotonic uptime")
        name, dispatch = entry["step"], entry["dispatchedUptimeMs"]
        index = order.get(name, -1) if isinstance(name, str) else -1
        if (index <= previous_index or type(dispatch) is not int or not previous_time < dispatch <= stopped
                or dispatch > displayed.get(name, stopped) + 2):
            raise ValueError("Step dispatches must follow task order and precede their visible checkpoints")
        previous_index, previous_time = index, dispatch


def _check_cancelled(cancelled):
    if cancelled is not None and cancelled.is_set():
        raise CaptureCancelled("Capture cancelled")


def _monitor(process, driver, flag, task, notify, cancelled):
    token = secrets.token_hex(16)
    startup_deadline = time.monotonic() + 180
    native_start = ready = action = reported = result = None
    observations = None
    frame_checks = []
    step_actions = []
    expected_frames = sum("frameCues" in step for step in task.get("steps", []))
    finish_on_frame = task.get("finishOnFrameCue", False)
    minimum = task.get("editPlan", {}).get("durationMs", 0)
    pending = {"recorder": b"", "driver": b""}
    with selectors.DefaultSelector() as selector:
        selector.register(process.stderr, selectors.EVENT_READ, "recorder")
        selector.register(driver, selectors.EVENT_READ, "driver")
        while process.poll() is None:
            _check_cancelled(cancelled)
            now = time.monotonic()
            if native_start is None and now >= startup_deadline:
                raise ValueError("The native recorder did not become ready")
            if native_start is not None and ready is None and now >= native_start + task["leadMs"] / 1000:
                ready = now
                notify("ready", session=token, shot=task["shot"], outcome=task["outcome"])
            if ready is not None and result is None and now >= ready + task["actionTimeoutMs"] / 1000:
                if len(frame_checks) != expected_frames:
                    raise ValueError("A planned visible checkpoint did not match the recorded window")
                raise ValueError(f"Expected visible outcome {task['outcome']} before the capture deadline")
            if (result is None and len(frame_checks) == expected_frames
                    and (reported is not None or (finish_on_frame and frame_checks))):
                result = now
                if finish_on_frame:
                    selector.unregister(driver)
                notify("holding", shot=task["shot"], holdMs=task["holdMs"])
            if (result is not None and now >= result + (task["holdMs"] + task["tailMs"]) / 1000
                    and now >= native_start + minimum / 1000):
                notify("finalizing", shot=task["shot"])
                _check_cancelled(cancelled)
                _stop(flag)
                timing = {"shot": task["shot"], "ready": task["ready"], "outcome": task["outcome"],
                        "clock": "driver-receipt-monotonic", "actionReceivedMs": round((action - ready) * 1000),
                        "outcomeReceivedMs": round((result - ready) * 1000),
                        "readyAfterNativeStartMs": round((ready - native_start) * 1000),
                        "stopAfterOutcomeMs": round((now - result) * 1000),
                        "holdMs": task["holdMs"], "tailMs": task["tailMs"]}
                if observations is not None:
                    timing.update(observations=observations, observationClock="driver-elapsed-from-first-action")
                if frame_checks:
                    timing.update(frameChecks=frame_checks, nativeStartedUptimeMs=round(native_start * 1000))
                if step_actions:
                    ready_ms, stop_ms = round(ready * 1000), round(now * 1000)
                    validate_step_actions(task, step_actions, ready_ms, stop_ms, frame_checks)
                    timing.update(stepActions=step_actions, readyUptimeMs=ready_ms, stopUptimeMs=stop_ms)
                    actions_by_step = {entry["step"]: entry["dispatchedUptimeMs"] for entry in step_actions}
                    timing["stepTimings"] = [
                        {"step": check["step"],
                         "dispatchToVisibleMs": max(0, check["displayUptimeMs"] - actions_by_step[check["step"]]),
                         "frameObservationMs": max(0, check["observedUnixMs"] - check["displayUnixMs"])}
                        for check in frame_checks if check["step"] in actions_by_step]
                if finish_on_frame:
                    timing["resultSource"] = "frame-cue"
                return timing
            for key, _ in selector.select(0.025):
                for line in _lines(selector, key, pending):
                    if key.data == "recorder":
                        if line == b"RECORDING_STARTED" and native_start is None:
                            native_start = time.monotonic()
                        if line.startswith(b"FRAME_CUE "):
                            check = json.loads(line.removeprefix(b"FRAME_CUE "))
                            frame_checks.append(check)
                            validate_frame_checks(task, frame_checks, complete=False)
                            if action is None or not round(action * 1000) <= check["displayUptimeMs"] <= (
                                    round(time.monotonic() * 1000) + 2):
                                raise ValueError("Frame checkpoint falls outside the current action")
                            notify("frame-check", **check)
                        print(line.decode(errors="replace"), file=sys.stderr, flush=True)
                        continue
                    event = json.loads(line)
                    if ready is None or not isinstance(event, dict) or event.get("session") != token:
                        raise ValueError("Capture observation must refer to the current ready session")
                    if event == {"session": token, "event": "action"} and action is None:
                        action = time.monotonic()
                        notify("action", shot=task["shot"])
                    elif (event.get("event") == "step-action" and action is not None
                          and set(event) == {"session", "event", "step", "dispatchedUptimeMs"}):
                        dispatch = event["dispatchedUptimeMs"]
                        received = round(time.monotonic() * 1000)
                        if type(dispatch) is not int or not received - 250 <= dispatch <= received + 2:
                            raise ValueError("Step dispatch is outside the current driver clock")
                        observed = {"step": event["step"], "dispatchedUptimeMs": dispatch}
                        step_actions.append(observed)
                        validate_step_actions(task, step_actions, round(ready * 1000), received + 2, frame_checks)
                        notify("step-action", **observed)
                    elif (event.get("event") == "result" and event.get("checkpoint") == task["outcome"]
                            and set(event) == ({"event", "session", "checkpoint", "observations"}
                                               if "steps" in task else {"event", "session", "checkpoint"})
                            and action is not None and reported is None and not finish_on_frame):
                        received = time.monotonic()
                        if "steps" in task:
                            observations = validate_observations(task, event["observations"],
                                                                 round((received - action) * 1000))
                        reported = received
                        selector.unregister(driver)
                    else:
                        raise ValueError("Expected one action followed by the planned visible result")
    diagnostic = process.stderr.read().decode(errors="replace").strip()
    raise ValueError("Native capture ended before the expected outcome hold"
                     + (": " + diagnostic[-1200:] if diagnostic else ""))


def record(command, flag, task, driver=None, *, notify=None, cancelled=None):
    from recording_resources import recorder_options
    _check_cancelled(cancelled)
    process = subprocess.Popen([*command, "--stop-file", str(flag)], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True,
                               **recorder_options())
    try:
        timing = _monitor(process, sys.stdin if driver is None else driver, flag, task, notify or report, cancelled)
        _, diagnostic = process.communicate(timeout=180)
        if diagnostic:
            print(diagnostic.decode(errors="replace").rstrip(), file=sys.stderr, flush=True)
        if process.returncode:
            raise ValueError("The native recorder did not finalize the requested shot")
        return timing
    finally:
        if process.poll() is None:
            # Ask our recorder to finalize before terminating its process group.
            try:
                _stop(flag)
            except (ValueError, OSError):
                pass
            try:
                process.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate(timeout=10)
        if process.stderr:
            process.stderr.close()
