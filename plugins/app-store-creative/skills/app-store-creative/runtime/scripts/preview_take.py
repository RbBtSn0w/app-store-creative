"""Inspect confined recording bytes and normalize optional timing evidence."""
from bisect import bisect_left
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import subprocess

from media_tool_identity import MediaTools
from record_primitives import digest, safe_id


def project_file(root, name):
    from delivery_lifecycle import relative_name
    root = Path(root).resolve()
    if not isinstance(name, str) or "\\" in name or ":" in name or name != relative_name(name):
        raise ValueError("Expected a canonical project-relative file path")
    candidate = root / name
    # Resolve every component before invoking a decoder, including aliases that
    # happen to point back into the same project.
    if candidate.is_symlink() or candidate.resolve() != candidate or not candidate.is_file():
        raise ValueError(f"Missing or symlinked project file: {name}")
    return candidate


def demuxer(path):
    formats = {".mp4": "mov", ".mov": "mov", ".m4v": "mov", ".webm": "matroska"}
    try:
        return formats[path.suffix.lower()]
    except KeyError:
        raise ValueError("Use a local MP4, MOV, M4V or WebM recording") from None


def media_probe(path, tools=None):
    from produce_app_preview import probe_media
    from preview_story import orientation
    probe = probe_media(path, tools, ("-protocol_whitelist", "file", "-f", demuxer(path)))
    videos = [s for s in probe["streams"] if s.get("codec_type") == "video"]
    if len(videos) != 1 or videos[0].get("disposition", {}).get("attached_pic"):
        raise ValueError("Use a take with one video stream")
    video = videos[0]
    if any(s.get("rotation", 0) for s in video.get("side_data_list", [])) or video.get("sample_aspect_ratio") not in (None, "1:1", "N/A"):
        raise ValueError("Normalize rotation and pixel aspect ratio before using this take")
    duration = float(video.get("duration", probe["format"]["duration"]))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Take has no usable video duration")
    facts = {"width": video["width"], "height": video["height"],
             "durationMs": math.floor(duration * 1000 + 0.000001), "timeBase": video["time_base"],
             "orientation": orientation(video["width"], video["height"])}
    return probe, facts


def describe(root, source, locale, target, provenance, revision=None, test_clip=False):
    from preview_story import validate_take
    path = project_file(root, source)
    tools = MediaTools()
    sha = digest(path)
    _, facts = media_probe(path, tools)
    take = {"source": source, "sha256": sha, **facts, "locale": locale, "target": target,
            "revision": revision, "provenance": provenance}
    validate_take(take)
    result = {"take": take, "tools": tools.evidence}
    if test_clip:
        result["trial"] = trial_clip(path, facts["durationMs"], tools)
    if project_file(root, source) != path or digest(path) != sha:
        raise ValueError("Take changed during inspection")
    tools.verify()
    return result


def trial_clip(path, duration_ms=None, tools=None):
    tools = tools or MediaTools()
    if duration_ms is None:
        _, facts = media_probe(path, tools)
        duration_ms = facts["durationMs"]
    if duration_ms < 1000:
        raise ValueError("The trial needs at least one second of recorded frames")
    check_duration = min(duration_ms / 1000, 5)
    args = ["-hide_banner", "-nostdin", "-v", "info", "-xerror",
            "-protocol_whitelist", "file", "-f", demuxer(path), "-i", str(path),
            "-t", str(check_duration), "-an", "-vf",
            "blackdetect=d=0.4:pix_th=0.10,fps=3,scale=160:96:flags=area,format=gray",
            "-threads:v", "1", "-f", "rawvideo", "-"]
    run = subprocess.run([tools.paths["ffmpeg"], *args], check=True, capture_output=True, timeout=30)
    black = [[float(a), float(b)] for a, b in
             re.findall(rb"black_start:([\d.]+) black_end:([\d.]+)", run.stderr)]
    frame_size = 160 * 96
    if len(run.stdout) % frame_size:
        raise ValueError("Short trial decoder returned an incomplete frame")
    visible = 0
    for offset in range(0, len(run.stdout), frame_size):
        frame = run.stdout[offset:offset + frame_size]
        floor = min(frame)
        if sum(pixel >= floor + 32 for pixel in frame) >= 4:
            visible += 1
    tools.verify()
    return {"sampledSeconds": check_duration, "blackIntervals": black,
            "visibleContent": visible >= 2,
            "status": "review-window-and-state" if visible >= 2 else "check-screen-consent-and-window"}


def source_hashes(root, plan):
    hashes = {}
    for take in plan["takes"].values():
        path = project_file(root, take["source"])
        if take["source"] not in hashes:
            hashes[take["source"]] = digest(path)
        if hashes[take["source"]] != take["sha256"]:
            raise ValueError(f"Take {take['source']} changed; inspect and rebind the dependent shots")
    return hashes


def source_frame_position(timestamps, time_base, shot, fps, output_frame):
    """Trace the trim, retiming and nearest-PTS frame choice used by the producer."""
    if (not timestamps or any(type(pts) is not int for pts in timestamps)
            or any(right < left for left, right in zip(timestamps, timestamps[1:]))):
        raise ValueError("Decoded source frames have no ordered presentation clock")
    tick = Fraction(time_base)
    origin = timestamps[0]
    start = Fraction(str(shot["sourceStartMs"])) / 1000
    duration = (Fraction(str(shot["sourceEndMs"])) / 1000) - start
    trim_start = origin + math.floor(start / tick + Fraction(1, 2))
    first = bisect_left(timestamps, trim_start)
    first_output = round(shot["outputStartMs"] * fps / 1000)
    stop_output = round(shot["outputEndMs"] * fps / 1000)
    if first == len(timestamps) or not first_output <= output_frame < stop_output:
        raise ValueError("Composed frame has no decoded source in its shot")
    moving = stop_output - first_output - shot.get("resultStillFrames", 0)
    selected = min(output_frame - first_output, moving - 1)
    trim_stop = timestamps[first] + math.floor(duration / tick + Fraction(1, 2))
    index = first
    for candidate in range(first + 1, len(timestamps)):
        pts = timestamps[candidate]
        retimed = int((pts - timestamps[first]) / shot["speed"])
        if pts >= trim_stop or math.floor(retimed * tick * fps + Fraction(1, 2)) > selected:
            break
        index = candidate
    pts = timestamps[index]
    return {"sourceMs": round((pts - origin) * tick * 1000), "sourcePts": pts, "sourceFrame": index,
            "sourceTimeBase": time_base, "sourceTiming": "decoded"}


def decoded_source_position(path, take, shot, fps, output_frame):
    tools = MediaTools(("ffprobe",))
    limit = math.ceil(shot["sourceEndMs"] / 1000) + 1
    try:
        decoded = subprocess.run([tools.paths["ffprobe"], "-v", "error", "-protocol_whitelist", "file",
                                  "-f", demuxer(Path(take["source"])), "-select_streams", "v:0",
                                  "-read_intervals", f"%+{limit}", "-show_frames",
                                  "-show_entries", "frame=best_effort_timestamp", "-of", "json", str(path)],
                                 check=True, capture_output=True, timeout=30)
    except subprocess.SubprocessError:
        raise ValueError("Could not verify decoder timestamps for the reviewed moment") from None
    timestamps = [frame.get("best_effort_timestamp") for frame in json.loads(decoded.stdout).get("frames", [])]
    tools.verify()
    return source_frame_position(timestamps, take["timeBase"], shot, fps, output_frame)


def discover(root, directories):
    import os
    from delivery_lifecycle import relative_name
    root = Path(root).resolve()
    matches = {}
    for directory in directories:
        base = root / relative_name(directory)
        if base.resolve() != base:
            raise ValueError("Take search directories must be inside the project without symlinks")
        for folder, children, names in os.walk(base):
            parent = Path(folder)
            children[:] = sorted(name for name in children if not (parent / name).is_symlink())
            for name in sorted(names):
                if Path(name).suffix.lower() not in (".mov", ".mp4", ".m4v", ".webm"):
                    continue
                candidate = parent / name
                if not candidate.is_symlink() and candidate.is_file():
                    path = candidate.relative_to(root).as_posix()
                    matches[path] = {"source": path, "bytes": candidate.stat().st_size}
                    if len(matches) >= 200:
                        return {"takes": list(matches.values()), "limitReached": True}
    return {"takes": list(matches.values()), "limitReached": False}


def _point(value, width, height):
    if not isinstance(value, dict):
        raise ValueError("Input cue has no verified coordinate space")
    x, y = value.get("x"), value.get("y")
    if type(x) not in (int, float) or type(y) not in (int, float) or not (0 <= x < width and 0 <= y < height):
        raise ValueError("Input cue falls outside the decoded frame")
    return {"x": x, "y": y}


def event_mapping(events, take, anchors=None):
    """Clean an explicitly aligned journal. It proves input timing, not result timing."""
    from preview_story import items, integer
    width, height, duration = take["width"], take["height"], take["durationMs"]
    if anchors is None:
        return {"events": [], "diagnostic": "No clock alignment; use visible frame marks"}
    if not isinstance(anchors, list) or len(anchors) != 2:
        raise ValueError("Use two verified video-clock anchors")
    a, b = anchors
    clock_a, clock_b = (integer(anchor["clockMs"], "anchor clock") for anchor in (a, b))
    time_a, time_b = (integer(anchor["sourceMs"], "anchor video time", max_value=duration) for anchor in (a, b))
    uncertainty = max(integer(anchor["uncertaintyMs"], "anchor uncertainty", max_value=50)
                      for anchor in anchors)
    if clock_b <= clock_a or time_b <= time_a or abs((clock_b - clock_a) - (time_b - time_a)) > 50:
        raise ValueError("Event clock drift exceeds 50 ms; use verified frame marks or recapture")
    cleaned = []
    previous = -1
    for event in items(events, "journal events", 10000):
        if not isinstance(event, dict):
            raise ValueError("Each journal event must be an object")
        kind = event.get("type")
        if kind not in ("click", "double_click", "drag", "scroll", "shortcut") or event.get("sensitive"):
            continue
        clock = integer(event.get("clockMs"), "event timestamp", clock_a, clock_b)
        if clock < previous:
            raise ValueError("Event journal rolls back its clock; split the recording")
        previous = clock
        source_time = round(time_a + (clock - clock_a) * (time_b - time_a) / (clock_b - clock_a))
        cue = {"type": kind, "sourceMs": source_time, "uncertaintyMs": uncertainty}
        if kind == "drag":
            cue.update({key: _point(event.get(key), width, height) for key in ("from", "to")})
        elif kind != "shortcut":
            cue["position"] = _point(event.get("position"), width, height)
        # Keep timing only for shortcuts. The key value can contain protected input.
        cleaned.append(cue)
    return {"events": cleaned, "diagnostic": None}


def capture_decisions(screenplay, take):
    """Read Cirro v1 data without dereferencing its recording path or executing Cirro."""
    from preview_story import interval, items
    if type(screenplay.get("version")) is not int or screenplay["version"] != 1:
        raise ValueError("Unsupported Capture screenplay version")
    recording = screenplay.get("recording", {})
    size = recording.get("dimensions")
    if size != {"width": take["width"], "height": take["height"]}:
        raise ValueError("Capture recording geometry differs or is missing; check the selected take")
    edit = screenplay["edit"]
    cuts = []
    for clip in items(edit.get("clips", []), "Capture clip intervals"):
        bounds = {"startMs": clip["start_ms"], "endMs": clip["end_ms"]}
        interval(bounds, take["durationMs"])
        speed = clip.get("speed", 1)
        if type(speed) not in (int, float) or not 0.5 <= speed <= 2:
            raise ValueError("Capture clip speed is outside Creative's supported range")
        cuts.append({"trim": bounds, "speed": speed})
    events = []
    for event in items(recording.get("events", []), "Capture events", 10000):
        kind = event.get("type")
        if kind not in ("click", "double_click", "drag", "shortcut"):
            continue
        ms = event.get("source_ms")
        if type(ms) not in (int, float) or not 0 <= ms < take["durationMs"]:
            raise ValueError("Capture event time is outside the take")
        cue = {"type": kind, "sourceMs": ms, "timing": "reported-by-capture"}
        if kind in ("click", "double_click"):
            cue["position"] = _point(event["position"], take["width"], take["height"])
        elif kind == "drag":
            cue.update({key: _point(event[key], take["width"], take["height"]) for key in ("from", "to")})
        events.append(cue)
    return {"clips": cuts, "reportedEvents": events, "coverOutputMs": (edit.get("cover") or {}).get("at_ms"),
            "captionIntervals": [{"startMs": c["start_ms"], "endMs": c["end_ms"]}
                                 for c in items(edit.get("captions", []), "Capture captions")],
            "manualReview": sorted(edit.keys() - {"clips", "cover"}),
            "diagnostic": "Match the selected take, review edits and mark visible results from frames"}
