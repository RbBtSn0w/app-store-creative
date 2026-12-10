#!/usr/bin/env python3
"""App Preview video generation engine for App Store Creative v2.0."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import asc_display_types
import produce_app_preview


def probe_video(path: Path) -> Dict[str, Any]:
    """Inspect video file streams and format via ffprobe."""
    try:
        from media_tool_identity import MediaTools
        ffprobe = MediaTools().paths.get("ffprobe", "ffprobe")
    except Exception:
        ffprobe = shutil.which("ffprobe") or "ffprobe"
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def _legacy_preview_dimensions(
    targets_list: List[str],
    orientation: str,
    explicit_width: Any = None,
    explicit_height: Any = None,
) -> tuple[int, int]:
    """Resolve legacy unscoped preview dimensions without breaking universal configs."""
    if len(targets_list) == 1:
        default_w, default_h = asc_display_types.default_preview_dimensions(
            targets_list[0], orientation=orientation
        )
    elif targets_list and all(t.startswith("mac_") for t in targets_list):
        default_w, default_h = (1920, 1080)
    elif targets_list and all(t.startswith("ipad_") for t in targets_list):
        default_w, default_h = asc_display_types.default_preview_dimensions(
            targets_list[0], orientation=orientation
        )
    elif orientation == "portrait":
        default_w, default_h = (886, 1920)
    else:
        is_mac = any(t.startswith("mac_") for t in targets_list)
        default_w, default_h = (1920, 1080 if is_mac else 886)
    return (
        int(explicit_width if explicit_width is not None else default_w),
        int(explicit_height if explicit_height is not None else default_h),
    )


def resolve_preview_entries(
    config: Dict[str, Any],
    targets: Optional[List[str]] = None,
    locales: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Resolve all enabled App Preview entries for a config, optional targets, and locales."""
    preview_cfg = config.get("previewVideo") or {}
    if not isinstance(preview_cfg, dict):
        raise ValueError("Configuration previewVideo must be an object")
    global_enabled = bool(preview_cfg.get("enabled", False))
    localizations = config.get("localizations") or {}
    if not isinstance(localizations, dict):
        localizations = {}

    targets_list = list(targets if targets is not None else config.get("targets", ["iphone_6_9"]))
    project_locales = list(config.get("project", {}).get("locales", ["en-US"]))
    ordered_locales = list(dict.fromkeys([*project_locales, *localizations.keys()]))
    if locales is not None:
        locale_filter = set(locales)
        ordered_locales = [loc for loc in ordered_locales if loc in locale_filter]

    has_target_previews = isinstance(preview_cfg.get("targets"), dict) and bool(preview_cfg.get("targets"))
    has_locale_target_previews = any(
        isinstance(l_cfg, dict)
        and isinstance(l_cfg.get("previewVideo"), dict)
        and isinstance(l_cfg["previewVideo"].get("targets"), dict)
        and bool(l_cfg["previewVideo"]["targets"])
        for l_cfg in localizations.values()
    )

    entries: List[Dict[str, Any]] = []
    if has_target_previews or has_locale_target_previews:
        global_base = {k: v for k, v in preview_cfg.items() if k != "targets"}
        global_targets = preview_cfg.get("targets") if isinstance(preview_cfg.get("targets"), dict) else {}
        for locale in ordered_locales:
            l_cfg = localizations.get(locale, {}) if isinstance(localizations.get(locale), dict) else {}
            l_pv = l_cfg.get("previewVideo", {}) if isinstance(l_cfg.get("previewVideo"), dict) else {}
            locale_base = {k: v for k, v in l_pv.items() if k != "targets"}
            locale_targets = l_pv.get("targets") if isinstance(l_pv.get("targets"), dict) else {}
            if global_targets or locale_targets:
                for target in targets_list:
                    if target not in global_targets and target not in locale_targets:
                        continue
                    g_t = global_targets.get(target, {}) if isinstance(global_targets.get(target), dict) else {}
                    l_t = locale_targets.get(target, {}) if isinstance(locale_targets.get(target), dict) else {}
                    # Precedence: global base < locale base < global target < locale target
                    merged = {**global_base, **locale_base, **g_t, **l_t}
                    allowed_locales = merged.get("locales")
                    if isinstance(allowed_locales, list) and locale not in allowed_locales:
                        continue
                    if not merged.get("enabled", global_enabled):
                        continue
                    orientation = merged.get("orientation") or (
                        "landscape" if asc_display_types.is_landscape_target(target) else "portrait"
                    )
                    default_w, default_h = asc_display_types.default_preview_dimensions(target, orientation=orientation)
                    width = int(merged.get("width", default_w))
                    height = int(merged.get("height", default_h))
                    entries.append({
                        "mode": "target",
                        "key": f"{locale}/{target}",
                        "locale": locale,
                        "target": target,
                        "logical_path": f"{locale}/{target}/preview/app_preview.mp4",
                        "poster_path": f"{locale}/{target}/preview/poster.png",
                        "width": width,
                        "height": height,
                        "config": merged,
                    })
            else:
                merged = {**global_base, **locale_base}
                allowed_locales = merged.get("locales")
                if isinstance(allowed_locales, list) and locale not in allowed_locales:
                    continue
                if not merged.get("enabled", global_enabled):
                    continue
                orientation = merged.get("orientation", "portrait")
                width, height = _legacy_preview_dimensions(
                    targets_list, orientation, merged.get("width"), merged.get("height")
                )
                entries.append({
                    "mode": "locale",
                    "key": locale,
                    "locale": locale,
                    "target": targets_list[0] if len(targets_list) == 1 else None,
                    "logical_path": f"{locale}/preview/app_preview.mp4",
                    "poster_path": f"{locale}/preview/poster.png",
                    "width": width,
                    "height": height,
                    "config": merged,
                })
        return entries

    has_locale_previews = any(
        isinstance(l_cfg, dict) and "previewVideo" in l_cfg for l_cfg in localizations.values()
    )
    if has_locale_previews:
        for locale in ordered_locales:
            l_cfg = localizations.get(locale, {}) if isinstance(localizations.get(locale), dict) else {}
            l_pv = l_cfg.get("previewVideo", {}) if isinstance(l_cfg.get("previewVideo"), dict) else {}
            merged = {**preview_cfg, **l_pv}
            allowed_locales = merged.get("locales")
            if isinstance(allowed_locales, list) and locale not in allowed_locales:
                continue
            if not merged.get("enabled", global_enabled):
                continue
            orientation = merged.get("orientation", "portrait")
            width, height = _legacy_preview_dimensions(
                targets_list, orientation, merged.get("width"), merged.get("height")
            )
            entries.append({
                "mode": "locale",
                "key": locale,
                "locale": locale,
                "target": targets_list[0] if len(targets_list) == 1 else None,
                "logical_path": f"{locale}/preview/app_preview.mp4",
                "poster_path": f"{locale}/preview/poster.png",
                "width": width,
                "height": height,
                "config": merged,
            })
        return entries

    if global_enabled:
        orientation = preview_cfg.get("orientation", "portrait")
        width, height = _legacy_preview_dimensions(
            targets_list, orientation, preview_cfg.get("width"), preview_cfg.get("height")
        )
        entries.append({
            "mode": "global",
            "key": "global",
            "locale": None,
            "target": targets_list[0] if len(targets_list) == 1 else None,
            "logical_path": "preview/app_preview.mp4",
            "poster_path": "preview/poster.png",
            "width": width,
            "height": height,
            "config": dict(preview_cfg),
        })
    return entries


def _resolve_repo_media(repo_root: Path, rel_path: Any, label: str) -> Path:
    """Resolve a managed media file inside *repo_root*, rejecting escapes, absolute paths, and symlinks."""
    if not isinstance(rel_path, str) or not rel_path.strip() or "://" in rel_path or rel_path.startswith("data:"):
        raise ValueError(f"{label} must be a local path inside project root")
    candidate_rel = Path(rel_path)
    if candidate_rel.is_absolute():
        raise ValueError(f"{label} escapes project root: {rel_path}")
    root_resolved = repo_root.resolve()
    current = root_resolved
    for part in candidate_rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"{label} cannot be a symlink: {rel_path}")
    resolved = (root_resolved / candidate_rel).resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ValueError(f"{label} escapes project root: {rel_path}")
    return resolved


def produce_preview_from_config(
    repo_root: Path,
    config_path: Optional[Path] = None,
    output_dir: Optional[Path] = None,
    locales: Optional[List[str]] = None,
    targets: Optional[List[str]] = None,
    *,
    cache_root: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Produce Apple-compliant App Preview video(s) from creative.config.json."""
    from configuration_layers import discover_config_path
    cfg_file = discover_config_path(repo_root, config_path)
    if not cfg_file.exists():
        return None

    config = json.loads(cfg_file.read_text())
    out_root = output_dir or (repo_root / "artifacts")
    entries = resolve_preview_entries(config, targets=targets, locales=locales)
    if not entries:
        return None

    def _produce_single(entry: Dict[str, Any]) -> Dict[str, Any]:
        p_cfg = entry["config"]
        logical_path = entry["logical_path"]
        target_out = out_root / logical_path
        if not target_out.resolve().is_relative_to(out_root.resolve()):
            raise ValueError("Preview output path escapes output directory")

        if "previewStory" in config:
            from preview_story import plan_for_entry
            story = plan_for_entry(config, entry)
            if story:
                from preview_story_media import render
                return render(repo_root, entry, story, target_out, cache_root=cache_root)

        src_rel = p_cfg.get("source")
        if not src_rel:
            raise ValueError("Enabled previewVideo requires a real source recording")

        src_path = _resolve_repo_media(repo_root, src_rel, "Preview source")
        if not src_path.is_file():
            raise FileNotFoundError(f"Source video not found: {src_path}")

        try:
            probe = probe_video(src_path)
            streams = probe.get("streams", [])
            has_audio = any(s.get("codec_type") == "audio" for s in streams)
        except (OSError, subprocess.CalledProcessError, ValueError) as exc:
            print(f"⚠️ Could not probe audio stream in {src_path.name}: {exc}", file=sys.stderr)
            has_audio = False

        audio_src_rel = p_cfg.get("audioSource") or p_cfg.get("audio_source")
        audio_src_path = _resolve_repo_media(repo_root, audio_src_rel, "Preview audioSource") if audio_src_rel else None
        if audio_src_path and not audio_src_path.is_file():
            raise FileNotFoundError(f"Audio source not found: {audio_src_path}")

        duration = float(p_cfg.get("duration", 20))
        fps = float(p_cfg.get("fps", 30))
        width = int(entry["width"])
        height = int(entry["height"])
        default_fit = "blur_pad" if entry.get("target") in asc_display_types.IOS_CREATIVE_ASSET_TARGETS else "pad"
        fit_mode = p_cfg.get("fitMode") or p_cfg.get("fit_mode") or default_fit

        target_out.parent.mkdir(parents=True, exist_ok=True)

        contract = {
            "width": width,
            "height": height,
            "fps": fps,
            "duration": duration,
            "segments": [
                {
                    "path": str(src_path.resolve()),
                    "duration": duration,
                    "has_audio": has_audio,
                }
            ],
        }
        if fit_mode != "pad" or "fitMode" in p_cfg or "fit_mode" in p_cfg:
            contract["fit_mode"] = fit_mode
        if audio_src_path:
            contract["audio_source"] = str(audio_src_path)

        print(f"🎬 Producing App Preview video ({width}x{height} @ {fps}fps, {duration}s) -> {logical_path}...", file=sys.stderr)
        receipt = target_out.with_suffix(".receipt.json")
        frames = target_out.with_suffix(".frames.png")
        try:
            result = produce_app_preview.execute(contract, target_out, receipt, frames)
        except subprocess.CalledProcessError as error:
            diagnostic = error.stderr or error.stdout or "No encoder diagnostic output"
            if isinstance(diagnostic, bytes):
                diagnostic = diagnostic.decode("utf-8", errors="replace")
            raise RuntimeError(f"App Preview encoder failed ({error.returncode}): {diagnostic[-4096:]}") from error
        return {
            "path": str(target_out),
            "probe": result["output"]["probe"],
            "receipt_path": str(receipt),
            "frames_path": str(frames),
            "logical_path": logical_path,
            "target": entry["target"],
            "locale": entry["locale"],
        }

    if len(entries) == 1 and entries[0]["mode"] == "global":
        return _produce_single(entries[0])

    videos = {}
    for entry in entries:
        videos[entry["key"]] = _produce_single(entry)
    first = next(iter(videos.values()))
    return {
        "path": first["path"],
        "probe": first["probe"],
        "receipt_path": first["receipt_path"],
        "frames_path": first["frames_path"],
        "logical_path": first["logical_path"],
        "videos": videos,
    }
