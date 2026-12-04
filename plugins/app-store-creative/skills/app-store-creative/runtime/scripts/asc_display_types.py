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

IOS_CREATIVE_PLACEMENT_TYPES: dict[str, tuple[str, ...]] = {
    "ios_product_page_header": ("PRODUCT_PAGE_HEADER_ASSET",),
    "ios_search_results": ("APP_STORE_SEARCH_RESULTS_ASSET",),
    "ios_header_search_universal": ("PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"),
}

IOS_CREATIVE_ASSET_TARGETS: frozenset[str] = frozenset(IOS_CREATIVE_PLACEMENT_TYPES)

IOS_CREATIVE_VIDEO_TARGETS: frozenset[str] = frozenset({
    "ios_product_page_header",
    "ios_search_results",
})

# Official Apple Creative Assets Art Safe Area coordinates (physical pixels).
CREATIVE_SAFE_AREAS: dict[str, dict[str, int]] = {
    "ios_product_page_header": {
        "x": 1097,
        "y": 493,
        "width": 1646,
        "height": 661,
        "canvas_width": 3840,
        "canvas_height": 1646,
    },
    "ios_search_results": {
        "x": 836,
        "y": 765,
        "width": 2168,
        "height": 1030,
        "canvas_width": 3840,
        "canvas_height": 2560,
    },
    "ios_header_search_universal": {
        "x": 1921,
        "y": 660,
        "width": 1402,
        "height": 962,
        "canvas_width": 5244,
        "canvas_height": 2950,
    },
}

APP_PREVIEW_UNSUPPORTED_TARGETS: frozenset[str] = frozenset({
    "app_clip_header",
    "ios_header_search_universal",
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
    "ios_product_page_header": "DEFAULT_PROFILE",
    "ios_search_results": "DEFAULT_PROFILE",
    "ios_header_search_universal": "DEFAULT_PROFILE",
}

# Verified App Preview & Creative Asset video resolutions per target and orientation.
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
    "ios_product_page_header": {"portrait": (3840, 1646), "landscape": (3840, 1646)},
    "ios_search_results": {"portrait": (3840, 2560), "landscape": (3840, 2560)},
    "mac_16_10": {"portrait": (1920, 1080), "landscape": (1920, 1080)},
}


def target_platform(target: str) -> str:
    """Return canonical uppercase platform for a creative target identifier."""
    if target.startswith("mac_"):
        return "MAC_OS"
    if target.startswith("google_play_"):
        return "ANDROID"
    if (
        target.startswith(("iphone_", "ipad_", "watch_"))
        or target in APP_CLIP_TARGETS
        or target in IOS_CREATIVE_ASSET_TARGETS
    ):
        return "IOS"
    return "IOS"


def is_landscape_target(target: str) -> bool:
    """Return True when the target canvas is landscape-oriented."""
    return (
        target.endswith("_landscape")
        or target in IOS_CREATIVE_ASSET_TARGETS
        or target in (
            "mac_16_10",
            "app_clip_header",
            "google_play_feature_graphic",
        )
    )


def default_preview_dimensions(
    target: str | None,
    orientation: str | None = None,
    *,
    is_mac: bool = False,
) -> tuple[int, int]:
    """Resolve official App Preview (width, height) for a target and orientation."""
    if target and target in APP_PREVIEW_UNSUPPORTED_TARGETS:
        raise ValueError(f"Target '{target}' does not support App Preview or creative videos")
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


def is_valid_search_results_dimensions(width: int, height: int) -> bool:
    """Return True when (width, height) satisfies ASC 3:2 Search Results bounds (1920x1280..3840x2560)."""
    return 1920 <= width <= 3840 and 1280 <= height <= 2560 and width * 2 == height * 3


def asc_upload_spec(
    target: str,
    role: str = "screenshot",
    upload_method: str | None = None,
) -> dict[str, Any]:
    """Return structured ASC publication guidance for screenshots, previews, App Clip, or Creative Assets."""
    if target in APP_CLIP_TARGETS:
        return {
            "surface": "app_clip_header",
            "upload_method": "app-clips-header-images",
            "command_hint": "asc app-clips header-images create --localization-id <LOC_ID> --file <FILE>",
            "dimensions": [1800, 1200],
        }
    if target in IOS_CREATIVE_ASSET_TARGETS:
        if role == "preview" and target not in IOS_CREATIVE_VIDEO_TARGETS:
            raise ValueError(f"Target '{target}' does not support creative video assets")
        placements = list(IOS_CREATIVE_PLACEMENT_TYPES[target])
        item_type = "appAssetLibraryVideos" if role == "preview" else "appAssetLibraryImages"
        media_subcmd = "videos" if role == "preview" else "images"
        media_flag = "--video-id" if role == "preview" else "--image-id"
        swap_steps = [
            (
                f"asc localizations placements swap --localization-id <LOC_ID> {media_flag} <ASSET_ID> "
                f"--placement-type {ptype} --placement-id "
                + ("<OLD_PLACEMENT_ID>" if len(placements) == 1 else f"<OLD_{ptype}_PLACEMENT_ID>")
                + " --confirm"
            )
            for ptype in placements
        ]
        return {
            "surface": "creative_assets",
            "upload_method": "asset-library-manifest",
            "asset_category": "CREATIVE_ASSETS",
            "placement_group": "DEFAULT_PROFILE",
            "placement_types": placements,
            "standalone_review_item_type": item_type,
            "safe_area": CREATIVE_SAFE_AREAS[target],
            "command_hint": (
                "asc asset-library manifest apply --app <APP_ID> --version-id <VERSION_ID> "
                "--manifest creative-assets.manifest.json --journal creative-assets.receipt.json --confirm"
            ),
            "standalone_swap_hint": (
                f"asc asset-library {media_subcmd} upload --library-id <LIBRARY_ID> --file <FILE> && "
                + " && ".join(swap_steps)
                + f" && asc review items-add --submission <SUBMISSION_ID> --item-type {item_type} --item-id <ASSET_ID>"
            ),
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
