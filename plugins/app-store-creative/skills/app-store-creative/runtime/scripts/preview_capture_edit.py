"""Assemble editable shots from the verified pixels of a managed task recording."""
from copy import deepcopy
from fractions import Fraction
from itertools import groupby
import math
from statistics import median
import subprocess
import tempfile
import threading

from media_tool_identity import MediaTools
from preview_camera import Camera
import capture_frame_cues
import preview_capture
import preview_story
import preview_take
from record_primitives import digest


def _match_frames(path, cue, count, tools):
    x, y, width, height = cue["region"]
    frame_size = width * height * 4
    before, after = (capture_frame_cues._signature(cue[name]) for name in ("before", "after"))
    separation = sum(abs(a - b) for a, b in zip(before, after))
    # Normalized H.264 can shift the luminance samples. Keep the relative
    # separation used by the live matcher when allowing this render offset.
    tolerance = max(2 * len(before), 3 * separation // 5)
    command = [tools.paths["ffmpeg"], "-v", "error", "-nostdin", "-xerror", "-protocol_whitelist", "file",
               "-noautorotate", "-f", preview_take.demuxer(path), "-i", str(path), "-an", "-fps_mode", "passthrough",
               "-vf", f"crop={width}:{height}:{x}:{y}:exact=1", "-frames:v", str(count), "-pix_fmt", "bgra",
               "-f", "rawvideo", "-"]
    with tempfile.TemporaryFile() as diagnostics, subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=diagnostics) as process:
        watchdog = threading.Timer(75, process.kill)
        watchdog.start()
        try:
            matches = []
            for _ in range(count):
                data = process.stdout.read(frame_size)
                if len(data) != frame_size:
                    raise ValueError("Could not decode the complete capture for frame review")
                pixels = capture_frame_cues.luminance(data, width, height)
                a = sum(abs(i - j) for i, j in zip(pixels, before))
                b = sum(abs(i - j) for i, j in zip(pixels, after))
                matches.append((a <= tolerance and b - a >= separation // 2,
                                b <= tolerance and a - b >= separation // 2))
            if process.wait(timeout=5):
                raise ValueError("The capture decoder did not finish frame review")
        finally:
            watchdog.cancel()
            if process.poll() is None:
                process.kill()
    return matches


def _visible_intervals(matches, holds, source_fps, steps=None, *, after_ms=None):
    intervals = []
    cursor = 0
    tick = Fraction(1000, source_fps)
    for index, (states, hold) in enumerate(zip(matches, holds)):
        saw_before = False
        found = None
        for state, frames in groupby(enumerate(states[cursor:], cursor), key=lambda item: item[1]):
            indexes = [index for index, _ in frames]
            if state[0]:
                saw_before = True
            start = math.ceil(indexes[0] * tick)
            if (saw_before and state[1] and (after_ms is None or start >= after_ms[index])
                    and math.floor((indexes[-1] + 1) * tick) - start >= hold):
                found = indexes[0], indexes[-1] + 1
                break
        if found is None:
            label = steps[index]["id"] if steps is not None else "A required checkpoint"
            raise ValueError(f"{label} has no complete readable hold in the decoded recording")
        intervals.append(found)
        cursor = found[0] + 1
    return intervals


def verify_final_hold(path, task, stream, evidence, fps):
    cues = task["steps"][-1]["frameCues"]
    count = int(stream["nb_frames"])
    tick = Fraction(1000, fps)
    # The native start notification and the normalized frame grid can differ
    # by a few frame intervals. Keep the check near the actual final cue.
    onset = evidence["frameChecks"][-1]["displayUptimeMs"] - evidence["nativeStartedUptimeMs"]
    tolerance = max(100, math.ceil(3 * tick))
    tools = MediaTools(("ffmpeg",))
    matches = [_match_frames(path, cue, count, tools) for cue in cues]
    states = [tuple(all(state[k] for state in frame) for k in (0, 1)) for frame in zip(*matches)]
    try:
        (first, _), = _visible_intervals(
            [states], [task["holdMs"]], fps, task["steps"][-1:], after_ms=[max(0, onset - tolerance)],
        )
    except ValueError:
        raise ValueError("The final result did not remain visible for its configured hold in the recording") from None
    if first * tick > onset + tolerance:
        raise ValueError("The final result did not remain visible for its configured hold in the recording")
    tools.verify()


def _planned_trims(edit_plan, results, holds, duration, actions=None):
    length_ms = edit_plan["durationMs"]
    if duration < length_ms:
        raise ValueError(f"The recording provides {duration} ms of the {edit_plan['durationMs']} ms planned. "
                         "Record the missing task actions and results before assembling the draft.")
    continuous = edit_plan.get("continuous", False)
    earliest, latest = 0, duration - length_ms
    trims = []
    end = 0
    for index, (cut, (result_start, _), hold) in enumerate(zip(edit_plan["shots"], results, holds)):
        length = cut["durationMs"]
        first = result_start + hold - length
        last = min(duration - length, result_start - cut["leadMs"])
        if actions is not None:
            last = min(last, actions[index]["sourceStartMs"])
        if continuous:
            # Each cut constrains the same source origin, relative to its output time.
            earliest, latest = max(earliest, first - end), min(latest, last - end)
            start, fits = end, earliest <= latest
        else:
            start = max(end, first)
            fits = start <= last
        if not fits:
            if continuous:
                raise ValueError(f"{cut['step']}: continuous footage cannot preserve the planned lead and result hold. "
                                 f"Record coverage again: {cut['coverage']}")
            raise ValueError(f"{cut['step']}: the recording cannot fit {length} ms around this result "
                             f"with {cut['leadMs']} ms of preceding context and a {hold} ms hold. "
                             f"Record coverage again: {cut['coverage']}")
        end = start + length
        trims.append((start, end))
    if continuous:
        return [(start + earliest, end + earliest) for start, end in trims]
    return trims


def _bounds(regions):
    left = min(rect[0] for rect in regions)
    top = min(rect[1] for rect in regions)
    right = max(rect[0] + rect[2] for rect in regions)
    bottom = max(rect[1] + rect[3] for rect in regions)
    return [left, top, right - left, bottom - top]


def _emphasis(region, source):
    x, y, width, height = region
    if width >= source[0] / 5:
        # Keep long text readable when the witness covers only part of a paragraph.
        return [max(0, x - 12), y, 5, height]
    left, top = max(0, x - 10), max(0, y - 8)
    return [left, top, min(source[0], x + width + 10) - left, min(source[1], y + height + 8) - top]


def _group_emphasis(regions):
    rows = sorted(regions, key=lambda region: region[1])
    common_column = max(r[0] for r in rows) < min(r[0] + r[2] for r in rows)
    if common_column and all(b[1] - a[1] - a[3] <= max(a[3], b[3]) for a, b in zip(rows, rows[1:])):
        return [_bounds(rows)]
    return regions


def _aim(source, output, region, limit):
    mapping = preview_story.geometry(*source, *output, "pad")
    x, y, width, height = region
    center = [x + width // 2, y + height // 2]
    zoom = max(1, min(limit, output[0] * .83 / (width * mapping["width"] / source[0]),
                      output[1] * .79 / (height * mapping["height"] / source[1])))
    return center, round(zoom, 3)


def _camera(source, output, region, opening, duration, *, checkpoint=None):
    center, zoom = _aim(source, output, region, 1.93 if opening else 2.12)
    initial = 1 if opening else max(1, zoom - .14)
    poses = [{"atMs": 0, "center": center, "zoom": round(initial, 3)}]
    if opening and duration > 230:
        poses.append({"atMs": 230, "center": center, "zoom": 1})
    end = min(940 if opening else 680, duration - 1)
    if end > poses[-1]["atMs"]:
        poses.append({"atMs": end, "center": center, "zoom": zoom})
    if checkpoint:
        result_region, result_at, hold = checkpoint
        focus, closer = _aim(source, output, result_region, 2.12)
        push = max(result_at, poses[-1]["atMs"])
        # Keep the whole verified result visible during the push and leave
        # at least a second for reading at the settled magnification.
        if closer >= zoom + .08 and result_at + hold - push >= 1400:
            if push > poses[-1]["atMs"]:
                poses.append({"atMs": push, "center": center, "zoom": zoom})
            poses.append({"atMs": push + 400, "center": focus, "zoom": closer})
    return poses


def _caption(text, binding, source, output, duration, fps, *, result_hold=None, window=None):
    mapping = preview_story.geometry(*source, *output, "pad")
    camera = Camera(binding["camera"], source, output, mapping, duration, timeline=binding.get("cameraTimeline"))
    start = binding["trim"]["startMs"]
    result = binding["result"]
    protection = [result, *binding["protect"]]
    if window:
        begin, end = preview_story.interval(window, math.floor(duration))
    else:
        end = min(math.floor(duration), 3500 if result_hold is None else result["startMs"] - start + result_hold)
        begin = max(0, end - 3500)
    tick = Fraction(1000, fps)
    protected = []
    for frame in range(math.floor(begin / tick), math.ceil(end / tick)):
        at = frame * tick
        view = camera.view(at)
        protected.extend(camera.project(item["region"], view) for item in protection
                         if result_hold is None or preview_story.overlap((start + at, start + at + tick),
                                                                         (item["startMs"], item["endMs"])))
    for position, align in (("top", "left"), ("top", "right"), ("bottom", "left"), ("bottom", "right"),
                            ("top", "center"), ("bottom", "center")):
        caption = {"id": "context", "text": text, "startMs": begin, "endMs": end, "position": position,
                   "style": "compact", "align": align}
        box = preview_story.caption_box(caption, *output)["region"]
        if all(not preview_story.intersects(box, region) for region in protected):
            return [caption]
    raise ValueError(f"{binding['id']}: the caption has no clear slot beside protected UI")


def _result_times(intervals, tick, duration):
    return [(math.ceil(first * tick), min(duration, math.floor(last * tick))) for first, last in intervals]


def _reviewed_action_marks(steps, source_sha256, marks):
    reviewed = {}
    if marks is not None:
        preview_story.record(marks, ("schemaVersion", "sourceSha256", "steps"), label="action marks")
        if type(marks["schemaVersion"]) is not int or marks["schemaVersion"] != 1:
            raise ValueError("Unsupported action marks schema version")
        if marks["sourceSha256"] != source_sha256:
            raise ValueError("Action marks must match the verified recording hash")
        reviewed = marks["steps"]
        if not isinstance(reviewed, dict) or reviewed.keys() - {step["id"] for step in steps}:
            raise ValueError("Action marks must name steps in the recording task")
    for mark in reviewed.values():
        preview_story.record(mark, ("sourceStartMs", "sourceEndMs"), ("region",), "action mark")
        preview_story.integer(mark["sourceEndMs"], "action mark end")
    return reviewed


def _action_steps(steps, results, take, session, fps, marks):
    """Calibrate host dispatches against decoded results, or use verified source marks."""
    reviewed = _reviewed_action_marks(steps, take["sha256"], marks)
    timestamps = {item["step"]: item["dispatchedUptimeMs"] for item in session.get("stepActions", [])}
    checks = {item["step"]: item["displayUptimeMs"] for item in session.get("frameChecks", [])}
    offsets = [checks[step["id"]] - start for step, (start, _) in zip(steps, results) if step["id"] in checks]
    clock = {"status": "unverified", "anchors": len(offsets)}
    uncertainty = 0
    if timestamps and len(offsets) >= 2:
        spread = max(offsets) - min(offsets)
        if spread <= 50:
            uncertainty = math.ceil(1000 / fps + spread / 2 + 2)
            clock.update(status="aligned", residualMs=spread, uncertaintyMs=uncertainty)
        else:
            clock.update(residualMs=spread, diagnostic="Action clock drift exceeds 50 ms. Review the source frames.")

    annotated = []
    for step, (result, _) in zip(steps, results):
        name = step["id"]
        if name in reviewed:
            evidence = {"method": "frame-review", **reviewed[name]}
            preview_story.action_interval(evidence, take, result)
        else:
            evidence = None
            if uncertainty and name in timestamps:
                source_ms = round(timestamps[name] - median(offsets))
                a, b = source_ms - uncertainty, source_ms + uncertainty
                if 0 <= a < result and b <= result:
                    evidence = {"method": "aligned-input", "sourceStartMs": a, "sourceEndMs": b}
        annotated.append({**step, "actionEvidence": evidence} if evidence else step)
    return annotated, clock


def _assemble(plan, task, take, take_id, steps, matches, intervals, source_fps, entry, captions, *,
              direction=None, actions=None):
    fps = entry["config"].get("fps", 30)
    length = entry["config"]["duration"]
    total_frames = round(length * fps)
    output_tick = Fraction(1000, fps)
    source_tick = Fraction(1000, source_fps)
    output, source = (entry["width"], entry["height"]), (take["width"], take["height"])
    holds = [preview_capture.result_hold_ms(task, i) for i in range(len(steps))]
    results = _result_times(intervals, source_tick, take["durationMs"])
    if actions is None:
        actions = ([beat["actionEvidence"] for beat in direction["beats"]] if direction else
                   [step.get("actionEvidence") for step in steps])
    for step, action, (result_start, _) in zip(steps, actions, results):
        if action is None:
            raise ValueError(f"{step['id']}: mark the recorded action before assembling this shot")
        preview_story.action_interval(action, take, result_start)
    edit_plan = task.get("editPlan")
    trims = _planned_trims(edit_plan, results, holds, take["durationMs"], actions) if edit_plan else None
    shared_camera = edit_plan.get("camera") if edit_plan else None
    intents, bindings, motion_frames = [], [], []
    for index, (step, (first, _)) in enumerate(zip(steps, intervals)):
        hold = holds[index]
        action = actions[index]
        result_start, result_end = results[index]
        if direction is not None:
            result_end = result_start + hold
        if trims:
            start, end = trims[index]
        else:
            # Leave real transition context around the move into the visible state.
            start = max(0 if index == 0 else bindings[-1]["trim"]["endMs"],
                        min(action["sourceStartMs"] - 180,
                            math.floor(first * source_tick - (410 if index == 0 else 690))))
            end = min(result_end, result_start + hold + math.ceil(output_tick * 2))
            if index + 1 < len(steps):
                end = min(end, math.floor((intervals[index + 1][0] - 1) * source_tick))
        if start > action["sourceStartMs"] or end <= result_start:
            raise ValueError(f"{step['id']}: could not retain the recorded action and the readable result")
        regions = [cue["region"] for cue in step["frameCues"]]
        context = []
        anchor = _bounds(regions)
        neighbors = ((index - 1, 1), (index + 1, 0)) if direction is None else ()
        for neighbor, state_index in neighbors:
            if not 0 <= neighbor < len(steps):
                continue
            # Keep the preceding result and the next action target when the
            # recorded frames show them beside this result during its hold.
            for cue, states in zip(steps[neighbor]["frameCues"], matches[neighbor]):
                bounds = cue["region"]
                same_column = max(anchor[0], bounds[0]) < min(anchor[0] + anchor[2], bounds[0] + bounds[2])
                observations = states[first:math.ceil(end / source_tick)]
                # A few animation frames may differ. These neighboring regions
                # affect framing only; the current result still needs its full hold.
                if same_column and observations and sum(state[state_index] for state in observations) >= math.ceil(.8 * len(observations)):
                    context.append(bounds)
        protected = [*regions, *context]
        bound = _bounds(protected)
        planned_context = edit_plan["shots"][index].get("contextRegions", []) if edit_plan else []
        highlights = _group_emphasis(regions) if shared_camera else regions
        highlight_end = min(result_end, result_start + hold) if shared_camera else result_end
        name = step["id"]
        intent = {"id": name, "scene": task["intent"]["scene"], "purpose": task["intent"]["purpose"],
                  "startState": steps[index - 1]["visibleResult"] if index else task["intent"]["startState"],
                  "action": step["action"], "result": step["visibleResult"], "holdMs": hold}
        intent = task.get("declaredIntents", {}).get(name, intent)
        binding = {"id": name, "take": take_id, "actionMs": action["sourceStartMs"], "actionEvidence": action,
                   "trim": {"startMs": start, "endMs": end},
                   "result": {"startMs": result_start, "endMs": result_end, "method": "frame-review",
                              "region": bound},
                   "protect": [{"startMs": result_start, "endMs": result_end, "region": region}
                               for region in protected if region != bound] + [
                                   {"startMs": start, "endMs": result_start, "region": region} for region in planned_context],
                   "highlights": [{"startMs": result_start, "endMs": highlight_end,
                                   "region": _emphasis(region, source),
                                   "style": "success" if index == len(steps) - 1 else "accent"} for region in highlights]}
        if hold != intent["holdMs"]:
            binding["holdMs"] = hold
        if direction is not None:
            direction["beats"][index]["highlights"] = binding["highlights"]
        motion_frames.append(preview_story._shot_bounds(binding, intent, take, fps)[1])
        intents.append(intent)
        bindings.append(binding)
    spare = total_frames - sum(motion_frames)
    if edit_plan and spare:
        raise ValueError("The planned trims do not match the requested frame budget")
    if spare < 0:
        raise ValueError("The verified task needs a longer App Preview to preserve every result hold")
    weights = [1 + 3 * (len(step["frameCues"]) - 1) + (index == len(steps) - 1)
               for index, step in enumerate(steps)]
    remaining_weight, remaining = sum(weights), spare
    start_ms = 0
    for index, (binding, frames, weight) in enumerate(zip(bindings, motion_frames, weights)):
        extension = round(remaining * weight / remaining_weight)
        remaining, remaining_weight = remaining - extension, remaining_weight - weight
        if extension:
            binding["resultStillFrames"] = extension
        duration = (frames + extension) * output_tick
        planned = edit_plan["shots"][index] if edit_plan else {}
        if shared_camera:
            binding["camera"] = shared_camera
            binding["cameraTimeline"] = {"startMs": start_ms, "durationMs": edit_plan["durationMs"]}
            start_ms += planned["durationMs"]
        else:
            planned_context = planned.get("contextRegions", [])
            result = binding["result"]
            action_region = binding["actionEvidence"].get("region", result["region"])
            frame = _bounds([result["region"], action_region, *planned_context])
            checkpoint = (result["region"], result["startMs"] - binding["trim"]["startMs"], holds[index])
            binding["camera"] = _camera(source, output, frame, not index, math.floor(duration),
                                        checkpoint=checkpoint if planned_context else None)
        if binding["id"] in captions:
            binding["captions"] = _caption(captions[binding["id"]], binding, source, output, duration, fps,
                                           result_hold=holds[index] if edit_plan else None, window=planned.get("captionWindow"))
    last = bindings[-1]
    poster = min(last["result"]["startMs"] + 300, last["trim"]["endMs"] - math.ceil(output_tick * 2))
    return {"schemaVersion": 1, "id": plan["story"], "benefit": task["intent"]["purpose"], "shots": intents,
            "takes": {take_id: take}, "variants": {plan["variant"]: {"shots": bindings,
                "poster": {"shot": last["id"], "sourceMs": poster}}}}


def assemble(core, spec, shot, artifact, captions=None, duration=None, *, action_marks=None):
    entry, plan = preview_capture.resolve(core, preview_capture.specification(core.paths.project, spec))
    task = preview_capture.task_for(plan, shot)
    steps = task.get("steps", [])
    if not steps or any("frameCues" not in step for step in steps):
        raise ValueError("Draft assembly needs decoded-frame cues for every step in the recording")
    if captions is None:
        captions = {}
    if not isinstance(captions, dict) or captions.keys() - {step["id"] for step in steps}:
        raise ValueError("Captions must name steps in this capture task")
    for caption in captions.values():
        preview_story.text(caption, "capture draft caption", 100)
    entry = deepcopy(entry)
    edit_plan = task.get("editPlan")
    if edit_plan:
        planned_duration = edit_plan["durationMs"] / 1000
        if duration is not None and duration != planned_duration:
            raise ValueError("Change the capture edit plan before rendering a different duration")
        duration = planned_duration
    entry["config"]["duration"] = entry["config"].get("duration", 15) if duration is None else duration
    length, fps = entry["config"]["duration"], entry["config"].get("fps", 30)
    if (type(length) not in (int, float) or not 15 <= length <= 30 or
            type(fps) is not int or not 1 <= fps <= 30 or abs(round(length * fps) - length * fps) > 0.000001):
        raise ValueError("Choose a 15–30 second App Preview duration on the output frame grid")
    evidence = preview_capture.materialize_with_evidence(core, plan, task, artifact)
    path = preview_take.project_file(core.paths.project, evidence["source"])
    registered = core.verify_artifact(artifact)
    tools = MediaTools()
    probe, facts = preview_take.media_probe(path, tools)
    stream = next(row for row in probe["streams"] if row["codec_type"] == "video")
    source_fps = plan["application"]["fps"]
    count = int(stream.get("nb_frames", 0))
    if count <= 0 or Fraction(stream["avg_frame_rate"]) != source_fps:
        raise ValueError("Frame-led draft assembly requires the normalized capture frame rate")
    dimensions = facts["width"], facts["height"]
    if dimensions != (plan["application"]["width"], plan["application"]["height"]):
        raise ValueError("Normalized capture geometry differs from its planned cues")
    region_matches = [[_match_frames(path, cue, count, tools) for cue in step["frameCues"]] for step in steps]
    step_matches = [[tuple(all(state[k] for state in frame) for k in (0, 1)) for frame in zip(*matches)]
                    for matches in region_matches]
    holds = [preview_capture.result_hold_ms(task, i) for i in range(len(steps))]
    reviewed = _reviewed_action_marks(steps, registered["sha256"], action_marks)
    after_ms = [reviewed.get(step["id"], {}).get("sourceEndMs", 0) for step in steps]
    intervals = _visible_intervals(step_matches, holds, source_fps, steps, after_ms=after_ms)
    take = {"source": evidence["source"], "sha256": registered["sha256"], **facts, "locale": entry["locale"],
            "target": entry["target"], "revision": evidence["capturedRevision"], "provenance": "native",
            "captureFingerprint": task["fingerprint"]}
    sensitive = [area for known in core.config["previewStory"]["takes"].values()
                 if known["sha256"] == take["sha256"] for area in known.get("sensitive", [])]
    if sensitive:
        take["sensitive"] = sensitive
    import preview_director
    direction = None
    size = take["width"], take["height"]
    results = _result_times(intervals, Fraction(1000, source_fps), take["durationMs"])
    steps, action_clock = _action_steps(steps, results, take, evidence["session"], source_fps, action_marks)
    auto_direct = edit_plan and edit_plan.get("strategy") == "evidence"
    activities = preview_director.changes(path, count, source_fps, size, tools) if auto_direct else []
    if auto_direct:
        edit_plan, direction = preview_director.direct(edit_plan, steps, results, holds, activities, take, entry)
        task = {**task, "editPlan": edit_plan}
        actions = [beat["actionEvidence"] for beat in direction["beats"]]
    else:
        actions, _ = preview_director.action_windows(steps, results, holds, activities, take)
    if digest(path) != take["sha256"]:
        raise ValueError("Recording changed while reviewing decoded frames")
    tools.verify()
    story = _assemble(plan, task, take, "capture-" + artifact, steps, region_matches, intervals,
                      source_fps, entry, captions, direction=direction, actions=actions)
    compiled = preview_story.compile_variant(story, entry)
    return {"story": story, "entry": entry, "plan": compiled, "capture": artifact, "receipt": evidence["receipt"],
            "actionClock": action_clock, "requestedRevision": evidence["requestedRevision"],
            **({"editPlan": edit_plan} if edit_plan else {}), **({"direction": direction} if direction else {})}
