#!/usr/bin/env python3
"""Read-only media probes for managed candidate validation."""

import hashlib
import studio_contract as contract
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from export_engine import TARGET_SPECS
except ImportError:
    from .export_engine import TARGET_SPECS


def preview_locales(config: Dict[str, Any]) -> List[str]:
    """Bind a preview to its explicitly selected project localizations."""
    project_locales = config.get("project", {}).get("locales", ["en-US"])
    locales = config.get("previewVideo", {}).get("locales", project_locales)
    if not isinstance(locales, list) or not locales or any(
        not isinstance(locale, str) or locale not in project_locales for locale in locales
    ) or len(locales) != len(set(locales)):
        raise ValueError("App Preview locales must be a nonempty unique subset of project locales")
    return locales


def compute_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def get_git_commit(repo_root: Path) -> Optional[str]:
    """Retrieve current Git commit hash if in a git repo."""
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()
    except Exception:
        return None


def probe_png_format(data: bytes) -> Dict[str, Any]:
    """Inspect PNG header chunks to extract exact width, height, bit_depth, color_type, and alpha presence."""
    if len(data) < 24 or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError("Invalid PNG header")
    import struct
    ihdr_len = int.from_bytes(data[8:12], 'big')
    ihdr_type = data[12:16]
    if ihdr_type != b'IHDR' or ihdr_len != 13:
        raise ValueError("Invalid PNG IHDR chunk")
    width, height, bit_depth, color_type = struct.unpack('>IIBB', data[16:26])
    has_alpha_channel = color_type in (4, 6)
    has_trns = False
    offset = 8
    while offset + 8 <= len(data):
        chunk_len = int.from_bytes(data[offset:offset+4], 'big')
        chunk_type = data[offset+4:offset+8]
        if chunk_type == b'tRNS':
            has_trns = True
            break
        if chunk_type == b'IEND':
            break
        offset += 12 + chunk_len
    has_alpha = has_alpha_channel or has_trns
    mode = {0: 'L', 2: 'RGB', 3: 'P', 4: 'LA', 6: 'RGBA'}.get(color_type, 'UNKNOWN')
    return {
        'width': width,
        'height': height,
        'bit_depth': bit_depth,
        'color_type': color_type,
        'mode': mode,
        'has_alpha': has_alpha,
    }


def read_image_meta(path: Path) -> Tuple[int, int, bool]:
    """Validate PNG chunks and pixel data before returning image metadata."""
    data = path.read_bytes()
    w, h, has_alpha = contract.inspect_png(data)
    probe = probe_png_format(data)
    if probe['has_alpha']:
        has_alpha = True
    return w, h, has_alpha


def match_target_spec(path_part: str) -> Optional[str]:
    """Fuzzy match directory name to target specification (e.g. iphone-6.9 -> iphone_6_9)."""
    normalized = path_part.replace("-", "_").replace(".", "_").lower()
    if normalized in TARGET_SPECS:
        return normalized
    for key in TARGET_SPECS:
        if key.replace("_", "") == normalized.replace("_", ""):
            return key
    return None


def inspect_video_file(path: Path) -> Dict[str, Any]:
    """Probe every required media field; unavailable evidence is a failure."""
    if not shutil.which("ffprobe"):
        raise ValueError("ffprobe is required to validate App Preview videos")
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
         "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def inspect_audio_loudness(path: Path) -> Dict[str, float]:
    """Measure mean and max volume in dB using ffmpeg volumedetect filter."""
    if not shutil.which("ffmpeg"):
        return {}
    try:
        from media_tool_identity import MediaTools
        ffmpeg = MediaTools().paths.get("ffmpeg", "ffmpeg")
    except Exception:
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-i", str(path),
           "-vn", "-af", "volumedetect", "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    result = {}
    mean_match = re.search(r"mean_volume:\s*(-?(?:[0-9.]+|inf))\s*dB", res.stderr)
    max_match = re.search(r"max_volume:\s*(-?(?:[0-9.]+|inf))\s*dB", res.stderr)
    if mean_match:
        result["mean_volume"] = float(mean_match.group(1))
    if max_match:
        result["max_volume"] = float(max_match.group(1))
    return result


def declared_screenshots(
    config: Dict[str, Any],
    targets: Optional[List[str]] = None,
    locales: Optional[List[str]] = None,
) -> List[str]:
    """Return the complete ordered screenshot matrix declared by the project."""
    return [f"{locale}/{target}/{card['id']}.png"
            for locale in (locales if locales is not None else config.get("project", {}).get("locales", ["en-US"]))
            for target in (targets if targets is not None else config.get("targets", ["iphone_6_9"]))
            for card in contract.cards_for_target(config, target)]


def _validate_declared_preview_locales(config: Dict[str, Any]) -> None:
    """Validate previewVideo.locales on global, per-target, and localization-scoped declarations."""
    project_locales = config.get("project", {}).get("locales", ["en-US"])

    def check_locales_list(obj: Any, label: str) -> None:
        if not isinstance(obj, dict) or "locales" not in obj:
            return
        locs = obj["locales"]
        if (not isinstance(locs, list) or not locs
                or any(not isinstance(loc, str) or loc not in project_locales for loc in locs)
                or len(locs) != len(set(locs))):
            raise ValueError(f"App Preview locales ({label}) must be a nonempty unique subset of project locales")

    preview = config.get("previewVideo")
    if isinstance(preview, dict):
        if preview.get("enabled") or "locales" in preview:
            check_locales_list(preview, "previewVideo")
        if isinstance(preview.get("targets"), dict):
            for tgt, t_cfg in preview["targets"].items():
                check_locales_list(t_cfg, f"previewVideo.targets.{tgt}")
    localizations = config.get("localizations")
    if isinstance(localizations, dict):
        for loc, l_cfg in localizations.items():
            if not isinstance(l_cfg, dict):
                continue
            l_pv = l_cfg.get("previewVideo")
            if isinstance(l_pv, dict):
                check_locales_list(l_pv, f"localizations.{loc}.previewVideo")
                if isinstance(l_pv.get("targets"), dict):
                    for tgt, t_cfg in l_pv["targets"].items():
                        check_locales_list(t_cfg, f"localizations.{loc}.previewVideo.targets.{tgt}")


def run_validation(
    repo_root: Path,
    config_path: Optional[Path] = None,
    artifacts_dir: Optional[Path] = None,
    allow_silent_audio: bool = False,
    targets: Optional[List[str]] = None,
    locales: Optional[List[str]] = None,
) -> Dict[str, Any]:
    # Studio saves and export publication share this lock; external writers are
    # also detected by the snapshot checks before verification is published.
    with contract.WRITE_LOCK:
        return _run_validation(
            repo_root, config_path, artifacts_dir,
            allow_silent_audio=allow_silent_audio, targets=targets, locales=locales,
        )


def _run_validation(
    repo_root,
    config_path,
    artifacts_dir,
    allow_silent_audio: bool = False,
    targets=None,
    locales=None,
):
    """Validate all assets in artifacts against App Store rules, with zero network dependencies."""
    from configuration_layers import discover_config_path
    cfg_file = discover_config_path(repo_root, config_path)
    if not cfg_file.exists():
        raise FileNotFoundError(f"Configuration file not found: {cfg_file}")

    config_bytes = cfg_file.read_bytes()
    config_hash = contract.digest(config_bytes)
    config = json.loads(config_bytes)
    art_dir = artifacts_dir or (repo_root / "artifacts")
    output_hashes = {str(path.relative_to(art_dir)): compute_sha256(path)
                     for pattern in ('**/*.png', '**/*.mp4') for path in art_dir.glob(pattern)}

    errors: List[str] = []
    if config.get("previewVideo", {}).get("enabled"):
        try:
            preview_locales(config)
        except ValueError as error:
            errors.append(str(error))
    try:
        _validate_declared_preview_locales(config)
    except ValueError as error:
        if str(error) not in errors:
            errors.append(str(error))
    asset_records: Dict[str, Any] = {}

    expected = declared_screenshots(config, targets=targets, locales=locales)
    if not expected:
        errors.append("Configuration must declare at least one screenshot")
    for name in expected:
        if not (art_dir / name).is_file():
            errors.append(f"Missing declared screenshot: {name}")
    sources, input_errors = contract.input_hashes(repo_root, config, targets=targets, locales=locales)
    capture_sources = sources.copy()
    errors.extend(input_errors)
    import asc_display_types
    import video_engine
    preview = config.get("previewVideo", {}) or {}
    preview_entries = video_engine.resolve_preview_entries(config, targets=targets, locales=locales)
    preview_entries_by_path = {entry["logical_path"]: entry for entry in preview_entries}
    story_outputs = {}
    for entry in preview_entries:
        if "previewStory" in config:
            from preview_story import plan_for_entry
            from preview_take import source_hashes
            try:
                story = plan_for_entry(config, entry)
                if story:
                    story_outputs[entry["logical_path"]] = story
                    sources.update(source_hashes(repo_root, story))
            except (OSError, ValueError) as error:
                errors.append(str(error))
        src = entry["config"].get("source")
        if src and (repo_root / src).is_file():
            sources[str(src)] = compute_sha256(repo_root / src)
        audio_src = entry["config"].get("audioSource") or entry["config"].get("audio_source")
        if audio_src and (repo_root / audio_src).is_file():
            sources[str(audio_src)] = compute_sha256(repo_root / audio_src)
    evidence_file = art_dir / '.export-evidence.json'
    evidence_hash = compute_sha256(evidence_file) if evidence_file.is_file() else None
    if config.get('studio', {}).get('requireExportEvidence'):
        evidence_file = art_dir / '.export-evidence.json'
        try:
            evidence = json.loads(evidence_file.read_text())
        except (OSError, ValueError):
            evidence = {}
        for name in expected:
            record = evidence.get(name, {})
            output = art_dir / name
            locale, target, _ = name.split('/')
            scoped_sources, _ = contract.input_hashes(repo_root, config, [target], [locale])
            if (record.get('config_hash') != config_hash
                or record.get('source_hashes') != scoped_sources
                or not output.is_file() or record.get('sha256') != compute_sha256(output)
                or record.get('render_ready') is not True):
                errors.append(f'Missing or stale render evidence: {name}; export the current project')
    for entry in preview_entries:
        lp = entry["config"]
        source = lp.get("source")
        is_story = entry["logical_path"] in story_outputs
        if not is_story and (not source or not (repo_root / source).is_file()):
            if entry["mode"] == "locale":
                errors.append(f"Enabled previewVideo for {entry['locale']} requires an existing real source recording")
            elif entry["mode"] == "target":
                errors.append(f"Enabled previewVideo for {entry['locale']}/{entry['target']} requires an existing real source recording")
            else:
                errors.append("Enabled previewVideo requires an existing real source recording")
        if not (art_dir / entry["logical_path"]).is_file():
            errors.append(f"Missing declared App Preview: {entry['logical_path']}")
        if (is_story or lp.get("posterRequired")) and not (art_dir / entry["poster_path"]).is_file():
            errors.append(f"Missing declared poster: {entry['poster_path']}")

    slot_counts: Dict[Tuple[str, str], int] = {}
    app_clip_counts: Dict[str, int] = {}
    creative_placement_counts: Dict[Tuple[str, str], int] = {}
    strict_orientation_targets = {
        "app_clip_header",
        "ios_product_page_header",
        "ios_header_search_universal",
        "mac_16_10",
        "google_play_feature_graphic",
    }

    active_locales = list(locales if locales is not None else config.get("project", {}).get("locales", ["en-US"]))
    active_targets = list(targets if targets is not None else config.get("targets", ["iphone_6_9"]))
    if "ios_header_search_universal" in active_targets and (
        "ios_product_page_header" in active_targets or "ios_search_results" in active_targets
    ):
        errors.append(
            "Universal target 'ios_header_search_universal' cannot be combined with dedicated "
            "'ios_product_page_header' or 'ios_search_results' targets in the same scope"
        )
    for locale in active_locales:
        for target_name in active_targets:
            if target_name in asc_display_types.IOS_CREATIVE_ASSET_TARGETS:
                for card in contract.cards_for_target(config, target_name):
                    resolved, _ = contract.resolve_card(config, card, target_name, locale)
                    for violation in contract.check_creative_copy_compliance(
                        resolved.get("headline"),
                        resolved.get("subheadline"),
                        badges=resolved.get("badges"),
                    ):
                        errors.append(f"{locale}/{target_name}/{card['id']}: {violation}")

    print("🔍 Running Zero-Network Apple Store Verification...")

    # Iterate over all PNG files in artifacts
    png_files = list(art_dir.glob("**/*.png"))
    for png in png_files:
        rel = png.relative_to(art_dir)
        size_bytes = png.stat().st_size
        sha = compute_sha256(png)
        target_key = next((match_target_spec(p) for p in rel.parts if match_target_spec(p)), None)
        is_creative_asset = (
            target_key in asc_display_types.IOS_CREATIVE_ASSET_TARGETS and "preview" not in rel.parts
        )

        # 1. File size check (500MB for ASC Creative Assets; 10MB for standard screenshots)
        max_png_bytes = 500 * 1024 * 1024 if is_creative_asset else 10 * 1024 * 1024
        if size_bytes > max_png_bytes:
            limit_label = "500MB" if is_creative_asset else "10MB"
            errors.append(f"File exceeds {limit_label} limit: {rel} ({size_bytes / 1024 / 1024:.2f}MB)")

        # 2. Dimensions and Alpha check
        try:
            w, h, has_alpha = read_image_meta(png)
            allow_alpha = (
                False
                if is_creative_asset
                else (config.get("project", {}).get("allowAlpha", False) or config.get("allowAlpha", False))
            )
            if has_alpha and not allow_alpha:
                errors.append(f"Screenshot contains Alpha channel (Apple requires 24-bit RGB without transparency): {rel}")

            # Match target directory to expected dimensions (skip preview evidence/posters under preview/)
            if target_key and "preview" not in rel.parts:
                expected_spec = TARGET_SPECS[target_key]
                exp_w, exp_h = expected_spec["width"], expected_spec["height"]
                if target_key == "ios_search_results":
                    if not asc_display_types.is_valid_search_results_dimensions(w, h):
                        errors.append(
                            f"Dimension mismatch for {target_key}: {rel} is {w}x{h}, "
                            "expected 3:2 landscape between 1920x1280 and 3840x2560"
                        )
                elif target_key.endswith("_landscape") or target_key in strict_orientation_targets:
                    if (w, h) != (exp_w, exp_h):
                        errors.append(f"Dimension mismatch for {target_key}: {rel} is {w}x{h}, expected {exp_w}x{exp_h}")
                elif (w, h) != (exp_w, exp_h) and (w, h) != (exp_h, exp_w):
                    errors.append(f"Dimension mismatch for {target_key}: {rel} is {w}x{h}, expected {exp_w}x{exp_h}")
                display_type = asc_display_types.APPLE_SCREENSHOT_TYPES.get(target_key)
                if display_type and len(rel.parts) >= 2:
                    slot_key = (rel.parts[0], display_type)
                    slot_counts[slot_key] = slot_counts.get(slot_key, 0) + 1
                if target_key == "app_clip_header" and len(rel.parts) >= 2:
                    loc_key = rel.parts[0]
                    app_clip_counts[loc_key] = app_clip_counts.get(loc_key, 0) + 1
                if target_key in asc_display_types.IOS_CREATIVE_ASSET_TARGETS and len(rel.parts) >= 2:
                    loc_key = rel.parts[0]
                    for placement_type in asc_display_types.IOS_CREATIVE_PLACEMENT_TYPES[target_key]:
                        cp_key = (loc_key, placement_type)
                        creative_placement_counts[cp_key] = creative_placement_counts.get(cp_key, 0) + 1

            asset_records[str(rel)] = {
                "sha256": sha,
                "width": w,
                "height": h,
                "size_bytes": size_bytes,
                "has_alpha": has_alpha,
            }
        except Exception as e:
            errors.append(f"Failed to inspect image {rel}: {e}")

    for (locale_part, display_type), count in sorted(slot_counts.items()):
        if count > 10:
            errors.append(
                f"ASC screenshot slot {display_type} for {locale_part} has {count} screenshots (Apple maximum is 10)"
            )
    for locale_part, count in sorted(app_clip_counts.items()):
        if count > 1:
            errors.append(
                f"App Clip header for {locale_part} has {count} images (Apple maximum is 1)"
            )
    for (locale_part, placement_type), count in sorted(creative_placement_counts.items()):
        if count > 1:
            errors.append(
                f"ASC creative placement {placement_type} for {locale_part} has {count} images (Apple maximum is 1)"
            )

    preview_slot_counts: Dict[Tuple[str, str], int] = {}
    creative_video_counts: Dict[Tuple[str, str], int] = {}
    for entry in preview_entries:
        if entry["locale"] and entry["target"]:
            if entry["target"] in asc_display_types.IOS_CREATIVE_ASSET_TARGETS:
                for placement_type in asc_display_types.IOS_CREATIVE_PLACEMENT_TYPES[entry["target"]]:
                    ckey = (entry["locale"], placement_type)
                    creative_video_counts[ckey] = creative_video_counts.get(ckey, 0) + 1
                continue
            group = asc_display_types.ASSET_LIBRARY_PLACEMENT_GROUPS.get(entry["target"])
            if group:
                pkey = (entry["locale"], group)
                preview_slot_counts[pkey] = preview_slot_counts.get(pkey, 0) + 1
    for (locale_part, group), count in sorted(preview_slot_counts.items()):
        if count > 3:
            errors.append(
                f"ASC preview slot {group} for {locale_part} has {count} previews (Apple maximum is 3)"
            )
    for (locale_part, placement_type), count in sorted(creative_video_counts.items()):
        if count > 1:
            errors.append(
                f"ASC creative placement {placement_type} for {locale_part} has {count} videos (Apple maximum is 1)"
            )

    # Check videos if present
    mp4_files = list(art_dir.glob("**/*.mp4"))
    for mp4 in mp4_files:
        rel = mp4.relative_to(art_dir)
        size_bytes = mp4.stat().st_size
        sha = compute_sha256(mp4)

        if size_bytes > 500 * 1024 * 1024:
            errors.append(f"Video exceeds 500MB limit: {rel}")

        try:
            from fractions import Fraction
            probe = inspect_video_file(mp4)
            streams = probe.get("streams", [])
            video = next((x for x in streams if x.get("codec_type") == "video"), {})
            audio = next((x for x in streams if x.get("codec_type") == "audio"), {})
            duration = float(probe["format"]["duration"])
            fps = float(Fraction(video["r_frame_rate"]))
            width, height = int(video["width"]), int(video["height"])
            rel_str = str(rel)
            matched_entry = preview_entries_by_path.get(rel_str)
            inferred_target = (
                matched_entry.get("target")
                if matched_entry and matched_entry.get("target")
                else next((match_target_spec(p) for p in rel.parts if match_target_spec(p)), None)
            )
            is_creative_video = inferred_target in asc_display_types.IOS_CREATIVE_VIDEO_TARGETS
            if is_creative_video:
                if video.get("codec_name") != "h264" or (audio and audio.get("codec_name") != "aac"):
                    raise ValueError("Creative asset video requires H.264 video (and AAC if an audio track is present)")
            else:
                if video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
                    raise ValueError("App Preview requires H.264 video and AAC audio")
            if matched_entry:
                v_preview = matched_entry["config"]
                expected_size = (matched_entry["width"], matched_entry["height"])
            else:
                v_preview = preview
                if inferred_target:
                    orientation = v_preview.get("orientation") or (
                        "landscape" if asc_display_types.is_landscape_target(inferred_target) else "portrait"
                    )
                    expected_size = asc_display_types.default_preview_dimensions(
                        inferred_target, orientation=orientation
                    )
                    if v_preview.get("width") is not None or v_preview.get("height") is not None:
                        expected_size = (
                            int(v_preview.get("width", expected_size[0])),
                            int(v_preview.get("height", expected_size[1])),
                        )
                else:
                    targets_list = list(targets if targets is not None else config.get("targets", []))
                    expected_size = video_engine._legacy_preview_dimensions(
                        targets_list,
                        v_preview.get("orientation", "portrait"),
                        v_preview.get("width"),
                        v_preview.get("height"),
                    )
            allow_silent = (
                is_creative_video
                or allow_silent_audio
                or v_preview.get("allowSilentAudio", False)
                or config.get("allowSilentAudio", False)
            )
            loudness = inspect_audio_loudness(mp4) if audio else {}
            if not allow_silent:
                if not shutil.which("ffmpeg"):
                    raise ValueError("ffmpeg is required to inspect App Preview audio loudness")
                if not loudness or "mean_volume" not in loudness:
                    raise ValueError("ffmpeg failed to detect audio loudness in App Preview")
                mean_vol = loudness.get("mean_volume")
                max_vol = loudness.get("max_volume")
                if (mean_vol is not None and mean_vol < -80.0) or (max_vol is not None and max_vol < -80.0):
                    raise ValueError("App Preview audio track is silent (< -80 dB); audible commentary or soundtrack required")
            if is_creative_video:
                valid_fps = abs(fps - 30.0) <= 0.1 or abs(fps - 60.0) <= 0.1
                if not 4.95 <= duration <= 30.05 or not valid_fps:
                    raise ValueError("Creative asset video requires 5-30 seconds at 30 fps or 60 fps")
                if inferred_target == "ios_product_page_header":
                    header_size = asc_display_types.default_preview_dimensions("ios_product_page_header")
                    if (width, height) != header_size:
                        raise ValueError(f"Header video must be {header_size[0]}x{header_size[1]}")
                if inferred_target == "ios_search_results" and not asc_display_types.is_valid_search_results_dimensions(width, height):
                    raise ValueError("Search Results video must use a 3:2 resolution between 1920x1280 and 3840x2560")
                if (width, height) != expected_size:
                    raise ValueError(f"Creative asset video dimensions must be {expected_size}")
            else:
                if not 14.95 <= duration <= 30.05 or not 0 < fps <= 30:
                    raise ValueError("App Preview requires 15-30 seconds and at most 30 fps")
                if (width, height) != expected_size:
                    raise ValueError(f"App Preview dimensions must be {expected_size}")
            timing = story_outputs.get(rel_str, v_preview)
            if abs(fps - float(timing.get("fps", 30))) > .01:
                raise ValueError("App Preview fps differs from configuration")
            if (v_preview.get("enabled") or preview_entries) and abs(duration - float(timing.get("duration", 20))) > .05:
                raise ValueError("App Preview duration differs from configuration")
            v_rec = {"sha256": sha, "type": "video", "size_bytes": size_bytes,
                     "duration": duration, "fps": fps, "width": width, "height": height,
                     "video_codec": video["codec_name"], "audio_codec": audio.get("codec_name", "none")}
            if loudness:
                if "mean_volume" in loudness:
                    v_rec["mean_volume_db"] = loudness["mean_volume"]
                if "max_volume" in loudness:
                    v_rec["max_volume_db"] = loudness["max_volume"]
            asset_records[str(rel)] = v_rec
        except Exception as exc:
            errors.append(f"Failed to validate video {rel}: {exc}")

    poster_records = {k: v for k, v in asset_records.items() if k.endswith("preview/poster.png")}
    for poster_path, poster_record in poster_records.items():
        expected_preview_path = poster_path.removesuffix("poster.png") + "app_preview.mp4"
        preview_record = asset_records.get(expected_preview_path)
        if not preview_record or preview_record.get("type") != "video":
            errors.append(f"Poster requires a validated App Preview: {poster_path}")
        elif (poster_record["width"], poster_record["height"]) != (preview_record["width"], preview_record["height"]):
            errors.append(f"Poster dimensions must match the validated App Preview: {poster_path}")

    # Return probe facts; the lifecycle core owns immutable validation records.
    lock_data = {
        "schema_version": 2,
        "status": "PASS" if not errors else "FAIL",
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(repo_root),
        "config_hash": config_hash,
        "artifacts_dir": str(art_dir.resolve()),
        "config_path": str(cfg_file.resolve()),
        "source_hashes": sources,
        "assets_count": len(asset_records),
        "assets": asset_records,
        "errors": errors,
    }

    try:
        changed = compute_sha256(cfg_file) != config_hash
        current_sources, current_input_errors = contract.input_hashes(repo_root, config, targets=targets, locales=locales)
        changed = changed or current_sources != capture_sources or current_input_errors != input_errors
        changed = changed or any(compute_sha256(contract.local_asset(repo_root, name, config)) != sha
                                  for name, sha in sources.items())
        changed = changed or any(compute_sha256(art_dir / name) != record['sha256']
                                  for name, record in asset_records.items())
        changed = changed or output_hashes != {str(path.relative_to(art_dir)): compute_sha256(path)
            for pattern in ('**/*.png', '**/*.mp4') for path in art_dir.glob(pattern)}
        if config.get('studio', {}).get('requireExportEvidence'):
            changed = changed or (compute_sha256(evidence_file) if evidence_file.is_file() else None) != evidence_hash
    except (OSError, ValueError):
        changed = True
    if changed:
        errors.append('Configuration, sources, outputs or render evidence changed during validation; retry with stable inputs')
        lock_data['status'] = 'FAIL'

    if errors:
        print("❌ Verification FAILED with issues:")
        for err in errors:
            print(f"   - {err}")
    else:
        print(f"✅ Verification PASSED: {len(asset_records)} assets fully compliant with Apple specifications.")

    return lock_data
