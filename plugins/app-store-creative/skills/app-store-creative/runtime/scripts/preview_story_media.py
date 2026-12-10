"""Translate reviewed story decisions into the existing measured FFmpeg producer."""
from functools import lru_cache
from pathlib import Path
import platform
import subprocess
import tempfile

from media_tool_identity import MediaTools
import preview_render_cache as cache
import preview_take
import produce_app_preview
from record_primitives import digest


_CAPTION_CODE = Path(__file__).with_name("render_preview_captions.swift")
_CAPTION_FONT = Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf")


@lru_cache(maxsize=2)
def caption_tool(compiler, renderer_sha, compiler_sha):
    scratch = tempfile.TemporaryDirectory(prefix="creative-captions-")
    binary = Path(scratch.name).resolve() / "caption-rasterizer"
    try:
        built = subprocess.run(["/usr/bin/xcrun", "--sdk", "macosx", "swiftc",
                                "-module-cache-path", str(binary.parent / "modules"),
                                str(_CAPTION_CODE), "-o", str(binary)],
                               capture_output=True, text=True, timeout=120)
        if built.returncode:
            raise ValueError("Could not build caption renderer: " + built.stderr[-2000:])
        if digest(_CAPTION_CODE) != renderer_sha or digest(Path(compiler)) != compiler_sha:
            raise ValueError("Caption code or compiler changed during compilation")
        return scratch, binary, digest(binary)
    except BaseException:
        scratch.cleanup()
        raise


def caption_images(layers, directory, cache_root):
    if not layers:
        return [], None
    if platform.system() != "Darwin" or not _CAPTION_FONT.is_file():
        raise ValueError("Caption rasterization requires macOS with the system Arial Unicode font")
    directory.mkdir(parents=True)
    compiler = subprocess.run(["/usr/bin/xcrun", "--find", "swiftc"], check=True,
                              capture_output=True, text=True, timeout=10).stdout.strip()
    version = subprocess.run([compiler, "--version"], check=True, capture_output=True,
                             text=True, timeout=10).stdout.splitlines()[0]
    hashes = {path: digest(path) for path in (_CAPTION_CODE, _CAPTION_FONT, Path(compiler))}
    identity = {"rendererSha256": hashes[_CAPTION_CODE], "fontSha256": hashes[_CAPTION_FONT],
                "compilerSha256": hashes[Path(compiler)], "compilerVersion": version,
                "macOS": platform.mac_ver()[0]}
    requests = [{"file": f"caption-{i}.png", "text": layer["text"], "fontSize": layer["fontSize"],
                 "width": layer["region"][2], "height": layer["region"][3]}
                for i, layer in enumerate(layers)]
    files = {request["file"]: directory / request["file"] for request in requests}
    with cache.entry(cache_root, "captions", cache.fingerprint([identity, requests])) as cached:
        if not cache.restore(cached, files):
            from record_primitives import canonical
            _scratch, binary, binary_hash = caption_tool(
                compiler, identity["rendererSha256"], identity["compilerSha256"])
            if digest(binary) != binary_hash:
                raise ValueError("Caption helper changed before rasterization")
            completed = subprocess.run([str(binary), str(_CAPTION_FONT), str(directory)], input=canonical(requests),
                                       capture_output=True, timeout=30)
            if completed.returncode:
                raise ValueError(completed.stderr.decode("utf-8", errors="replace").strip()
                                 + "; shorten the caption or split the lines")
            if any(digest(path) != sha for path, sha in hashes.items()):
                raise ValueError("Caption renderer or font changed during production")
            cache.remember(cached, files)
    return list(files.values()), identity


def render(root, entry, plan, destination, *, cache_root=None):
    root, destination = root.resolve(), destination.resolve()
    preview_take.source_hashes(root, plan)
    tools = MediaTools(("ffprobe",))
    sources = {}
    for take_id, take in plan["takes"].items():
        path = preview_take.project_file(root, take["source"])
        probe, facts = preview_take.media_probe(path, tools)
        if (any(take[key] != facts[key] for key in ("width", "height", "timeBase"))
                or abs(take["durationMs"] - facts["durationMs"]) > 1):
            raise ValueError(f"{plan['variant']} / {take_id}: stored geometry or time base differs; inspect the take again")
        sources[take_id] = path
    segments = []
    layers = []
    for shot in plan["shots"]:
        source = plan["takes"][shot["take"]]
        segment = {"path": str(sources[shot["take"]]), "expected_sha256": source["sha256"],
                   "source_size": [source["width"], source["height"]], "geometry": shot["geometry"],
                   "start": shot["sourceStartMs"] / 1000, "speed": shot["speed"],
                   "duration": (shot["outputEndMs"] - shot["outputStartMs"]) / 1000, "has_audio": False}
        if shot.get("resultStillFrames"):
            segment["result_still_frames"] = shot["resultStillFrames"]
        if "camera" in shot:
            segment["camera"] = shot["camera"]
            if "cameraTimeline" in shot:
                segment["camera_timeline"] = shot["cameraTimeline"]
        if "sourceOverlays" in shot:
            segment["source_layers"] = [
                {"type": layer["kind"], "region": layer["region"], "start": layer["startMs"] / 1000,
                 "end": layer["endMs"] / 1000, "style": layer.get("style", "accent")}
                for layer in shot["sourceOverlays"]
            ]
        segments.append(segment)
        layers.extend(layer for layer in shot["overlays"] if layer["kind"] != "mask")
    caption_layers = [layer for layer in layers if layer["kind"] == "caption"]
    images, caption_tool = caption_images(caption_layers,
                                         root / "preview-layers" / Path(entry["logical_path"]).parent,
                                         cache_root)
    picture = iter(images)
    overlays = []
    for layer in layers:
        overlay = {"type": layer["kind"], "start": max(0, layer["startMs"] / 1000),
                   "end": min(plan["duration"], layer["endMs"] / 1000)}
        if layer["kind"] == "caption":
            overlay.update(type="image", path=str(next(picture)), x=layer["region"][0], y=layer["region"][1])
        else:
            overlay["region"] = layer["region"]
            if "style" in layer:
                overlay["style"] = layer["style"]
        overlays.append(overlay)
    contract = {"width": plan["width"], "height": plan["height"], "fps": plan["fps"],
                "duration": plan["duration"], "segments": segments,
                "story": {"schemaVersion": 1, "captionTool": caption_tool}, "overlays": overlays}
    audio = entry["config"].get("audioSource") or entry["config"].get("audio_source")
    if audio:
        contract["audio_source"] = str(preview_take.project_file(root, audio))
    receipt = destination.with_suffix(".receipt.json")
    frames = destination.with_suffix(".frames.png")
    with cache.entry(cache_root, "queue", "encoding"):
        result = produce_app_preview.execute(contract, destination, receipt, frames, cache_root=cache_root)
    tools.verify()
    return {"path": str(destination), "receipt_path": str(receipt), "frames_path": str(frames),
            "probe": result["output"]["probe"], "derivative": result.get("derivative", {}),
            "logical_path": entry["logical_path"], "target": entry["target"], "locale": entry["locale"],
            "render_inputs": [p.relative_to(root).as_posix() for p in images], "poster_seconds": plan["posterSeconds"]}


def replay(package, key, output):
    import json
    from delivery_lifecycle import verify_archive
    from input_lifecycle import sanitize_archive_input_path
    from managed_poster import extract
    from preview_story import plan_for_entry
    from video_engine import resolve_preview_entries
    package, output = package.resolve(), output.resolve()
    if output.is_relative_to(package) or output.suffix.lower() != ".mp4":
        raise ValueError("Replay needs an MP4 destination outside the sealed archive")
    verified = verify_archive(package)
    configuration = json.loads((package / "recipe/config.json").read_bytes())
    entry = next((item for item in resolve_preview_entries(configuration) if item["key"] == key), None)
    if entry is None or not (plan := plan_for_entry(configuration, entry)):
        raise ValueError("This variant has no story recipe")
    logical = Path(entry["logical_path"])
    receipt = package / "recipe/inputs/evidence" / logical.parent / "preview-receipt.json"
    stored = json.loads(receipt.read_bytes())
    contract = stored["contract"]
    declared = {source["path"]: source["sha256"] for source in stored["sources"]}

    def archived_path(name):
        if not name.startswith("recipe/inputs/") or name not in declared:
            raise ValueError("Replay source must be bound to an archived input")
        original = name.removeprefix("recipe/inputs/")
        archived = "recipe/inputs/" + sanitize_archive_input_path(original)
        path = preview_take.project_file(package, archived)
        if digest(path) != declared[name]:
            raise ValueError("Archived preview input checksum differs from its receipt")
        return str(path)

    for item in [*contract["segments"], *contract.get("overlays", [])]:
        if "path" in item:
            item["path"] = archived_path(item["path"])
    if contract.get("audio_source"):
        contract["audio_source"] = archived_path(contract["audio_source"])
    poster = output.with_suffix(".poster.png")
    if poster.exists() or poster.is_symlink():
        raise ValueError("Replay poster already exists")
    result = produce_app_preview.execute(contract, output, output.with_suffix(".receipt.json"),
                                        output.with_suffix(".frames.png"))
    sha = result["output"]["sha256"]
    extract(output, poster, plan["posterSeconds"], frame=plan["posterFrame"], source_sha=sha)
    return {"output": str(output), "sha256": sha, "poster": str(poster), "posterSha256": digest(poster),
            "manifestSha256": verified["manifest_sha256"], "matchesArchivedVideo": sha == stored["output"]["sha256"],
            "matchesArchivedPoster": digest(poster) == digest(package / "media" / entry["poster_path"])}
