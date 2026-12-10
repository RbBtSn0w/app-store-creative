"""Prepare small before/after signatures for checkpoints in a recorded window."""
import base64
import re
import subprocess

from media_tool_identity import MediaTools
import preview_story
import preview_take
from record_primitives import digest, safe_id


GRID_WIDTH = 32
GRID_HEIGHT = 16
SIGNATURE_SIZE = GRID_WIDTH * GRID_HEIGHT


def _signature(value):
    if not isinstance(value, str) or len(value) != 684:
        raise ValueError("Frame cue signature must contain one 32 × 16 grid")
    try:
        data = base64.b64decode(value, validate=True)
    except ValueError:
        raise ValueError("Frame cue requires a base64 luminance signature") from None
    if len(data) != SIGNATURE_SIZE or base64.b64encode(data).decode() != value:
        raise ValueError("Frame cue signature must contain one 32 × 16 grid")
    return data


def validate_regions(regions, width, height):
    checked = preview_story.items(regions, "frame cue regions", 4)
    if not checked:
        raise ValueError("Provide at least one reviewed frame cue region")
    for cue in checked:
        preview_story.record(cue, ("region", "before", "after", "reference"), label="frame cue")
        preview_story.rect(cue["region"], width, height)
        before, after = _signature(cue["before"]), _signature(cue["after"])
        if sum(abs(a - b) for a, b in zip(before, after)) < SIGNATURE_SIZE:
            raise ValueError("Frame cue states are too similar; mark a tighter region around the visible result")
        reference = preview_story.record(cue["reference"], ("sha256", "beforeMs", "afterMs"), label="frame cue reference")
        if not isinstance(reference["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", reference["sha256"]):
            raise ValueError("Frame cue requires the reviewed source hash")
        before_ms = preview_story.integer(reference["beforeMs"], "reference before time")
        preview_story.integer(reference["afterMs"], "reference result time", min_value=before_ms + 1)
    return checked


def recorder_cues(steps):
    return [{"id": step["id"], "checkpoint": step["checkpoint"], "regions": step["frameCues"]}
            for step in steps if "frameCues" in step]


def validate_recorder_cues(cues, width, height):
    seen = set()
    for item in preview_story.items(cues, "recording frame checkpoints", 24):
        preview_story.record(item, ("id", "checkpoint", "regions"), label="recording frame checkpoint")
        if safe_id(item["id"]) in seen:
            raise ValueError("Recording frame checkpoint IDs must be unique")
        seen.add(item["id"])
        safe_id(item["checkpoint"])
        validate_regions(item["regions"], width, height)


def luminance(data, width, height):
    """Sample four positions per cell, using the same grid as the live recorder."""
    if len(data) != width * height * 4:
        raise ValueError("Could not decode the complete reviewed region")
    values = bytearray()
    for row in range(GRID_HEIGHT):
        for col in range(GRID_WIDTH):
            brightness = 0
            for dy in (1, 3):
                for dx in (1, 3):
                    y = (4 * row + dy) * height // (4 * GRID_HEIGHT)
                    x = (4 * col + dx) * width // (4 * GRID_WIDTH)
                    b, g, r = data[(y * width + x) * 4: (y * width + x) * 4 + 3]
                    brightness += (77 * r + 150 * g + 29 * b) >> 8
            values.append(brightness // 4)
    return bytes(values)


def _from_bgra(data, width, height):
    return base64.b64encode(luminance(data, width, height)).decode()


def prepare(root, source, region, before_ms, after_ms):
    path = preview_take.project_file(root, source)
    source_hash = digest(path)
    tools = MediaTools()
    _, take = preview_take.media_probe(path, tools)
    x, y, width, height = preview_story.rect(region, take["width"], take["height"])
    before_ms = preview_story.integer(before_ms, "before time", max_value=take["durationMs"] - 1)
    after_ms = preview_story.integer(after_ms, "result time", min_value=before_ms + 1, max_value=take["durationMs"] - 1)

    def read(at):
        decoded = subprocess.check_output([
            tools.paths["ffmpeg"], "-v", "error", "-nostdin", "-xerror", "-ss", str(at / 1000),
            "-protocol_whitelist", "file", "-noautorotate", "-f", preview_take.demuxer(path), "-i", str(path),
            "-an", "-vf", f"crop={width}:{height}:{x}:{y}:exact=1", "-frames:v", "1",
            "-pix_fmt", "bgra", "-f", "rawvideo", "-",
        ], timeout=30)
        return _from_bgra(decoded, width, height)

    cue = {"region": region, "before": read(before_ms), "after": read(after_ms),
           "reference": {"sha256": source_hash, "beforeMs": before_ms, "afterMs": after_ms}}
    if digest(preview_take.project_file(root, source)) != source_hash:
        raise ValueError("Reviewed frame reference changed while sampling")
    validate_regions([cue], take["width"], take["height"])
    return cue
