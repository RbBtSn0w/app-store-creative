"""Plan editable, outcome-led App Preview variants in source and output time."""
import math
from fractions import Fraction
import re
import unicodedata

from preview_camera import Camera
from record_primitives import safe_id


def record(value, required, optional=(), label="record"):
    if not isinstance(value, dict) or set(required) - value.keys() or value.keys() - set(required) - set(optional):
        raise ValueError(f"Invalid {label}; expected {', '.join(required)}")
    return value


def items(value, label, maximum=64):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"{label} must be a list of at most {maximum} items")
    return value


def text(value, label, maximum=400, multiline=False):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum or
            any(unicodedata.category(char) in ("Cc", "Cs") and (char != "\n" or not multiline)
                for char in value)):
        raise ValueError(f"Invalid {label}")
    return value


def integer(value, label, min_value=0, max_value=86_400_000):
    if type(value) is not int or not min_value <= value <= max_value:
        raise ValueError(f"{label} must be an integer between {min_value} and {max_value}")
    return value


def interval(value, duration):
    start = integer(value.get("startMs"), "startMs", max_value=duration)
    end = integer(value.get("endMs"), "endMs", min_value=start + 1, max_value=duration)
    return start, end


def rect(value, width, height):
    if not isinstance(value, list) or len(value) != 4:
        raise ValueError("Region must be [x, y, width, height] in decoded source pixels")
    x, y, w, h = value
    return [integer(x, "x", 0, width - 1), integer(y, "y", 0, height - 1),
            integer(w, "width", 1, width - x), integer(h, "height", 1, height - y)]


def overlap(a, b):
    return a[0] < b[1] and b[0] < a[1]


def intersects(a, b):
    return overlap((a[0], a[0] + a[2]), (b[0], b[0] + b[2])) and overlap(
        (a[1], a[1] + a[3]), (b[1], b[1] + b[3]))


def contains(outer, inner):
    return all(outer[i] <= inner[i] and outer[i] + outer[i + 2] >= inner[i] + inner[i + 2]
               for i in range(2))


def geometry(width, height, out_width, out_height, fit, focus=None):
    # Use the same integer, chroma-aligned geometry in the encoder and the review.
    if fit not in ("pad", "cover"):
        raise ValueError("Fit must be pad or cover")
    scale = (min if fit == "pad" else max)(Fraction(out_width, width), Fraction(out_height, height))
    align = math.floor if fit == "pad" else math.ceil
    scaled_width = max(2, align(scale * width / 2) * 2)
    scaled_height = max(2, align(scale * height / 2) * 2)
    result = {"width": scaled_width, "height": scaled_height,
              "offsetX": (out_width - scaled_width) // 4 * 2,
              "offsetY": (out_height - scaled_height) // 4 * 2, "fit": fit}
    if focus is not None:
        if fit != "cover" or not isinstance(focus, list) or len(focus) != 2:
            raise ValueError("A crop focus requires cover and a source-pixel point [x, y]")
        x = integer(focus[0], "focus x", 0, width - 1)
        y = integer(focus[1], "focus y", 0, height - 1)
        crop_x = min(scaled_width - out_width, max(0, math.floor(Fraction(x * scaled_width, width) - out_width / 2)))
        crop_y = min(scaled_height - out_height, max(0, math.floor(Fraction(y * scaled_height, height) - out_height / 2)))
        result.update(offsetX=-(crop_x // 2 * 2), offsetY=-(crop_y // 2 * 2), focus=focus)
    return result


def project_rect(region, mapping, width, height):
    x, y, w, h = region
    left = math.floor(Fraction(x * mapping["width"], width)) + mapping["offsetX"]
    top = math.floor(Fraction(y * mapping["height"], height)) + mapping["offsetY"]
    right = math.ceil(Fraction((x + w) * mapping["width"], width)) + mapping["offsetX"]
    bottom = math.ceil(Fraction((y + h) * mapping["height"], height)) + mapping["offsetY"]
    return [left, top, right - left, bottom - top]


def caption_box(caption, w, h):
    content = text(caption["text"], "caption", 220, multiline=True)
    lines = content.splitlines()
    if len(lines) > 2 or any(not line.strip() for line in lines):
        raise ValueError("Caption must use one or two readable lines")
    start, end = caption["startMs"], caption["endMs"]
    units = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in content)
    if end - start < max(1000, math.ceil(units * 1000 / 18)):
        raise ValueError("Caption needs more reading time or shorter copy")
    font = math.ceil(max(w * 0.027, h * 0.038))
    height = math.ceil(font * (1 + len(lines) * 1.3) / 2) * 2
    margin = math.ceil(min(w, h) * 0.045 / 2) * 2
    position = caption["position"]
    if position not in ("top", "bottom"):
        raise ValueError("Caption position must be top or bottom")
    style, align = caption.get("style", "banner"), caption.get("align", "center")
    if style not in ("banner", "compact") or align not in ("left", "center", "right"):
        raise ValueError("Caption style or alignment is invalid")
    width = w - 2 * margin
    if style == "compact":
        line_width = max(sum(1 if unicodedata.east_asian_width(c) in "WF" else 0.9 for c in line)
                         for line in lines)
        width = min(width, 2 * math.ceil((line_width * font + 2 * math.ceil(font * 0.65) + 8) / 2))
    x = {"left": margin, "center": (w - width) // 4 * 2, "right": w - margin - width}[align]
    return {"region": [x, margin if position == "top" else h - margin - height,
                       width, height], "fontSize": font}


def validate_take(take):
    record(take, ("source", "sha256", "width", "height", "durationMs", "timeBase", "locale",
                  "target", "provenance", "revision"), ("sensitive", "captureFingerprint", "orientation"), "take")
    source = text(take["source"], "source path")
    if (source.startswith("/") or "\\" in source or ":" in source or
            any(part in ("", ".", "..") for part in source.split("/"))):
        raise ValueError("Take source must be a project-relative path with no aliases")
    if not isinstance(take["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", take["sha256"]):
        raise ValueError("Take requires a SHA-256")
    if "captureFingerprint" in take and (
            not isinstance(take["captureFingerprint"], str) or not re.fullmatch("[0-9a-f]{64}", take["captureFingerprint"])):
        raise ValueError("Invalid capture task fingerprint")
    integer(take["durationMs"], "take durationMs", 1)
    for key in ("width", "height"):
        integer(take[key], key, 2, 8192)
    if "orientation" in take and take["orientation"] != orientation(take["width"], take["height"]):
        raise ValueError("Take orientation differs from its normalized geometry")
    if not isinstance(take["timeBase"], str) or not re.fullmatch(r"[1-9]\d{0,8}/[1-9]\d{0,8}", take["timeBase"]):
        raise ValueError("Take requires a positive source time base")
    for key in ("target", "locale"):
        if take[key] is not None:
            safe_id(take[key])
    if take["provenance"] not in ("import", "capture", "native", "simulator", "fixture"):
        raise ValueError("Unknown take provenance")
    if take["revision"] is not None:
        text(take["revision"], "source revision", 80)
        if not re.fullmatch(r"[0-9A-Za-z_.-]+", take["revision"]):
            raise ValueError("Source revision must be a portable identifier")


def orientation(width, height):
    if width == height:
        return "square"
    return "landscape" if width > height else "portrait"


def validate_story(story):
    record(story, ("schemaVersion", "id", "benefit", "shots", "takes", "variants"),
           ("references",), "previewStory")
    if type(story["schemaVersion"]) is not int or story["schemaVersion"] != 1:
        raise ValueError("Unsupported previewStory schemaVersion")
    safe_id(story["id"])
    text(story["benefit"], "viewer benefit")
    for reference in items(story.get("references", []), "story references"):
        text(reference, "story reference")
    intents = {}
    for shot in items(story["shots"], "story shots", 24):
        record(shot, ("id", "scene", "purpose", "startState", "action", "result", "holdMs"),
               label="shot intent")
        identity = safe_id(shot["id"])
        safe_id(shot["scene"])
        if identity in intents:
            raise ValueError(f"Duplicate story shot {identity}")
        for field in ("purpose", "startState", "action", "result"):
            text(shot[field], field)
        integer(shot["holdMs"], "holdMs", 500, 30000)
        intents[identity] = shot
    if not intents:
        raise ValueError("Define at least one shot with a visible result")
    if not isinstance(story["takes"], dict) or len(story["takes"]) > 100:
        raise ValueError("takes must map up to 100 stable IDs to recording metadata")
    for identity, take in story["takes"].items():
        safe_id(identity)
        validate_take(take)
    if not isinstance(story["variants"], dict):
        raise ValueError("variants must map preview entry keys to shot bindings")
    return intents


def action_interval(evidence, take, result_start):
    record(evidence, ("method", "sourceStartMs", "sourceEndMs"), ("region",), "action evidence")
    if evidence["method"] not in ("aligned-input", "decoded-transition", "frame-review"):
        raise ValueError("Use an aligned input, visible transition or reviewed frame for the action")
    start = integer(evidence["sourceStartMs"], "action source start", max_value=result_start - 1)
    end = integer(evidence["sourceEndMs"], "action source end", min_value=start, max_value=result_start)
    if "region" in evidence:
        rect(evidence["region"], take["width"], take["height"])
    return start, end


def _shot_bounds(binding, intent, take, fps):
    duration = take["durationMs"]
    action = integer(binding["actionMs"], "action marker", max_value=duration)
    result = record(binding["result"], ("startMs", "endMs", "region", "method"), label="visible result mark")
    if result["method"] != "frame-review":
        raise ValueError("Mark the visible result from decoded frames before cutting")
    result_start, result_end = interval(result, duration)
    if action >= result_start:
        raise ValueError("Mark an action before the visible result")
    if "actionEvidence" in binding:
        evidence_start, _ = action_interval(binding["actionEvidence"], take, result_start)
        if action != evidence_start:
            raise ValueError("Action marker differs from the start of verified action evidence")
    value = binding.get("speed", 1)
    if (type(value) not in (float, int) or not 0.5 <= value <= 2):
        raise ValueError("Speed must be 0.5–2")
    speed = Fraction(str(value)).limit_denominator(1000)
    step = Fraction(1000, fps) * speed
    hold = integer(binding.get("holdMs", intent["holdMs"]), "holdMs", intent["holdMs"], 30000)
    hold_source = math.ceil(hold * speed)
    if result_end - result_start < hold_source:
        raise ValueError("Visible result ends too early; slow down, mark a longer hold or record a longer take")
    start = max(0, action - 1200)
    end = result_start + hold_source
    if binding.get("trim") is not None:
        trim = record(binding["trim"], ("startMs", "endMs"), label="trim")
        first, last = interval(trim, duration)
        frames = math.floor((last - first) / step)
        if first > action or first + frames * step < end:
            raise ValueError("Trim discards required action context or readable result")
        return first, frames, frames, speed, hold, (result_start, result_end)
    return start, math.ceil((end - start) / step), math.floor(duration / step), speed, hold, (result_start, result_end)


def _source_regions(binding, take, result_range, timeline, canvas, projected, camera, still):
    source_start, source_end, out_start, speed = timeline
    last_source, still_end = still if still else (None, None)
    w, h = take["width"], take["height"]
    result = binding["result"]
    critical = [(result_range, rect(result["region"], w, h), "result")]
    action = binding.get("actionEvidence", {})
    if "region" in action:
        a, b = action["sourceStartMs"], action["sourceEndMs"]
        critical.append(((a, max(a + 1, b)), action["region"], "recorded action"))
    for region in items(binding.get("protect", []), "protected regions"):
        record(region, ("startMs", "endMs", "region"), label="protected region")
        critical.append((interval(region, take["durationMs"]), rect(region["region"], w, h), "protected UI"))
    overlays = []
    masks = []
    source_layers = []
    for key in ("redactions", "highlights"):
        for layer in items(binding.get(key, []), key):
            record(layer, ("startMs", "endMs", "region"), ("style",) if key == "highlights" else (), key)
            style = layer.get("style", "accent")
            if style not in ("accent", "success"):
                raise ValueError("Highlight style must be accent or success")
            span = interval(layer, take["durationMs"])
            bounds = rect(layer["region"], w, h)
            if not overlap(span, (source_start, source_end)):
                continue
            kind = "mask" if key == "redactions" else "highlight"
            appearance = {"style": style} if style == "success" else {}
            if key == "redactions":
                masks.append((span, bounds))
                if any(overlap(span, times) and intersects(bounds, protected)
                       for times, protected, _ in critical):
                    raise ValueError("Privacy redaction covers the result or protected UI; capture with safe fixture data")
            if camera or kind == "mask":
                source_layers.append({"kind": kind, "region": bounds, "startMs": span[0], "endMs": span[1], **appearance})
            if camera:
                continue
            x, y, width, height = projected(bounds)
            x1, y1 = max(0, x), max(0, y)
            x2, y2 = min(canvas[2], x + width), min(canvas[3], y + height)
            if x1 < x2 and y1 < y2:
                layer_end = out_start + float((min(span[1], source_end) - source_start) / speed)
                if still and span[0] <= last_source < span[1]:
                    layer_end = still_end
                overlays.append({"kind": kind,
                                 "region": [x1, y1, x2 - x1, y2 - y1],
                                 "startMs": out_start + float((max(span[0], source_start) - source_start) / speed),
                                 "endMs": layer_end,
                                 **appearance})
    for sensitive in items(take.get("sensitive", []), "sensitive regions"):
        record(sensitive, ("startMs", "endMs", "region"), label="sensitive region")
        start, end = interval(sensitive, take["durationMs"])
        start, end = max(source_start, start), min(source_end, end)
        bounds = rect(sensitive["region"], w, h)
        if start < end and not any(span[0] <= start and end <= span[1] and contains(mask, bounds)
                                   for span, mask in masks):
            raise ValueError("Unmasked sensitive content in the cut; cover the full interval or recapture")
    return critical, overlays, source_layers


def _protected_views(regions, source_start, step, speed, frames, canvas, projected, camera, still_frames=0):
    for (start, end), bounds, name in regions:
        first, last = (start - source_start) / speed, (end - source_start) / speed
        on_still = still_frames and first <= (frames - 1) * step < last
        if camera:
            # Check each output frame whose source interval overlaps a protected state.
            last_frame = frames + still_frames if on_still else min(frames, math.ceil(last / step))
            for frame in range(max(0, math.floor(first / step)), last_frame):
                region = projected(bounds, frame)
                if not contains(canvas, region):
                    raise ValueError(f"Camera removes the {name} at {float(frame * step):.0f} ms; adjust the keyframes")
                yield (frame * step, (frame + 1) * step), region
        else:
            region = projected(bounds)
            if not contains(canvas, region):
                raise ValueError(f"Crop removes the {name}; adjust the focus, choose pad or recapture in the target aspect ratio")
            yield (first, (frames + still_frames) * step if on_still else last), region


def _compose_shot(binding, row, frames, output_frame, run, fps):
    start, _, _, speed, hold, result_range = row
    width, height = run["canvas"][2:]
    take = run["take"]
    step = Fraction(1000, fps)
    length = frames * step * speed
    start = min(start, take["durationMs"] - length)
    end = start + length
    still_frames = binding.get("resultStillFrames", 0)
    if still_frames and not result_range[0] <= end - step * speed < end <= result_range[1]:
        raise ValueError("Extend only a final source frame inside the verified result interval")
    output_start = output_frame * step
    output_end = (output_frame + frames + still_frames) * step
    source_size = take["width"], take["height"]
    mapping = geometry(*source_size, width, height, binding.get("fit", "pad"), binding.get("focus"))
    camera = None
    views = []
    camera_timeline = binding.get("cameraTimeline")
    if "cameraTimeline" in binding and (camera_timeline is None or "camera" not in binding):
        raise ValueError("Camera timeline requires shared keyframes")
    if "camera" in binding:
        camera = Camera(binding["camera"], source_size, (width, height), mapping, (frames + still_frames) * step,
                        timeline=camera_timeline)
        if camera_timeline is not None and camera.start_ms != output_start:
            raise ValueError("Shot offset changed; retime its shared camera timeline")
        views = [camera.view(frame * step) for frame in range(frames + still_frames)]

    def projected(bounds, frame=0):
        return camera.project(bounds, views[frame]) if camera else project_rect(bounds, mapping, *source_size)

    critical, overlays, source_layers = _source_regions(binding, take, result_range, (start, end, float(output_start), speed),
                                       run["canvas"], projected, camera,
                                       (end - step * speed, float(output_end)) if still_frames else None)
    protected = list(_protected_views(critical, start, step, speed, frames, run["canvas"], projected, camera, still_frames))
    source_recipe = {"camera": binding["camera"]} if camera else {}
    if source_layers:
        source_recipe["sourceOverlays"] = source_layers
    if camera_timeline is not None:
        source_recipe["cameraTimeline"] = camera_timeline
    caption_ids = set()
    for caption in items(binding.get("captions", []), "captions"):
        record(caption, ("id", "text", "startMs", "endMs", "position"), ("style", "align"), "caption")
        caption_id = safe_id(caption["id"])
        if caption_id in caption_ids:
            raise ValueError(f"Duplicate caption {caption_id}")
        caption_ids.add(caption_id)
        a, b = interval(caption, math.floor(output_end - output_start))
        box = caption_box(caption, width, height)
        if any(overlap((a, b), times) and intersects(box["region"], bounds) for times, bounds in protected):
            raise ValueError(f"Caption {caption_id} covers protected UI; move it or change its timing")
        caption_span = float(output_start + a), float(output_start + b)
        if any(layer["kind"] == "caption" and overlap(caption_span, (layer["startMs"], layer["endMs"]))
               and intersects(box["region"], layer["region"]) for layer in overlays):
            raise ValueError(f"Caption {caption_id} overlaps another caption")
        overlays.append({**box, "id": caption_id, "kind": "caption", "text": caption["text"],
                         "position": caption["position"], "startMs": caption_span[0], "endMs": caption_span[1]})
    events = []
    previous = -1
    for event in items(binding.get("events", []), "aligned shot events", 1000):
        record(event, ("type", "sourceMs", "uncertaintyMs"), ("position", "from", "to"), "aligned event")
        if event["type"] not in ("click", "double_click", "drag", "scroll", "shortcut"):
            raise ValueError("Align only recorded input events that contain no protected values")
        source_time = integer(event["sourceMs"], "event source time", max(0, previous), take["durationMs"] - 1)
        previous = source_time
        uncertainty = integer(event["uncertaintyMs"], "event uncertainty", max_value=50)
        if start <= source_time < end:
            from preview_take import _point
            mapped = {}
            for key in ("position", "from", "to"):
                if key in event:
                    point = _point(event[key], take["width"], take["height"])
                    frame = min(frames - 1, math.ceil((source_time - start) / (speed * step)))
                    x, y, _, _ = projected([math.floor(point["x"]), math.floor(point["y"]), 1, 1], frame)
                    if 0 <= x < width and 0 <= y < height:
                        mapped[key] = {"x": x, "y": y}
            events.append({"type": event["type"], "sourceMs": source_time, "uncertaintyMs": uncertainty,
                           "outputMs": float(output_start + (source_time - start) / speed), **mapped})
    result_frame = min(frames - 1, math.ceil((result_range[0] - start) / (speed * step)))
    return {"id": binding["id"], "take": binding["take"], "geometry": mapping, **source_recipe,
            **({"resultStillFrames": still_frames} if still_frames else {}),
            **({"actionEvidence": binding["actionEvidence"]} if "actionEvidence" in binding else {}),
            "sourceStartMs": float(start), "sourceEndMs": float(end), "holdMs": hold, "speed": float(speed),
            "outputStartMs": float(output_start), "outputEndMs": float(output_end),
            "actionOutputMs": float(output_start + (binding["actionMs"] - start) / speed),
            "resultOutputMs": float(output_start + (result_range[0] - start) / speed),
            "resultRegion": projected(binding["result"]["region"], result_frame),
            "overlays": overlays, "events": events, "reuseReason": binding.get("reuseReason")}


def frame_anchor(plan, frame):
    """Locate a composed output frame and its position on the source edit clock."""
    fps = plan["fps"]
    frame = integer(frame, "output frame", max_value=round(plan["duration"] * fps) - 1)
    for shot in plan["shots"]:
        first = round(shot["outputStartMs"] * fps / 1000)
        stop = round(shot["outputEndMs"] * fps / 1000)
        if first <= frame < stop:
            last_moving = stop - shot.get("resultStillFrames", 0) - 1
            source_position = (shot["sourceStartMs"] +
                               (min(frame, last_moving) - first) * 1000 * shot["speed"] / fps)
            return {"shot": shot["id"], "outputFrame": frame, "outputMs": round(frame * 1000 / fps),
                    "outputFrameDuration": f"1/{fps}", "sourceMs": round(source_position),
                    "held": frame > last_moving}
    raise ValueError("Output frame falls outside the reviewed timeline")


def compile_variant(story, entry):
    """Compile one App Preview variant without mutating the project or probing media."""
    intents = validate_story(story)
    key = entry["key"]
    variant = story["variants"].get(key)
    if not variant:
        raise ValueError(f"{key}: add shot bindings for this variant")
    record(variant, ("shots", "poster"), ("duration", "fps"), "variant")
    bindings = items(variant["shots"], "variant shots", 24)
    if any(not isinstance(shot, dict) for shot in bindings) or list(intents) != [shot.get("id") for shot in bindings]:
        raise ValueError(f"{key}: bind each declared shot in story order")
    fps = integer(variant.get("fps", entry["config"].get("fps", 30)), "fps", 1, 30)
    duration = variant.get("duration", entry["config"].get("duration", 20))
    if type(duration) not in (int, float) or not 15 <= duration <= 30 or abs(round(duration * fps) - duration * fps) > 0.000001:
        raise ValueError("App Preview duration must be 15–30 seconds on the output frame grid")
    total_frames = round(duration * fps)
    width, height = entry["width"], entry["height"]
    target_orientation = orientation(width, height)
    rows = []
    used = {}
    for binding in bindings:
        name = binding["id"]
        try:
            record(binding, ("id", "take", "actionMs", "result"), (
                "trim", "speed", "holdMs", "fit", "focus", "camera", "cameraTimeline", "reuseReason",
                "protect", "redactions", "highlights", "captions", "events", "resultStillFrames", "actionEvidence"),
                "shot binding")
            still_frames = integer(binding.get("resultStillFrames", 0), "result still frames", 0, total_frames - 1)
            if still_frames and binding.get("trim") is None:
                raise ValueError("Extending the verified result requires an explicit source trim")
            take_id = safe_id(binding["take"])
            if take_id not in story["takes"]:
                raise ValueError("Take is missing; import or record this shot")
            take = story["takes"][take_id]
            used[take_id] = take
            for field in ("locale", "target"):
                if entry.get(field) is not None and entry[field] != take[field]:
                    text(binding.get("reuseReason"), f"{field} differs from the take; record suitable footage or give a reuse reason")
            if orientation(take["width"], take["height"]) != target_orientation:
                text(binding.get("reuseReason"), "orientation differs from the take; record in the target direction "
                     "or give a reuse reason after small-player review")
            rows.append(_shot_bounds(binding, intents[name], take, fps))
        except ValueError as error:
            raise ValueError(f"{key} / {name}: {error}") from None
    spare = total_frames - sum(row[1] + binding.get("resultStillFrames", 0) for row, binding in zip(rows, bindings))
    if spare < 0:
        raise ValueError(f"{key}: required actions and holds for {', '.join(intents)} exceed {duration}s; shorten the story or adjust the target duration")
    shots = []
    output_frame = 0
    previous_end = {}
    for binding, row in zip(bindings, rows):
        _, required, maximum, *_ = row
        # Fill available tail on the last shot first, so pacing changes early in the
        # timeline can borrow time from the ending before the budget is exhausted.
        later_capacity = sum(item[2] - item[1] for item in rows[len(shots) + 1:])
        extra = min(maximum - required, max(0, spare - later_capacity))
        spare -= extra
        try:
            take = used[binding["take"]]
            shot = _compose_shot(binding, row, required + extra, output_frame,
                                 {"take": take, "canvas": [0, 0, width, height]}, fps)
            source_orientation = orientation(take["width"], take["height"])
            if source_orientation != target_orientation:
                shot["orientationReview"] = {"source": source_orientation, "target": target_orientation}
            if shot["sourceStartMs"] + 0.001 < previous_end.get(take["sha256"], 0):
                raise ValueError("Shots overlap or run backwards in the same take; supply explicit trims")
            previous_end[take["sha256"]] = shot["sourceEndMs"]
        except ValueError as error:
            raise ValueError(f"{key} / {binding['id']}: {error}") from None
        output_frame += required + extra + binding.get("resultStillFrames", 0)
        shots.append({**shot, **{field: intents[binding["id"]][field] for field in
                                 ("scene", "purpose", "startState", "action", "result")}})
    if spare:
        raise ValueError(f"{key}: insufficient usable footage for {duration}s; record additional footage or shorten the target duration")
    poster = record(variant["poster"], ("shot",), ("sourceMs", "outputFrame"), "poster")
    if ("sourceMs" in poster) == ("outputFrame" in poster):
        raise ValueError(f"{key}: select a source time or a composed poster frame")
    if "outputFrame" in poster:
        anchor = frame_anchor({"fps": fps, "duration": duration, "shots": shots}, poster["outputFrame"])
        if anchor["shot"] != poster["shot"]:
            raise ValueError(f"{key}: poster frame is outside the selected shot")
        poster_frame = anchor["outputFrame"]
    else:
        selected = next((shot for shot in shots if shot["id"] == poster["shot"]), None)
        timestamp = integer(poster["sourceMs"], "poster sourceMs")
        if not selected or not selected["sourceStartMs"] <= timestamp < selected["sourceEndMs"]:
            raise ValueError(f"{key}: poster mark is outside the selected shot")
        seconds = (selected["outputStartMs"] + (timestamp - selected["sourceStartMs"]) / selected["speed"]) / 1000
        last_source_frame = round(selected["outputEndMs"] * fps / 1000) - selected.get("resultStillFrames", 0) - 1
        poster_frame = min(last_source_frame, math.ceil(seconds * fps - 1e-8))
    return {"story": story["id"], "variant": key, "benefit": story["benefit"], "locale": entry["locale"],
            "target": entry["target"], "width": width, "height": height, "fps": fps, "duration": duration,
            "posterFrame": poster_frame, "posterSeconds": poster_frame / fps, "takes": used, "shots": shots}


def plan_for_entry(config, entry):
    story = config.get("previewStory")
    if story is None:
        return None
    validate_story(story)
    if entry["key"] not in story["variants"] and entry["config"].get("source"):
        return None
    if entry["config"].get("source"):
        raise ValueError(f"{entry['key']}: choose a story variant or a legacy preview source")
    if entry.get("target") is None or entry.get("locale") is None:
        raise ValueError("Story variants require explicit locale and device bindings under previewVideo.targets")
    from asc_display_types import default_preview_dimensions, IOS_CREATIVE_ASSET_TARGETS
    if entry["target"] in IOS_CREATIVE_ASSET_TARGETS:
        raise ValueError("Stories currently produce App Previews; this target uses a separate creative asset placement")
    expected = default_preview_dimensions(entry["target"], orientation=entry["config"].get("orientation"))
    if (entry["width"], entry["height"]) != expected:
        raise ValueError(f"{entry['key']}: App Preview target must be {expected[0]}×{expected[1]}")
    return compile_variant(story, entry)
