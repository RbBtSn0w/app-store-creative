"""App Store screenshot slots, Asset Library placement groups, and App Preview specs."""
from __future__ import annotations

from typing import Any

# ASC display type names accepted by screenshot-sets upload for iOS/iPadOS targets.
IOS_SCREENSHOT_TYPES: dict[str, str] = {
    "iphone_6_9": "IPHONE_69",
    "iphone_6_9_landscape": "IPHONE_69",
    "iphone_6_7": "IPHONE_67",
    "iphone_6_7_landscape": "IPHONE_67",
    "iphone_6_5": "IPHONE_65",
    "iphone_6_5_landscape": "IPHONE_65",
    "iphone_5_5": "IPHONE_55",
    "iphone_5_5_landscape": "IPHONE_55",
    "iphone_duo_outer": "IPHONE_DUO",
    "iphone_duo_outer_landscape": "IPHONE_DUO",
    "iphone_duo_inner": "IPHONE_DUO",
    "iphone_duo_inner_landscape": "IPHONE_DUO",
    "ipad_13": "IPAD_PRO_3GEN_129",
    "ipad_13_landscape": "IPAD_PRO_3GEN_129",
    "ipad_12_9": "IPAD_PRO_129",
    "ipad_12_9_landscape": "IPAD_PRO_129",
}

APPLE_SCREENSHOT_TYPES: dict[str, str] = {
    **IOS_SCREENSHOT_TYPES,
    "mac_16_10": "DESKTOP",
    "watch_ultra": "WATCH_ULTRA",
}

APP_CLIP_TARGETS: frozenset[str] = frozenset({"app_clip_header"})

APP_PREVIEW_UNSUPPORTED_TARGETS: frozenset[str] = frozenset({
    "app_clip_header",
    "watch_ultra",
    "google_play_phone",
    "google_play_tablet_7",
    "google_play_tablet_10",
    "google_play_feature_graphic",
})

IPHONE_DUO_TARGETS: frozenset[str] = frozenset({
    "iphone_duo_outer",
    "iphone_duo_outer_landscape",
    "iphone_duo_inner",
    "iphone_duo_inner_landscape",
})

# Placement groups verified against `asc asset-library specs`.
ASSET_LIBRARY_PLACEMENT_GROUPS: dict[str, str] = {
    "iphone_6_9": "IPHONE_DYNAMIC_ISLAND_LARGE_PROFILE",
    "iphone_6_9_landscape": "IPHONE_DYNAMIC_ISLAND_LARGE_PROFILE",
    "iphone_6_7": "IPHONE_DYNAMIC_ISLAND_LARGE_PROFILE",
    "iphone_6_7_landscape": "IPHONE_DYNAMIC_ISLAND_LARGE_PROFILE",
    "iphone_6_5": "IPHONE_FACE_ID_LARGE_PROFILE",
    "iphone_6_5_landscape": "IPHONE_FACE_ID_LARGE_PROFILE",
    "iphone_5_5": "IPHONE_HOME_BUTTON_LARGE_PROFILE",
    "iphone_5_5_landscape": "IPHONE_HOME_BUTTON_LARGE_PROFILE",
    "iphone_duo_outer": "IPHONE_DUO_PROFILE",
    "iphone_duo_outer_landscape": "IPHONE_DUO_PROFILE",
    "iphone_duo_inner": "IPHONE_DUO_PROFILE",
    "iphone_duo_inner_landscape": "IPHONE_DUO_PROFILE",
    "ipad_13": "IPAD_13_PROFILE",
    "ipad_13_landscape": "IPAD_13_PROFILE",
    "ipad_12_9": "IPAD_129_PROFILE",
    "ipad_12_9_landscape": "IPAD_129_PROFILE",
    "mac_16_10": "MAC_PROFILE",
    "watch_ultra": "WATCH_ULTRA_PROFILE",
}

# Verified App Preview video resolutions per target and orientation.
APP_PREVIEW_SPECS: dict[str, dict[str, tuple[int, int]]] = {
    "iphone_6_9": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_6_9_landscape": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_6_7": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_6_7_landscape": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_6_5": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_6_5_landscape": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_5_5": {"portrait": (1080, 1920), "landscape": (1920, 1080)},
    "iphone_5_5_landscape": {"portrait": (1080, 1920), "landscape": (1920, 1080)},
    "iphone_duo_outer": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_duo_outer_landscape": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_duo_inner": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "iphone_duo_inner_landscape": {"portrait": (886, 1920), "landscape": (1920, 886)},
    "ipad_13": {"portrait": (1200, 1600), "landscape": (1600, 1200)},
    "ipad_13_landscape": {"portrait": (1200, 1600), "landscape": (1600, 1200)},
    "ipad_12_9": {"portrait": (1200, 1600), "landscape": (1600, 1200)},
    "ipad_12_9_landscape": {"portrait": (1200, 1600), "landscape": (1600, 1200)},
    "mac_16_10": {"portrait": (1920, 1080), "landscape": (1920, 1080)},
}


def target_platform(target: str) -> str:
    """Return canonical uppercase platform for a creative target identifier."""
    if target.startswith("mac_"):
        return "MAC_OS"
    if target.startswith("google_play_"):
        return "ANDROID"
    if target.startswith(("iphone_", "ipad_", "watch_")) or target in APP_CLIP_TARGETS:
        return "IOS"
    return "IOS"


def is_landscape_target(target: str) -> bool:
    """Return True when the target canvas is landscape-oriented."""
    return target.endswith("_landscape") or target in (
        "mac_16_10",
        "app_clip_header",
        "google_play_feature_graphic",
    )


def default_preview_dimensions(
    target: str | None,
    orientation: str | None = None,
    *,
    is_mac: bool = False,
) -> tuple[int, int]:
    """Resolve official App Preview (width, height) for a target and orientation."""
    if target and target in APP_PREVIEW_UNSUPPORTED_TARGETS:
        raise ValueError(f"Target '{target}' does not support App Preview videos")
    if target and target in APP_PREVIEW_SPECS:
        resolved_orientation = orientation or ("landscape" if is_landscape_target(target) else "portrait")
        spec = APP_PREVIEW_SPECS[target]
        return spec.get(resolved_orientation, spec["portrait"])
    resolved_orientation = orientation or ("landscape" if is_mac else "portrait")
    if is_mac:
        return (1920, 1080)
    if resolved_orientation == "portrait":
        return (886, 1920)
    return (1920, 886)


def asc_upload_spec(
    target: str,
    role: str = "screenshot",
    upload_method: str | None = None,
) -> dict[str, Any]:
    """Return structured ASC publication guidance for screenshots, previews, or App Clip headers."""
    if target in APP_CLIP_TARGETS:
        return {
            "surface": "app_clip_header",
            "upload_method": "app-clips-header-images",
            "command_hint": "asc app-clips header-images create --localization-id <LOC_ID> --file <FILE>",
            "dimensions": [1800, 1200],
        }
    display_type = APPLE_SCREENSHOT_TYPES.get(target)
    placement_group = ASSET_LIBRARY_PLACEMENT_GROUPS.get(target)
    use_asset_library = (
        upload_method == "asset-library"
        or (upload_method is None and target in IPHONE_DUO_TARGETS)
    )
    if role == "preview" and target in ("iphone_6_9", "iphone_6_9_landscape"):
        preview_display_type = "IPHONE_67"
    else:
        preview_display_type = display_type
    spec: dict[str, Any] = {
        "surface": "asset_library" if use_asset_library else "media_sets",
        "upload_method": "asset-library" if use_asset_library else "screenshot-sets",
        "display_type": preview_display_type if role == "preview" else display_type,
        "placement_group": placement_group,
    }
    if use_asset_library and placement_group:
        spec["asset_library_flags"] = ["--asset-library", "--placement-group", placement_group]
    return spec
