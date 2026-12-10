"""Compile capture tasks from story intent and bind verified footage to those tasks."""
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import capture_frame_cues
from preview_camera import Camera
import preview_story
import preview_take
from record_primitives import canonical, digest, safe_id


LEAD_MS = 300
TAIL_MS = 250


def _application(value):
    preview_story.record(value, ("bundleId", "width", "height", "fps"), label="capture application")
    if not isinstance(value["bundleId"], str) or not re.fullmatch(
            r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value["bundleId"]):
        raise ValueError("Capture requires the exact application bundle ID")
    for axis in ("width", "height"):
        if preview_story.integer(value[axis], "capture " + axis, 2, 7680) % 2:
            raise ValueError("Capture dimensions must be even")
    preview_story.integer(value["fps"], "capture fps", 1, 60)
    return value


def _marks(binding, intent, take, fps):
    preview_story._shot_bounds(binding, intent, take, fps)
    preview_story.rect(binding["result"]["region"], take["width"], take["height"])


def _steps(value, outcome, deadline, application):
    steps = preview_story.items(value, "capture steps", 24)
    seen = set()
    for step in steps:
        preview_story.record(step, ("id", "action", "checkpoint", "visibleResult", "holdMs"),
                             ("frameCues",), "capture step")
        identity = safe_id(step["id"])
        if identity in seen:
            raise ValueError("Capture step IDs must be unique")
        seen.add(identity)
        safe_id(step["checkpoint"])
        preview_story.text(step["action"], "capture step action")
        preview_story.text(step["visibleResult"], "capture step visible result")
        preview_story.integer(step["holdMs"], "capture step hold", 0, 120000)
        if "frameCues" in step:
            capture_frame_cues.validate_regions(step["frameCues"], application["width"], application["height"])
    if not steps or steps[-1]["checkpoint"] != outcome or steps[-1]["holdMs"] != 0:
        raise ValueError("The final capture step must name the outcome and defer its hold to the story")
    steps = [{**step, "holdMs": max(500, step["holdMs"])} for step in steps[:-1]] + [steps[-1]]
    if sum(step["holdMs"] for step in steps) >= deadline:
        raise ValueError("Capture steps must fit inside the action deadline")
    return steps


def result_hold_ms(task, index):
    steps = task["steps"]
    return max(500, steps[index]["holdMs"] if index < len(steps) - 1 else task["holdMs"])


def _edit_plan(value, task, application, fps):
    automatic = isinstance(value, dict) and value.get("strategy") == "evidence"
    if automatic:
        preview_story.record(value, ("durationMs", "strategy", "brief"), label="frame-directed edit plan")
        preview_story.text(value["brief"], "editorial brief", 1200)
    else:
        preview_story.record(value, ("durationMs", "shots"), ("continuous", "camera"), "capture edit plan")
    duration = preview_story.integer(value["durationMs"], "planned duration", 15000, 30000)
    steps = task.get("steps", [])
    if not steps or any("frameCues" not in step for step in steps):
        raise ValueError("A capture edit plan requires frame cues for every step")
    if type(fps) is not int or not 1 <= fps <= 30 or duration * fps % 1000:
        raise ValueError("Choose a planned duration on the App Preview output frame grid")
    max_duration = task["leadMs"] + task["actionTimeoutMs"] + task["holdMs"] + task["tailMs"]
    if duration > max_duration:
        raise ValueError("Set an action timeout that can record the planned footage and final hold")
    if automatic:
        if sum(result_hold_ms(task, i) + math.ceil(1000 / fps) for i in range(len(steps))) > duration:
            raise ValueError("The planned duration cannot fit all action contexts and result holds")
        return value
    if "continuous" in value and type(value["continuous"]) is not bool:
        raise ValueError("Continuous footage must be a boolean")
    if "camera" in value:
        size = (application["width"], application["height"])
        Camera(value["camera"], size, size, preview_story.geometry(*size, *size, "pad"), duration)
    cuts = preview_story.items(value["shots"], "planned cuts", 24)
    if len(cuts) != len(steps):
        raise ValueError("Plan one cut per capture step in order")
    total = 0
    for index, cut in enumerate(cuts):
        preview_story.record(cut, ("step", "durationMs", "leadMs", "coverage"),
                             ("contextRegions", "captionWindow"), "planned cut")
        step = safe_id(cut["step"])
        if step != steps[index]["id"]:
            raise ValueError("Plan one cut per capture step in order")
        budget = preview_story.integer(cut["durationMs"], f"{step} duration", 1, duration)
        lead = preview_story.integer(cut["leadMs"], f"{step} lead", math.ceil(1000 / fps), budget)
        preview_story.text(cut["coverage"], "planned footage")
        for region in preview_story.items(cut.get("contextRegions", []), "planned context regions", 4):
            preview_story.rect(region, application["width"], application["height"])
        if "captionWindow" in cut:
            preview_story.record(cut["captionWindow"], ("startMs", "endMs"), label="planned caption time")
            preview_story.interval(cut["captionWindow"], budget)
        if budget * fps % 1000:
            raise ValueError(f"{step}: planned duration must be on the output frame grid")
        if lead + result_hold_ms(task, index) > budget:
            raise ValueError(f"{step}: planned duration must allow action context and the full result hold")
        total += budget
    if total != duration:
        raise ValueError("Planned cuts must add up to the planned duration")
    return value


def _disposition(root, story, entry, task, application, revision):
    variant = story["variants"].get(entry["key"], {})
    preview_story.record(variant, (), ("shots", "poster", "duration", "fps"), "saved variant")
    bindings = preview_story.items(variant.get("shots", []), "saved shot bindings", 24)
    saved = {row["id"]: row for row in bindings if isinstance(row, dict) and isinstance(row.get("id"), str)}
    binding = saved.get(task["shot"])
    take_id = binding.get("take") if binding else None
    take = story["takes"].get(take_id) if isinstance(take_id, str) else None
    if not take:
        return {"status": "capture", "reason": "No footage is bound to this shot"}
    if (take["locale"], take["target"], take["width"], take["height"]) != (
            entry["locale"], entry["target"], application["width"], application["height"]):
        return {"status": "capture", "reason": "The bound take has a different locale, device or geometry"}
    try:
        preview_take.source_hashes(root, {"takes": {binding["take"]: take}})
        for identity, intent in task.get("declaredIntents", {task["shot"]: task["intent"]}).items():
            if saved.get(identity, {}).get("take") != take_id:
                raise ValueError("The grouped story beats need one matching recording")
            _marks(saved[identity], intent, take, entry["config"].get("fps", 30))
    except (ValueError, OSError) as error:
        return {"status": "capture", "reason": str(error)}
    except KeyError:
        return {"status": "capture", "reason": "The bound shot is missing reviewed frame marks"}
    if take.get("captureFingerprint") == task["fingerprint"]:
        return {"status": "reuse", "take": binding["take"], "sha256": take["sha256"],
                "capturedRevision": take["revision"], "requestedRevision": revision}
    if "captureFingerprint" not in take and take["revision"] == revision:
        return {"status": "review-existing", "take": binding["take"], "source": take["source"],
                "reason": "Verify the recorded setup and result for this capture task"}
    return {"status": "capture", "reason": "The task's acquisition inputs changed"}


def plan(root, story, entry, specification):
    preview_story.record(specification, ("schemaVersion", "variant", "sourceRevision", "application", "tasks"),
                         label="capture specification")
    if type(specification["schemaVersion"]) is not int or specification["schemaVersion"] != 1:
        raise ValueError("Unsupported capture specification version")
    if specification["variant"] != entry["key"] or not entry.get("locale") or not entry.get("target"):
        raise ValueError("Capture requires one enabled locale and device variant")
    revision = safe_id(specification["sourceRevision"])
    application = _application(specification["application"])
    intents = preview_story.validate_story(story)
    order = preview_story.items(specification["tasks"], "capture tasks", 24)
    groups = []
    for task in order:
        preview_story.record(task, ("shot", "fixture", "ready", "outcome", "actionTimeoutMs"),
                             ("after", "sourceInputs", "steps", "finishOnFrameCue", "editPlan", "covers"), "capture task")
        shot = safe_id(task["shot"])
        covers = [safe_id(item) for item in preview_story.items(task.get("covers", [shot]), "covered shots", 24)]
        if not covers or covers[0] != shot or ("covers" in task and len(covers) < 2):
            raise ValueError("A grouped capture must begin with its task shot and cover at least two story beats")
        groups.append(covers)
    if [identity for group in groups for identity in group] != list(intents):
        raise ValueError("Capture tasks must cover the declared shots once in story order")
    tasks = {}
    for task, covers in zip(order, groups):
        shot = task["shot"]
        ready, outcome, fixture = (safe_id(task[key]) for key in ("ready", "outcome", "fixture"))
        deadline = preview_story.integer(task["actionTimeoutMs"], "action timeout", 500, 120000)
        after = [safe_id(key) for key in preview_story.items(task.get("after", []), "earlier shots", 24)]
        if len(set(after)) != len(after) or any(key not in tasks for key in after):
            raise ValueError(f"{shot}: each dependency must name an earlier shot once")
        paths = [preview_story.text(name, "capture source input", 400)
                 for name in preview_story.items(task.get("sourceInputs", []), "capture source inputs")]
        inputs = {name: digest(preview_take.project_file(root, name)) for name in paths}
        intent = intents[shot]
        identity = {
            "version": 1, "story": story["id"], "shot": shot, "variant": entry["key"],
            "application": application, "fixture": fixture, "ready": ready, "outcome": outcome,
            "setup": intent["startState"], "action": intent["action"], "result": intent["result"],
            "source": inputs or revision, "after": {key: tasks[key]["fingerprint"] for key in after},
        }
        resolved = {"shot": shot, "intent": intent, "fixture": fixture, "ready": ready, "outcome": outcome,
                    "after": after, "sourceInputs": inputs,
                    "leadMs": LEAD_MS, "actionTimeoutMs": deadline, "holdMs": intents[covers[-1]]["holdMs"], "tailMs": TAIL_MS}
        if "steps" in task:
            resolved["steps"] = identity["steps"] = _steps(task["steps"], outcome, deadline, application)
        if len(covers) > 1:
            if [step["id"] for step in resolved.get("steps", [])] != covers:
                raise ValueError("Record one step for each covered shot in story order")
            for step in resolved["steps"][:-1]:
                if step["holdMs"] < intents[step["id"]]["holdMs"]:
                    raise ValueError(f"{step['id']}: capture must preserve the story's minimum result hold")
            resolved["covers"] = identity["covers"] = covers
            resolved["declaredIntents"] = {name: intents[name] for name in covers}
            identity["declaredIntents"] = {
                name: {key: intents[name][key] for key in ("startState", "action", "result")}
                for name in covers
            }
        if "finishOnFrameCue" in task and type(task["finishOnFrameCue"]) is not bool:
            raise ValueError("finishOnFrameCue must be a boolean")
        if task.get("finishOnFrameCue"):
            if not resolved.get("steps") or any("frameCues" not in step for step in resolved["steps"]):
                raise ValueError("Finishing on a frame requires verified cues for every step")
            resolved["finishOnFrameCue"] = identity["finishOnFrameCue"] = True
        if "editPlan" in task:
            resolved["editPlan"] = _edit_plan(task["editPlan"], resolved, application, entry["config"].get("fps", 30))
        resolved["fingerprint"] = hashlib.sha256(canonical(identity)).hexdigest()
        tasks[shot] = dict(resolved, **_disposition(root, story, entry, resolved, application, revision))
    return {"schemaVersion": 1, "story": story["id"], "variant": entry["key"], "sourceRevision": revision,
            "application": application, "tasks": list(tasks.values())}


def resolve(core, specification):
    import video_engine
    if not isinstance(specification, dict):
        raise ValueError("Capture specification must be a JSON object")
    key = specification.get("variant")
    entry = next((entry for entry in video_engine.resolve_preview_entries(core.config) if entry["key"] == key), None)
    if entry is None or "previewStory" not in core.config:
        raise ValueError("Enable the capture variant and define its preview story first")
    variant = core.config["previewStory"]["variants"].get(key, {})
    timing = {field: variant[field] for field in ("duration", "fps") if field in variant}
    if timing:
        entry = {**entry, "config": {**entry["config"], **timing}}
    return entry, plan(core.paths.project, core.config["previewStory"], entry, specification)


def specification(root, name):
    from configuration_layers import _read_regular
    return json.loads(_read_regular(preview_take.project_file(root, name)))


def windows(bundle_id):
    run = subprocess.run([sys.executable, str(Path(__file__).with_name("record_app_window.py")),
                          "--bundle-id", bundle_id, "--list-windows", "--execute"],
                         capture_output=True, text=True, timeout=120)
    if run.returncode:
        raise ValueError(run.stderr.strip() or "Window discovery failed; check Screen Recording consent")
    return json.loads(run.stdout)


def task_for(plan, shot):
    task = next((task for task in plan["tasks"] if task["shot"] == shot), None)
    if task is None:
        raise ValueError("The requested shot is outside the capture plan")
    return task


def _check_inputs(root, task):
    for name, expected in task["sourceInputs"].items():
        if digest(preview_take.project_file(root, name)) != expected:
            raise ValueError("A task input changed during capture or review")


def binding(root, entry, plan, task, source, marks, provenance, *, captured_revision=None):
    preview_story.record(marks, ("actionMs", "result"), ("trim", "actionEvidence"), "reviewed capture frame marks")
    take = preview_take.describe(root, source, entry["locale"], entry["target"],
                                 provenance, captured_revision or plan["sourceRevision"], test_clip=True)
    if not take["trial"]["visibleContent"]:
        raise ValueError("The take starts with blank footage; verify the window and permissions")
    media = take["take"]
    app = plan["application"]
    if (media["width"], media["height"]) != (app["width"], app["height"]):
        raise ValueError("Capture dimensions do not match the reviewed task")
    media["captureFingerprint"] = task["fingerprint"]
    take_id = "take-" + hashlib.sha256(canonical([media["sha256"], task["fingerprint"]])).hexdigest()[:24]
    shot = {"id": task["shot"], "take": take_id, **marks}
    _marks(shot, task["intent"], media, entry["config"].get("fps", 30))
    _check_inputs(root, task)
    return {"takeId": take_id, "take": media, "shot": shot}


def _target(plan, task):
    return {"purpose": "preview-capture", "story": plan["story"], "variant": plan["variant"],
            "shot": task["shot"], "sourceRevision": plan["sourceRevision"], "fingerprint": task["fingerprint"]}


def _preflight(plan, work, notify, cancelled):
    from managed_recording import run_recorder
    from recording_session import _check_cancelled

    started = time.monotonic()
    notify("preflight", status="checking")
    try:
        _check_cancelled(cancelled)
        matching = [item for item in windows(plan["bundle_id"])
                    if item.get("window_id") == plan["window_id"] and item.get("bundle_id") == plan["bundle_id"]]
        if len(matching) != 1 or type(matching[0].get("owner_pid")) is not int or matching[0]["owner_pid"] <= 0:
            raise ValueError("Select the current window belonging to the planned application")
        width, height = matching[0]["width"], matching[0]["height"]
        if min(width, height) <= 0 or abs(width * plan["height"] / (height * plan["width"]) - 1) > .02:
            raise ValueError("Window aspect ratio differs from the capture plan. Resize the window or update source geometry.")
        plan["owner_pid"] = matching[0]["owner_pid"]
        trial_dir = work / "preflight"
        trial_dir.mkdir()
        trial_path = trial_dir / "trial.mov"
        trial_plan = {**plan, "output": str(trial_path), "duration": 1.25}
        _check_cancelled(cancelled)
        options = {"cancelled": cancelled} if cancelled is not None else {}
        run_recorder(trial_plan, trial_path, trial_dir / "trial-receipt.json", **options)
        _check_cancelled(cancelled)
        trial = preview_take.trial_clip(trial_path)
        if not trial.get("visibleContent"):
            raise ValueError("The short trial is blank or has no visible UI. Check screen consent and the selected window.")
        trial.update(windowWidth=width, windowHeight=height, elapsedMs=round((time.monotonic() - started) * 1000))
        shutil.rmtree(trial_dir)
    except Exception as error:
        notify("preflight", status="failed", reason=str(error))
        raise
    notify("preflight", status="passed", elapsedMs=trial["elapsedMs"])
    return trial


def record_shot(core, plan, task, window, ready, owner, retry_of=None, retake=False, *,
                driver=None, notify=None, cancelled=None):
    from managed_recording import record, recorder_command
    import recording_session

    if ready != task["ready"]:
        raise ValueError(f"Prepare the exact starting state and confirm checkpoint {task['ready']}")
    if task["status"] == "reuse" and not retake:
        raise ValueError("This task already has verified footage. Request a retake to capture again.")
    app = plan["application"]
    # Leave finalization margin around the driver's stricter action deadline.
    limit = (task["leadMs"] + task["actionTimeoutMs"] + task["holdMs"] + task["tailMs"] + 1500) / 1000
    from recording_adapters import macos_recording_plan
    macos_recording_plan(bundle_id=app["bundleId"], window_id=window, output=Path("take.mov"),
                         duration=limit, width=app["width"], height=app["height"], fps=app["fps"])
    target = _target(plan, task)
    notify = notify or recording_session.report

    def run(plan, output, receipt):
        notify("attempt", shot=task["shot"], runId=run_id, attemptId=output.parent.name)
        _check_inputs(core.paths.project, task)
        trial = _preflight(plan, output.parent, notify, cancelled)
        command = recorder_command(plan, output, receipt)
        cues = capture_frame_cues.recorder_cues(task.get("steps", []))
        if cues:
            from safe_staging import staged_file
            cue_path = output.with_name("capture-frame-cues.json")
            with staged_file(output.parent) as staged:
                staged.stream.write(canonical(cues))
                staged.sync()
                staged.publish(cue_path)
            command.extend(("--frame-cues", str(cue_path)))
        timing = recording_session.record(command,
                                          output.with_name("capture.stop"), task, driver,
                                          notify=notify, cancelled=cancelled)
        minimum = task.get("editPlan", {}).get("durationMs", 0)
        if minimum or task.get("finishOnFrameCue"):
            probe = json.loads(receipt.read_bytes())["output"]["probe"]
            stream = next(row for row in probe["streams"] if row["codec_type"] == "video")
            if float(stream["duration"]) * 1000 + .001 < minimum:
                raise ValueError("The normalized recording is shorter than the planned edit duration")
            if task.get("finishOnFrameCue"):
                from preview_capture_edit import verify_final_hold
                verify_final_hold(output, task, stream, timing, app["fps"])
        timing["trial"] = trial
        _check_inputs(core.paths.project, task)
        return timing

    if retry_of:
        earlier = core._read("attempts", retry_of, "started")
        run_id = earlier["run_id"]
        if earlier["stage"] != "capture-video" or core._run(run_id)["target"] != target:
            raise ValueError("Retry requires the same capture task and input fingerprint")
        try:
            outcome = core._read("attempts", retry_of, "outcome")
        except FileNotFoundError:
            raise ValueError("Finish or recover the current recording attempt before retrying") from None
        if outcome["status"] not in ("failed", "cancelled", "interrupted"):
            raise ValueError("Retry requires an unsuccessful recording attempt")
    else:
        run_id = core.start_run(target, source_hashes=task["sourceInputs"])["id"]
    result = record(core, run_id, app["bundleId"], window, limit, app["width"], app["height"], app["fps"],
                    f"takes/{task['shot']}.mov", owner, runner=run, retry_of=retry_of)
    return {**result, "captureFingerprint": task["fingerprint"], "shot": task["shot"],
            "next": "Review the recorded frames and bind the shot with capture-take"}


def materialize_with_evidence(core, plan, task, artifact_id):
    """Copy an eligible capture without replacing bytes and retain its receipt binding."""
    from safe_staging import staged_file
    artifact = core.verify_artifact(artifact_id)
    run = core._run(artifact["run_id"])
    recorded = run["target"]
    requested = _target(plan, task)
    acquired_revision = recorded.get("sourceRevision")
    # An old revision is eligible only when the *verified* recording run used
    # the same acquisition fingerprint and explicit dependency bytes.
    expected_inputs = task["sourceInputs"]
    same_task = bool(acquired_revision) and {**recorded, "sourceRevision": requested["sourceRevision"]} == requested
    if (artifact["role"] != "capture" or artifact["logical_path"] != f"takes/{task['shot']}.mov"
            or not same_task or run["source_hashes"] != expected_inputs
            or (acquired_revision != requested["sourceRevision"] and not expected_inputs)
            or core.source_eligibility_errors(artifact_id)):
        raise ValueError("Select a successful recording from this capture task and input fingerprint")
    _check_inputs(core.paths.project, task)
    if len(artifact["inputs"]) != 1:
        raise ValueError("The task recording is missing its acquisition receipt")
    receipt = core.verify_artifact(artifact["inputs"][0])
    observation = json.loads(core.object_path(receipt["sha256"]).read_bytes())
    recorded_plan = observation.get("plan", {})
    app = plan["application"]
    if (receipt["role"] != "producer-evidence" or receipt["run_id"] != artifact["run_id"]
            or receipt["attempt_id"] != artifact["attempt_id"] or observation.get("kind") != "managed-window-recording"
            or recorded_plan.get("adapter") != "ScreenCaptureKit" or recorded_plan.get("capture_scope") != "window"
            or recorded_plan.get("bundle_id") != app["bundleId"]
            or any(recorded_plan.get(key) != app[key] for key in ("width", "height", "fps"))
            or observation.get("completion", {}).get("stop_reason") != "requested"
            or observation.get("output", {}).get("sha256") != artifact["sha256"]
            or observation.get("session", {}).get("outcome") != task["outcome"]):
        raise ValueError("The recording receipt does not match the planned outcome")
    if task.get("steps"):
        from recording_session import validate_frame_checks, validate_observations, validate_step_actions
        session = observation["session"]
        if task.get("finishOnFrameCue"):
            if session.get("resultSource") != "frame-cue":
                raise ValueError("The recording is missing its verified frame outcome")
        else:
            validate_observations(task, session.get("observations"),
                                  session["outcomeReceivedMs"] - session["actionReceivedMs"] + 1)
        validate_frame_checks(task, session.get("frameChecks", []))
        if "stepActions" in session:
            validate_step_actions(task, session["stepActions"], session.get("readyUptimeMs"), session.get("stopUptimeMs"),
                                  session.get("frameChecks", []))
    root = core.paths.project
    directory = root / "takes"
    if directory.resolve() != directory:
        raise ValueError("The capture input directory contains a symlink")
    directory.mkdir(exist_ok=True)
    destination = directory / f"capture-{safe_id(artifact_id)}.mov"
    source = core.object_path(artifact["sha256"])
    if not destination.exists():
        with staged_file(directory) as staged:
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, staged.stream)
            if staged.inspect()[0] != artifact["sha256"]:
                raise ValueError("Capture bytes changed during materialization")
            try:
                staged.publish(destination)
            except FileExistsError:
                pass
    relative = destination.relative_to(root).as_posix()
    if digest(preview_take.project_file(root, relative)) != artifact["sha256"]:
        raise ValueError("The project input already exists with different bytes")
    return {"source": relative, "capture": artifact_id, "receipt": receipt["id"],
            "capturedRevision": acquired_revision, "requestedRevision": requested["sourceRevision"],
            "session": observation["session"]}


def materialize(core, plan, task, artifact_id):
    return materialize_with_evidence(core, plan, task, artifact_id)["source"]
