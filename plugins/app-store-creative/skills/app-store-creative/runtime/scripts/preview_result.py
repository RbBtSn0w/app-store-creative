"""Sample visible outcomes in a marked region while keeping recognition text local."""
import json
from pathlib import Path
import platform
import subprocess
import tempfile
import unicodedata

from media_tool_identity import MediaTools
from preview_story import integer, rect, text
from preview_take import demuxer, media_probe, project_file
from record_primitives import digest


def _normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def sample(root, source, region, before_ms, start_ms, end_ms, expected=None, language="en-US"):
    path = project_file(root, source)
    sha = digest(path)
    tools = MediaTools()
    _, take = media_probe(path, tools)
    x, y, w, h = rect(region, take["width"], take["height"])
    before = integer(before_ms, "beforeMs", max_value=take["durationMs"] - 1)
    start = integer(start_ms, "startMs", min_value=before + 1, max_value=take["durationMs"] - 1)
    end = integer(end_ms, "endMs", min_value=start + 250, max_value=take["durationMs"])
    timestamps = [before, start, (start + end) // 2, max(start, end - 85)]
    diff_frames = []
    matches = None
    ocr_diagnostic = None
    if expected is not None:
        text(expected, "expected result", 120)
        if platform.system() != "Darwin":
            raise ValueError("Vision OCR requires macOS; inspect and mark the actual result frame manually")
    with tempfile.TemporaryDirectory(prefix="creative-result-") as scratch:
        paths = []
        for timestamp in timestamps:
            output = Path(scratch) / ("region-" + str(timestamp) + ".png")
            command = [tools.paths["ffmpeg"], "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror",
                       "-ss", str(timestamp / 1000), "-protocol_whitelist", "file", "-noautorotate",
                       "-f", demuxer(path), "-i", str(path), "-an", "-vf"]
            crop = f"crop={w}:{h}:{x}:{y}:exact=1"
            raw = subprocess.run([*command, crop + ",scale=96:48:flags=area,format=gray",
                                  "-frames:v", "1", "-f", "rawvideo", "-"], check=True, capture_output=True, timeout=30).stdout
            if len(raw) != 96 * 48:
                raise ValueError("A result sample is outside the decodable frames; adjust the marked interval")
            diff_frames.append(raw)
            if expected is not None:
                scale = min(4, 3072 / max(w, h))
                subprocess.run([*command, crop + f",scale={round(w * scale)}:{round(h * scale)}:flags=lanczos",
                                "-frames:v", "1", "-update", "1", str(output)],
                               check=True, capture_output=True, timeout=30)
                paths.append(str(output))
        if expected is not None:
            helper = Path(__file__).with_name("recognize_preview_result.swift")
            run = subprocess.run(["/usr/bin/xcrun", "swiftc", "-module-cache-path", str(Path(scratch) / "modules"),
                                  str(helper), "-o", str(Path(scratch) / "recognize")],
                                 capture_output=True, text=True, timeout=120)
            if run.returncode:
                raise ValueError("Could not build Vision region checker: " + run.stderr[-2000:])
            reading = subprocess.run([str(Path(scratch) / "recognize"), language, *paths],
                                     capture_output=True, text=True, timeout=40)
            if reading.returncode:
                ocr_diagnostic = reading.stderr.strip()
            else:
                recognized = json.loads(reading.stdout)
                wanted = _normalized(expected)
                matches = [any(_normalized(item) == wanted for item in sample_lines) for sample_lines in recognized]
    baseline, *later = diff_frames
    deltas = [round(sum(abs(a - b) >= 20 for a, b in zip(baseline, frame)) / len(baseline), 4)
              for frame in later]
    if digest(project_file(root, source)) != sha:
        raise ValueError("Source changed while checking frames")
    tools.verify()
    confirmed = matches is not None and not matches[0] and all(matches[1:]) and min(deltas) >= 0.005
    return {"sourceSha256": sha, "region": region, "samplesMs": timestamps, "changedPixelFractions": deltas,
            "exactTextMatches": matches, "ocrDiagnostic": ocr_diagnostic,
            "status": "result-text-observed-in-samples" if confirmed else "needs-frame-review",
            "diagnostic": "Check the full interval and mark the result from actual playback; samples do not establish a continuous hold"}
