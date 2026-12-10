"""Direct a continuous task draft from verified results and decoded UI changes."""
from fractions import Fraction
import math
from statistics import median
import subprocess

from preview_camera import Camera
import preview_story
import preview_take


GRID_WIDTH, GRID_HEIGHT, TILE = 128, 80, 4


def _activity(before, shown, settled, size, *, include_wide=False):
    columns = GRID_WIDTH // TILE
    changed = [0] * (columns * (GRID_HEIGHT // TILE))
    # A menu can dim the entire window. Compensate for its common luminance shift
    # before looking for the local control that appeared.
    shown_shift = median(b - a for a, b in zip(before, shown))
    settled_shift = median(c - a for a, c in zip(before, settled))
    for index, (a, b, c) in enumerate(zip(before, shown, settled)):
        first, persistent = b - a - shown_shift, c - a - settled_shift
        if abs(first) >= 23 and abs(persistent) >= 18 and first * persistent > 0:
            x, y = index % GRID_WIDTH, index // GRID_WIDTH
            changed[(y // TILE) * columns + x // TILE] += 1
    cells = {(index % columns, index // columns) for index, count in enumerate(changed) if count >= 3}
    largest = []
    while cells:
        queue = [min(cells)]
        cells.remove(queue[0])
        for x, y in queue:
            for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if neighbor in cells:
                    cells.remove(neighbor)
                    queue.append(neighbor)
        if len(queue) > len(largest):
            largest = queue
    if len(largest) < 4:
        if include_wide and abs(shown_shift) >= 18 and abs(settled_shift) >= 15 and shown_shift * settled_shift > 0:
            return [0, 0, *size]
        return None
    x1, y1 = min(x for x, _ in largest), min(y for _, y in largest)
    x2, y2 = max(x for x, _ in largest) + 1, max(y for _, y in largest) + 1
    width, height = size
    left, top = x1 * TILE * width // GRID_WIDTH, y1 * TILE * height // GRID_HEIGHT
    right = math.ceil(x2 * TILE * width / GRID_WIDTH)
    bottom = math.ceil(y2 * TILE * height / GRID_HEIGHT)
    return [left, top, right - left, bottom - top]


def changes(path, count, fps, size, tools):
    """Sample original frame indices and report persistent changes larger than a pointer."""
    stride = max(1, round(fps / 10))
    sample_size = GRID_WIDTH * GRID_HEIGHT
    command = [tools.paths["ffmpeg"], "-v", "error", "-nostdin", "-xerror", "-protocol_whitelist", "file",
               "-noautorotate", "-f", preview_take.demuxer(path), "-i", str(path), "-an", "-fps_mode", "passthrough",
               "-vf", f"select=not(mod(n\\,{stride})),scale={GRID_WIDTH}:{GRID_HEIGHT}:flags=area,format=gray",
               "-f", "rawvideo", "-"]
    try:
        result = subprocess.run(command, capture_output=True, timeout=75)
    except subprocess.TimeoutExpired:
        raise ValueError("Timed out scanning the recording for visible UI changes") from None
    if result.returncode or len(result.stdout) != math.ceil(count / stride) * sample_size:
        raise ValueError("Could not scan the complete recording for visible UI changes")
    pixels = memoryview(result.stdout)
    samples = [pixels[i:i + sample_size] for i in range(0, len(pixels), sample_size)]
    found = []
    for index in range(1, len(samples) - 1):
        region = _activity(samples[index - 1], samples[index], samples[index + 1], size, include_wide=True)
        if region is not None:
            found.append({"fromSourceMs": (index - 1) * stride * 1000 // fps,
                          "throughSourceMs": (index + 1) * stride * 1000 // fps, "region": region})
    return found


def bounds(regions):
    left, top = min(r[0] for r in regions), min(r[1] for r in regions)
    right, bottom = max(r[0] + r[2] for r in regions), max(r[1] + r[3] for r in regions)
    return [left, top, right - left, bottom - top]


def _near(left, right, source):
    area = bounds([left, right])
    return area[2] <= source[0] * .72 and area[3] <= source[1] * .67


def _approaches(steps, results, holds, activity, size):
    earlier = 0
    observed = []
    for step, (start, _), hold in zip(steps, results, holds):
        target = bounds([cue["region"] for cue in step["frameCues"]])
        # Only use changes that precede this result, after the preceding proof was read.
        window = [item for item in activity if earlier <= item["fromSourceMs"] and item["throughSourceMs"] < start]
        candidates = [item for item in window if _near(item["region"], target, size)]
        first = candidates[0] if candidates else None
        lead = None
        if first:
            # A broad transition may introduce a compact control. It can anchor
            # timing only when a nearby local change supplies the subject.
            lead = next((item for item in window if item["region"] == [0, 0, *size]
                         and 0 < first["fromSourceMs"] - item["fromSourceMs"] <= 2000), None)
        observed.append((first, candidates[-1] if candidates else None, lead))
        earlier = start + hold
    return observed


def action_windows(steps, results, holds, activity, take):
    """Use a marked dispatch or a preceding local visual transition as action evidence."""
    size = take["width"], take["height"]
    observations = _approaches(steps, results, holds, activity, size)
    actions = []
    for step, (result, _), (local, _, lead) in zip(steps, results, observations):
        evidence = step.get("actionEvidence")
        if evidence is None and local is not None:
            onset = lead or local
            evidence = {"method": "decoded-transition", "sourceStartMs": onset["fromSourceMs"],
                        "sourceEndMs": local["throughSourceMs"], "region": local["region"]}
        if evidence is None:
            raise ValueError(f"{step['id']}: no verified action before the result. Mark the action in the source "
                             "or record that step again with its setup and visible result.")
        try:
            preview_story.action_interval(evidence, take, result)
        except ValueError as error:
            raise ValueError(f"{step['id']}: {error}") from None
        actions.append(evidence)
    return actions, observations


def _cuts(steps, results, holds, actions, source_duration, duration, fps):
    # Keep the verified ending at its original duration and choose context backwards from it.
    origin = max(0, results[-1][0] + holds[-1] - duration)
    if origin + duration > source_duration:
        raise ValueError("The recording has too little footage before the final result for a frame-directed draft")
    # Integer milliseconds on the output frame grid keep the source slices contiguous.
    grid = 1000 // math.gcd(1000, fps)
    starts = [0]
    for index in range(1, len(steps)):
        prior_proof = results[index - 1][0] + holds[index - 1] - origin
        current = results[index][0] - origin
        lead = actions[index]["sourceStartMs"] - origin
        wanted = min(lead - 180, current - grid)
        starts.append(math.ceil(max(prior_proof, wanted) / grid) * grid)
    shots = []
    for index, (start, end, step) in enumerate(zip(starts, [*starts[1:], duration], steps)):
        lead = results[index][0] - origin - start
        if start + origin > actions[index]["sourceStartMs"]:
            label = "an observed opening action" if index == 0 else "the recorded action after the previous hold"
            raise ValueError(f"{step['id']}: the target duration would remove {label}. "
                             "Record the task with shorter gaps or choose a longer preview.")
        if end <= start or lead < math.ceil(1000 / fps):
            raise ValueError(f"{step['id']}: the observed results leave no safe cut before this action")
        shots.append({"step": step["id"], "durationMs": end - start, "leadMs": lead, "coverage": step["action"]})
    return origin, shots


def _pose(region, output, mapping, source, limit=2.04):
    x, y, width, height = region
    zoom = min(limit, output[0] * .86 / (width * mapping["width"] / source[0]),
               output[1] * .84 / (height * mapping["height"] / source[1]))
    return {"center": [x + width // 2, y + height // 2], "zoom": max(1, round(zoom, 3))}


def _retains_regions(camera, canvas, beats, tick):
    for beat in beats:
        result = beat["outputResultMs"]
        spans = [(result, result + beat["requiredHoldMs"], beat["region"])]
        if "region" in beat["actionEvidence"]:
            start, end = beat["actionOutputMs"]
            spans.append((start, max(start + 1, end), beat["actionEvidence"]["region"]))
        for start, end, region in spans:
            for frame in range(math.floor(start / tick), math.ceil(end / tick)):
                if not preview_story.contains(canvas, camera.project(region, camera.view(frame * tick))):
                    return False
    return True


def _camera(beats, source, output, duration, fps):
    mapping = preview_story.geometry(*source, *output, "pad")
    overview = {"atMs": 0, "center": [source[0] // 2, source[1] // 2], "zoom": 1}
    groups = []
    for beat in beats:
        if groups:
            previous = groups[-1][-1]["region"]
            region = beat["region"]
            shares_column = max(previous[0], region[0]) < min(previous[0] + previous[2], region[0] + region[2])
            union = bounds([item["focusRegion"] for item in groups[-1]] + [beat["focusRegion"]])
            if shares_column and _pose(union, output, mapping, source)["zoom"] >= 1.35:
                groups[-1].append(beat)
                continue
        groups.append([beat])
    keyframes = [overview]

    def move(beat, target, start, end):
        if end - start < 250:
            return
        if keyframes[-1]["atMs"] < start:
            keyframes.append({**keyframes[-1], "atMs": start})
        keyframes.append({**target, "atMs": end})
        beat.setdefault("moves", []).append({"startMs": start, "endMs": end, **target})

    last_hold_end = 0
    for group in groups:
        item = group[0]
        target = _pose(bounds([beat["focusRegion"] for beat in group]), output, mapping, source,
                       limit=1.68 if last_hold_end == 0 else 2.04)
        at = min(item["outputResultMs"] - 120, max(last_hold_end + 280, item["approachOutputMs"] + 160))
        start = max(last_hold_end, at - 690, 170 if last_hold_end == 0 else 0)
        move(item, target, start, at)
        detail = item.get("detailOutputMs")
        if detail is not None and item["requiredHoldMs"] >= 1000:
            regions = [beat["region"] for beat in group] + [item["detailChange"]["region"]]
            closer = _pose(bounds(regions), output, mapping, source)
            end = item["outputResultMs"] - 90
            if closer["zoom"] >= target["zoom"] + .12:
                move(item, closer, max(at + 550, detail - 420, end - 780), end)
        for beat in group:
            beat["group"] = item["step"]
        last = group[-1]
        last_hold_end = last["outputResultMs"] + last["requiredHoldMs"]

    if len(keyframes) <= 16:
        camera = Camera(keyframes, source, output, mapping, duration)
        tick = Fraction(1000, fps)
        canvas = [0, 0, *output]
        if _retains_regions(camera, canvas, beats, tick):
            return keyframes
    for beat in beats:
        beat.pop("moves", None)
        beat["group"] = beats[0]["step"]
    return [overview]


def direct(request, steps, results, holds, activity, take, entry):
    """Return a replayable plan and the source evidence for each decision."""
    size = take["width"], take["height"]
    fps = entry["config"].get("fps", 30)
    duration = request["durationMs"]
    actions, observations = action_windows(steps, results, holds, activity, take)
    origin, shots = _cuts(steps, results, holds, actions, take["durationMs"], duration, fps)
    beats = []
    for step, (start, end), hold, action, (observation, detail, lead) in zip(steps, results, holds, actions, observations):
        regions = [cue["region"] for cue in step["frameCues"]]
        target = bounds(regions)
        focus = bounds([target, action["region"]]) if "region" in action else target
        approach = action["sourceStartMs"]
        beats.append({"step": step["id"], "visibleResult": step["visibleResult"], "region": target,
                      "focusRegion": focus, "observedChange": observation, "actionEvidence": action,
                      "actionOutputMs": [approach - origin, action["sourceEndMs"] - origin],
                      "sourceResultMs": [start, end],
                      "outputResultMs": start - origin, "approachOutputMs": max(0, approach - origin),
                      "requiredHoldMs": hold})
        if lead is not None:
            beats[-1]["sceneChange"] = lead
        if detail is not None and detail["fromSourceMs"] - approach >= 900 and start - detail["fromSourceMs"] <= 850:
            beats[-1].update(detailChange=detail, detailOutputMs=detail["fromSourceMs"] - origin)
    camera = _camera(beats, size, (entry["width"], entry["height"]), duration, fps)
    return {"durationMs": duration, "continuous": True, "shots": shots, "camera": camera}, {
        "schemaVersion": 1, "brief": request["brief"], "sourceSha256": take["sha256"],
        "sourceWindowMs": [origin, origin + duration], "beats": beats, "wideFallback": len(camera) == 1,
    }
