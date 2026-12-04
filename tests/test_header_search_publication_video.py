import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = (
    Path(__file__).resolve().parent.parent
    / "plugins"
    / "app-store-creative"
    / "skills"
    / "app-store-creative"
    / "runtime"
    / "scripts"
)
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import artifact_lifecycle
import asc_observation_adapter
import companion_generator
import publication_lifecycle
import validator
import video_engine
from test_header_search_contracts import _base_config, _make_rgb_png


def _encode_test_mp4(
    path: Path,
    width: int,
    height: int,
    fps: int,
    duration: float,
    *,
    with_audio: bool = False,
    color: str = "#112244",
) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("ffmpeg is required for creative video tests")
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={width}x{height}:r={fps}:d={duration}",
    ]
    if with_audio:
        cmd += [
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=channel_layout=stereo:sample_rate=48000:d={duration}",
            "-c:a",
            "aac",
            "-shortest",
        ]
    cmd += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-t",
        str(duration),
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


class TestHeaderSearchVideoAndManifest(unittest.TestCase):
    def test_validator_accepts_5_to_30s_60fps_silent_creative_videos_and_rejects_short_clips(self):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg and ffprobe required")

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir)
            src_vid = repo / "captures" / "header_loop.mp4"
            _encode_test_mp4(src_vid, 1920, 1080, 60, 8.0, with_audio=False)

            cfg = _base_config()
            cfg["previewVideo"] = {
                "targets": {
                    "ios_product_page_header": {
                        "enabled": True,
                        "source": "captures/header_loop.mp4",
                        "fps": 60,
                        "duration": 6,
                        "posterFrameTimeCode": "00:00:02:00",
                    },
                    "ios_search_results": {
                        "enabled": True,
                        "source": "captures/header_loop.mp4",
                        "fps": 30,
                        "duration": 8,
                        "width": 1920,
                        "height": 1280,
                    },
                }
            }
            (repo / "creative.config.json").write_text(json.dumps(cfg), encoding="utf-8")

            art = repo / "artifacts"
            (art / "en-US" / "iphone_6_9").mkdir(parents=True)
            (art / "en-US" / "ios_product_page_header").mkdir(parents=True)
            (art / "en-US" / "ios_search_results").mkdir(parents=True)
            (art / "en-US" / "iphone_6_9" / "01-hero.png").write_bytes(_make_rgb_png(1320, 2868))
            (art / "en-US" / "iphone_6_9" / "02-sync.png").write_bytes(_make_rgb_png(1320, 2868))
            (art / "en-US" / "ios_product_page_header" / "00-header.png").write_bytes(_make_rgb_png(3840, 1646))
            (art / "en-US" / "ios_search_results" / "00-search.png").write_bytes(_make_rgb_png(3840, 2560))

            # 6s @ 60fps trackless creative header video + 8s @ 30fps silent AAC search video
            _encode_test_mp4(
                art / "en-US" / "ios_product_page_header" / "preview" / "app_preview.mp4",
                3840,
                1646,
                60,
                6.0,
                with_audio=False,
            )
            _encode_test_mp4(
                art / "en-US" / "ios_search_results" / "preview" / "app_preview.mp4",
                1920,
                1280,
                30,
                8.0,
                with_audio=True,
            )

            res = validator.run_validation(repo, repo / "creative.config.json", art, allow_silent_audio=False)
            self.assertEqual(res["status"], "PASS", res["errors"])

            # Under 5s (e.g. 3s) must fail ASC creative video bounds (PT5S..PT30S)
            cfg["previewVideo"]["targets"]["ios_product_page_header"]["duration"] = 3
            (repo / "creative.config.json").write_text(json.dumps(cfg), encoding="utf-8")
            _encode_test_mp4(
                art / "en-US" / "ios_product_page_header" / "preview" / "app_preview.mp4",
                3840,
                1646,
                60,
                3.0,
                with_audio=False,
            )
            res_short = validator.run_validation(repo, repo / "creative.config.json", art)
            self.assertEqual(res_short["status"], "FAIL")
            self.assertTrue(any("5-30 seconds" in e for e in res_short["errors"]), res_short["errors"])

    def test_validator_rejects_mismatched_header_video_size_even_if_configured(self):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg and ffprobe required")

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir)
            src_vid = repo / "captures" / "header_loop.mp4"
            _encode_test_mp4(src_vid, 1920, 1080, 60, 6.0, with_audio=False)

            cfg = {
                "project": {"id": "demo-app", "name": "Demo App", "bundleId": "com.example.demo", "locales": ["en-US"]},
                "targets": ["ios_product_page_header"],
                "cards": [{"id": "00-header", "headline": "Hero", "targets": ["ios_product_page_header"]}],
                "previewVideo": {
                    "targets": {
                        "ios_product_page_header": {
                            "enabled": True,
                            "source": "captures/header_loop.mp4",
                            "fps": 60,
                            "duration": 6,
                            "width": 1920,
                            "height": 1080,
                        }
                    }
                },
            }
            (repo / "creative.config.json").write_text(json.dumps(cfg), encoding="utf-8")
            art = repo / "artifacts"
            (art / "en-US" / "ios_product_page_header").mkdir(parents=True)
            (art / "en-US" / "ios_product_page_header" / "00-header.png").write_bytes(_make_rgb_png(3840, 1646))
            _encode_test_mp4(
                art / "en-US" / "ios_product_page_header" / "preview" / "app_preview.mp4",
                1920,
                1080,
                60,
                6.0,
                with_audio=False,
            )
            res = validator.run_validation(repo, repo / "creative.config.json", art)
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(any("Header video must be 3840x1646" in e for e in res["errors"]), res["errors"])

    def test_publication_assets_and_manifest_handle_video_precedence_and_unscoped_previews(self):
        cfg = _base_config()
        cfg["targets"] = ["ios_product_page_header"]
        cfg["cards"] = [{"id": "00-header", "headline": "Hero", "targets": ["ios_product_page_header"]}]
        cfg["previewVideo"] = {"enabled": True, "source": "captures/h.mp4", "posterFrameTimeCode": "00:00:02:00"}

        # Locale-scoped preview replaces creative screenshot in BOTH manifest and publication_assets()
        manifest_loc = {
            "assets": [
                {"path": "media/en-US/ios_product_page_header/00-header.png", "artifact_id": "s1", "role": "screenshot", "sha256": "1" * 64},
                {"path": "media/en-US/preview/app_preview.mp4", "artifact_id": "v1", "role": "preview", "sha256": "2" * 64},
                {"path": "media/en-US/preview/poster.png", "artifact_id": "p1", "role": "poster", "sha256": "3" * 64},
            ]
        }
        pub_assets = publication_lifecycle.publication_assets(manifest_loc, cfg)
        self.assertEqual([a["artifact_id"] for a in pub_assets], ["v1", "p1"])
        self.assertEqual(pub_assets[0]["surface"], "creative_assets")
        self.assertEqual(pub_assets[0]["placement_types"], ["PRODUCT_PAGE_HEADER_ASSET"])

        cm_loc = publication_lifecycle.compile_creative_asset_manifest(manifest_loc, cfg)
        self.assertEqual(
            cm_loc["entries"],
            [{"locale": "en-US", "file": "media/en-US/preview/app_preview.mp4", "placementType": "PRODUCT_PAGE_HEADER_ASSET", "previewFrameTimeCode": "00:00:02:00"}],
        )

        # Global preview expands to all project locales when unambiguous
        cfg_multi = json.loads(json.dumps(cfg))
        cfg_multi["project"]["locales"] = ["en-US", "zh-Hans"]
        manifest_glob = {
            "assets": [
                {"path": "media/preview/app_preview.mp4", "artifact_id": "vg", "role": "preview", "sha256": "4" * 64},
            ]
        }
        cm_glob = publication_lifecycle.compile_creative_asset_manifest(manifest_glob, cfg_multi)
        self.assertEqual(
            [e["locale"] for e in cm_glob["entries"]],
            ["en-US", "zh-Hans"],
        )

    def test_creative_asset_facts_universal_shared_media_unfinished_delivery_and_cpp_scope(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        # 1) Universal asset sharing one image_id across 2 placement resources is accepted by media_id lookup,
        # while duplicate placement IDs still fail.
        univ_resp = json.dumps(
            {
                "data": [
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_univ_hdr",
                        "attributes": {"placementType": "PRODUCT_PAGE_HEADER_ASSET", "state": "ACTIVE"},
                        "relationships": {"image": {"data": {"type": "appAssetLibraryImages", "id": "img_univ"}}},
                    },
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_univ_srch",
                        "attributes": {"placementType": "APP_STORE_SEARCH_RESULTS_ASSET", "state": "ACTIVE"},
                        "relationships": {"image": {"data": {"type": "appAssetLibraryImages", "id": "img_univ"}}},
                    },
                ],
                "included": [
                    {
                        "type": "appAssetLibraryImages",
                        "id": "img_univ",
                        "attributes": {"state": "PREPARE_FOR_SUBMISSION", "imageAsset": {"width": 5244, "height": 2950}},
                    }
                ],
                "links": {"self": "https://api.appstoreconnect.apple.com/v1/appStoreVersionLocalizations/loc-1/placements"},
            }
        ).encode("utf-8")
        univ_plan = {
            "id": "pub_u",
            "target": {"app_id": "123", "version_id": "v1", "platform": "IOS", "bundle_id": "com.example.demo"},
            "assets": [
                {
                    "path": "releases/r1/media/en-US/ios_header_search_universal/00-u.png",
                    "artifact_id": "art_u",
                    "role": "screenshot",
                    "surface": "creative_assets",
                    "placement_types": ["PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"],
                    "sha256": "a" * 64,
                }
            ],
        }
        obs = asc_observation_adapter.screenshot_observations(
            univ_plan,
            univ_resp,
            {
                "target": univ_plan["target"],
                "artifact_id": "art_u",
                "localization_id": "loc-1",
                "remote_id": "img_univ",
                "observed_at": now_iso,
                "evidence_reference": "asc:localizations-placements:en-US",
            },
        )
        self.assertEqual({o["gate"]: o["facts"] for o in obs}["media"], {"image_width": 5244, "image_height": 2950})

        # 2) Unfinished assetDeliveryState=PROCESSING takes precedence over videoDeliveryState=COMPLETE
        unfinished_facts = asc_observation_adapter.creative_asset_facts(
            {
                "data": [
                    {
                        "type": "appAssetLibraryVideos",
                        "id": "vid_proc",
                        "attributes": {
                            "assetDeliveryState": {"state": "PROCESSING"},
                            "videoDeliveryState": {"state": "COMPLETE"},
                        },
                    }
                ],
                "versionLocalizationId": "loc-1",
            },
            "loc-1",
            "vid_proc",
            expected_role="preview",
        )
        self.assertEqual(unfinished_facts["processing"]["processing_state"], "PROCESSING")

        # 3) Mismatched CPP localization_id is rejected BEFORE Asset Library dispatch
        cpp_plan = {
            "id": "pub_cpp",
            "target": {
                "kind": "customProductPageVersion",
                "app_id": "123",
                "page_id": "p1",
                "page_version_id": "pv1",
                "cpp_localization_id": "cpp-loc-A",
                "platform": "IOS",
                "locale": "en-US",
                "target": "ios_product_page_header",
                "display_type": "CREATIVE_ASSETS",
                "plan_digest": "d" * 64,
                "set_ids": {"PRODUCT_PAGE_HEADER_ASSET": "s1"},
                "bundle_id": "com.example.demo",
            },
            "assets": [
                {
                    "path": "releases/r1/media/en-US/ios_product_page_header/00-h.png",
                    "artifact_id": "art_cpp_h",
                    "role": "screenshot",
                    "surface": "creative_assets",
                    "placement_types": ["PRODUCT_PAGE_HEADER_ASSET"],
                    "sha256": "c" * 64,
                }
            ],
        }
        wrong_cpp_resp = json.dumps(
            {
                "data": [
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_cpp",
                        "attributes": {"placementType": "PRODUCT_PAGE_HEADER_ASSET"},
                        "relationships": {"image": {"data": {"type": "appAssetLibraryImages", "id": "img_cpp"}}},
                    }
                ],
                "included": [{"type": "appAssetLibraryImages", "id": "img_cpp", "attributes": {"state": "PREPARE_FOR_SUBMISSION"}}],
                "links": {"self": "https://api.appstoreconnect.apple.com/v1/appCustomProductPageLocalizations/cpp-loc-B/placements"},
            }
        ).encode("utf-8")
        with self.assertRaisesRegex(ValueError, "CPP evidence localization differs"):
            asc_observation_adapter.screenshot_observations(
                cpp_plan,
                wrong_cpp_resp,
                {
                    "target": cpp_plan["target"],
                    "artifact_id": "art_cpp_h",
                    "localization_id": "cpp-loc-B",
                    "remote_id": "pl_cpp",
                    "observed_at": now_iso,
                    "evidence_reference": "asc:cpp:loc-B",
                },
            )

    def test_compile_creative_asset_manifest_prioritizes_video_and_deduplicates_universal(self):
        cfg = _base_config()
        cfg["previewVideo"] = {
            "targets": {
                "ios_product_page_header": {
                    "enabled": True,
                    "source": "captures/h.mp4",
                    "posterFrameTimeCode": "00:00:02:00",
                }
            }
        }
        manifest = {
            "assets": [
                {"path": "media/en-US/iphone_6_9/01-hero.png", "artifact_id": "a1", "role": "screenshot", "sha256": "1" * 64},
                {"path": "media/en-US/ios_product_page_header/00-header.png", "artifact_id": "a2", "role": "screenshot", "sha256": "2" * 64},
                {"path": "media/en-US/ios_product_page_header/preview/app_preview.mp4", "artifact_id": "a3", "role": "preview", "sha256": "3" * 64},
                {"path": "media/en-US/ios_search_results/00-search.png", "artifact_id": "a4", "role": "screenshot", "sha256": "4" * 64},
            ]
        }
        compiled = publication_lifecycle.compile_creative_asset_manifest(manifest, cfg)
        self.assertEqual(compiled["schemaVersion"], 1)
        self.assertEqual(
            compiled["entries"],
            [
                {
                    "locale": "en-US",
                    "file": "media/en-US/ios_product_page_header/preview/app_preview.mp4",
                    "placementType": "PRODUCT_PAGE_HEADER_ASSET",
                    "previewFrameTimeCode": "00:00:02:00",
                },
                {
                    "locale": "en-US",
                    "file": "media/en-US/ios_search_results/00-search.png",
                    "placementType": "APP_STORE_SEARCH_RESULTS_ASSET",
                },
            ],
        )

        guidance = publication_lifecycle.asc_delivery_guidance(manifest, cfg, {"platform": "IOS"})
        self.assertIn("creative_manifest", guidance)
        self.assertEqual(guidance["creative_manifest"], compiled)

        # Universal 5244x2950 asset populates BOTH placement slots from a single file
        univ_cfg = {
            "project": {"id": "demo", "name": "Demo", "bundleId": "com.example.demo", "locales": ["en-US"]},
            "targets": ["ios_header_search_universal"],
            "cards": [{"id": "00-univ", "headline": "Hero", "targets": ["ios_header_search_universal"]}],
        }
        univ_manifest = {
            "assets": [
                {"path": "media/en-US/ios_header_search_universal/00-univ.png", "artifact_id": "u1", "role": "screenshot", "sha256": "5" * 64}
            ]
        }
        univ_compiled = publication_lifecycle.compile_creative_asset_manifest(univ_manifest, univ_cfg)
        self.assertEqual(
            univ_compiled["entries"],
            [
                {
                    "locale": "en-US",
                    "file": "media/en-US/ios_header_search_universal/00-univ.png",
                    "placementType": "PRODUCT_PAGE_HEADER_ASSET",
                },
                {
                    "locale": "en-US",
                    "file": "media/en-US/ios_header_search_universal/00-univ.png",
                    "placementType": "APP_STORE_SEARCH_RESULTS_ASSET",
                },
            ],
        )

    def test_asc_observation_adapter_normalizes_asset_library_creative_placements(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        md5_hex = hashlib.md5(b"header-bytes").hexdigest()
        plan = {
            "id": "pub1",
            "target": {"app_id": "123", "version_id": "v1", "platform": "IOS", "bundle_id": "com.example.demo"},
            "assets": [
                {
                    "path": "releases/r1/media/en-US/ios_product_page_header/00-header.png",
                    "artifact_id": "art_header_1",
                    "role": "screenshot",
                    "surface": "creative_assets",
                    "placement_types": ["PRODUCT_PAGE_HEADER_ASSET"],
                    "sha256": "a" * 64,
                    "source_checksum": md5_hex,
                }
            ],
        }
        asc_response = json.dumps(
            {
                "data": [
                    {
                        "type": "appAssetPlacements",
                        "id": "pl_1",
                        "attributes": {
                            "placementType": "PRODUCT_PAGE_HEADER_ASSET",
                            "placementGroup": "DEFAULT_PROFILE",
                        },
                        "relationships": {
                            "appStoreVersionLocalization": {"data": {"type": "appStoreVersionLocalizations", "id": "loc_en"}},
                            "image": {"data": {"type": "appAssetLibraryImages", "id": "img_99"}},
                        },
                    }
                ],
                "included": [
                    {
                        "type": "appAssetLibraryImages",
                        "id": "img_99",
                        "attributes": {
                            "sourceFileChecksum": md5_hex,
                            "assetDeliveryState": {"state": "COMPLETE"},
                            "imageAsset": {"width": 3840, "height": 1646},
                        },
                    }
                ],
            }
        ).encode("utf-8")
        scope = {
            "target": plan["target"],
            "artifact_id": "art_header_1",
            "localization_id": "loc_en",
            "remote_id": "pl_1",
            "observed_at": now_iso,
            "evidence_reference": "receipts/placements-en.json",
        }
        observations = asc_observation_adapter.screenshot_observations(plan, asc_response, scope)
        by_gate = {obs["gate"]: obs["facts"] for obs in observations}
        self.assertEqual(by_gate["upload"], {"found": True, "source_checksum": md5_hex})
        self.assertEqual(by_gate["processing"], {"processing_state": "COMPLETE"})
        self.assertEqual(by_gate["media"], {"image_width": 3840, "image_height": 1646})

    def test_asc_observation_adapter_handles_live_app_asset_library_placements_shape(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        plan = {
            "id": "pub2",
            "target": {"app_id": "6824233035", "version_id": "v1", "platform": "IOS", "bundle_id": "me.rbbtsn0w.KeyTales"},
            "assets": [
                {
                    "path": "releases/r1/media/en-US/ios_product_page_header/07-store-header.png",
                    "artifact_id": "art_h2",
                    "role": "screenshot",
                    "surface": "creative_assets",
                    "placement_types": ["PRODUCT_PAGE_HEADER_ASSET"],
                    "sha256": "b" * 64,
                },
                {
                    "path": "releases/r1/media/en-US/ios_search_results/preview/app_preview.mp4",
                    "artifact_id": "art_v2",
                    "role": "preview",
                    "surface": "creative_assets",
                    "placement_types": ["APP_STORE_SEARCH_RESULTS_ASSET"],
                    "sha256": "c" * 64,
                    "poster_frame_time_code": "00:00:03:00",
                },
            ],
        }
        live_response = json.dumps(
            {
                "data": [
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_header_live",
                        "attributes": {
                            "placementType": "PRODUCT_PAGE_HEADER_ASSET",
                            "mediaType": "IMAGE",
                            "placementGroup": "DEFAULT_PROFILE",
                            "state": "ACTIVE",
                        },
                        "relationships": {
                            "image": {"data": {"type": "appAssetLibraryImages", "id": "img_live_1"}},
                            "video": {"data": None},
                        },
                    },
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_search_live",
                        "attributes": {
                            "placementType": "APP_STORE_SEARCH_RESULTS_ASSET",
                            "mediaType": "VIDEO",
                            "placementGroup": "DEFAULT_PROFILE",
                            "state": "ACTIVE",
                        },
                        "relationships": {
                            "image": {"data": None},
                            "video": {"data": {"type": "appAssetLibraryVideos", "id": "vid_live_1"}},
                        },
                    },
                ],
                "included": [
                    {
                        "type": "appAssetLibraryImages",
                        "id": "img_live_1",
                        "attributes": {
                            "fileName": "07-store-header.png",
                            "state": "PREPARE_FOR_SUBMISSION",
                            "category": "CREATIVE_ASSETS",
                            "imageAsset": {"width": 3840, "height": 1646},
                        },
                    },
                    {
                        "type": "appAssetLibraryVideos",
                        "id": "vid_live_1",
                        "attributes": {
                            "fileName": "app_preview.mp4",
                            "state": "PREPARE_FOR_SUBMISSION",
                            "category": "CREATIVE_ASSETS",
                            "previewFrameTimeCode": "00:00:03:00",
                            "previewFrameImage": {
                                "image": {"width": 1920, "height": 1280},
                                "state": {"state": "COMPLETE"},
                            },
                        },
                    },
                ],
                "links": {
                    "self": "https://api.appstoreconnect.apple.com/v1/appStoreVersionLocalizations/1314810b-80ad-4250-8782-d64db5180510/placements"
                },
            }
        ).encode("utf-8")

        header_obs = asc_observation_adapter.screenshot_observations(
            plan,
            live_response,
            {
                "target": plan["target"],
                "artifact_id": "art_h2",
                "localization_id": "1314810b-80ad-4250-8782-d64db5180510",
                "remote_id": "pl_header_live",
                "observed_at": now_iso,
                "evidence_reference": "receipts/live-placements.json",
            },
        )
        h_gates = {o["gate"]: o["facts"] for o in header_obs}
        self.assertEqual(h_gates["upload"], {"found": True})
        self.assertEqual(h_gates["processing"], {"processing_state": "COMPLETE"})
        self.assertEqual(h_gates["media"], {"image_width": 3840, "image_height": 1646})

        vid_obs = asc_observation_adapter.preview_observations(
            plan,
            live_response,
            {
                "target": plan["target"],
                "artifact_id": "art_v2",
                "localization_id": "1314810b-80ad-4250-8782-d64db5180510",
                "remote_id": "pl_search_live",
                "observed_at": now_iso,
                "evidence_reference": "receipts/live-placements.json",
            },
        )
        v_gates = {o["gate"]: o["facts"] for o in vid_obs}
        self.assertEqual(v_gates["upload"], {"found": True})
        self.assertEqual(v_gates["processing"], {"processing_state": "COMPLETE"})
        self.assertEqual(
            v_gates["poster"],
            {"poster_frame_time_code": "00:00:03:00", "poster_width": 1920, "poster_height": 1280},
        )

        with self.assertRaisesRegex(ValueError, "localization differs"):
            asc_observation_adapter.screenshot_observations(
                plan,
                live_response,
                {
                    "target": plan["target"],
                    "artifact_id": "art_h2",
                    "localization_id": "wrong-loc-id",
                    "remote_id": "pl_header_live",
                    "observed_at": now_iso,
                    "evidence_reference": "receipts/live-placements.json",
                },
            )

    def test_asc_observation_adapter_handles_standard_asset_library_placements(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        plan = {
            "id": "pub_std_al",
            "target": {"app_id": "6824233035", "version_id": "v_ios", "platform": "IOS", "bundle_id": "me.rbbtsn0w.KeyTales"},
            "assets": [
                {
                    "path": "releases/r1/media/en-US/iphone_6_9_landscape/01-hero.png",
                    "artifact_id": "art_s1",
                    "role": "screenshot",
                    "surface": "asset_library",
                    "sha256": "a" * 64,
                },
                {
                    "path": "releases/r1/media/en-US/iphone_6_9_landscape/preview/app_preview.mp4",
                    "artifact_id": "art_v1",
                    "role": "preview",
                    "surface": "asset_library",
                    "sha256": "b" * 64,
                },
            ],
        }
        live_response = json.dumps(
            {
                "data": [
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_std_shot",
                        "attributes": {"placementType": "APP_SCREENSHOT", "state": "ACTIVE"},
                        "relationships": {"image": {"data": {"type": "appAssetLibraryImages", "id": "img_std_1"}}},
                    },
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_std_prev",
                        "attributes": {"placementType": "APP_PREVIEW", "state": "ACTIVE"},
                        "relationships": {"video": {"data": {"type": "appAssetLibraryVideos", "id": "vid_std_1"}}},
                    },
                ],
                "included": [
                    {
                        "type": "appAssetLibraryImages",
                        "id": "img_std_1",
                        "attributes": {
                            "state": "PREPARE_FOR_SUBMISSION",
                            "imageAsset": {"width": 2868, "height": 1320},
                        },
                    },
                    {
                        "type": "appAssetLibraryVideos",
                        "id": "vid_std_1",
                        "attributes": {
                            "state": "PREPARE_FOR_SUBMISSION",
                            "previewFrameTimeCode": "00:00:08:00",
                            "previewFrameImage": {"image": {"width": 1920, "height": 886}},
                        },
                    },
                ],
                "links": {
                    "self": "https://api.appstoreconnect.apple.com/v1/appStoreVersionLocalizations/loc-en/placements?include=image%2Cvideo"
                },
            }
        ).encode("utf-8")

        s_obs = asc_observation_adapter.screenshot_observations(
            plan,
            live_response,
            {
                "target": plan["target"],
                "artifact_id": "art_s1",
                "localization_id": "loc-en",
                "remote_id": "pl_std_shot",
                "observed_at": now_iso,
                "evidence_reference": "asc:localizations-placements:en-US",
            },
        )
        s_gates = {o["gate"]: o["facts"] for o in s_obs}
        self.assertEqual(s_gates["processing"], {"processing_state": "COMPLETE"})
        self.assertEqual(s_gates["media"], {"image_width": 2868, "image_height": 1320})

        p_obs = asc_observation_adapter.preview_observations(
            plan,
            live_response,
            {
                "target": plan["target"],
                "artifact_id": "art_v1",
                "localization_id": "loc-en",
                "remote_id": "pl_std_prev",
                "observed_at": now_iso,
                "evidence_reference": "asc:localizations-placements:en-US",
            },
        )
        p_gates = {o["gate"]: o["facts"] for o in p_obs}
        self.assertEqual(p_gates["processing"], {"processing_state": "COMPLETE"})
        self.assertEqual(
            p_gates["poster"],
            {"poster_frame_time_code": "00:00:08:00", "poster_width": 1920, "poster_height": 886},
        )

        # Empty Asset Library placement responses must produce negative upload observations
        empty_resp = json.dumps(
            {
                "data": [],
                "links": {
                    "self": "https://api.appstoreconnect.apple.com/v1/appStoreVersionLocalizations/loc-en/placements?include=image%2Cvideo"
                },
            }
        ).encode("utf-8")
        empty_shot = asc_observation_adapter.screenshot_observations(
            plan,
            empty_resp,
            {
                "target": plan["target"],
                "artifact_id": "art_s1",
                "localization_id": "loc-en",
                "remote_id": "pl_std_shot",
                "observed_at": now_iso,
                "evidence_reference": "asc:localizations-placements:en-US",
            },
        )
        self.assertEqual(
            [(o["gate"], o["facts"]) for o in empty_shot],
            [("upload", {"found": False})],
        )
        empty_prev = asc_observation_adapter.preview_observations(
            plan,
            empty_resp,
            {
                "target": plan["target"],
                "artifact_id": "art_v1",
                "localization_id": "loc-en",
                "remote_id": "pl_std_prev",
                "observed_at": now_iso,
                "evidence_reference": "asc:localizations-placements:en-US",
            },
        )
        self.assertEqual(
            [(o["gate"], o["facts"]) for o in empty_prev],
            [("upload", {"found": False})],
        )

    def test_export_publication_git_mode_emits_portable_creative_manifest(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            cfg = _base_config()
            cfg["artifactPolicy"] = {"schema_version": 1, "mediaBudgetBytes": 524288000}
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "git"}
            (repo / "creative.config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

            subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "add", "creative.config.json"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "--quiet", "-m", "chore: initial config"], check=True, capture_output=True)

            store = artifact_lifecycle.Lifecycle(repo, cfg)
            run = store.start_run({"platform": "IOS", "version": "1.0.0"})
            attempt = store.start_attempt(run["id"], "render", "test")
            work = store.work_path(attempt["id"])
            cap_file = work / "inputs" / "captures" / "source.png"
            cap_file.parent.mkdir(parents=True, exist_ok=True)
            cap_file.write_bytes(_make_rgb_png(1280, 720))
            cap_in = store.register(attempt["id"], cap_file, "capture", logical_path="captures/source.png")
            artifacts = []
            for logical_path, w, h in (
                ("en-US/iphone_6_9/01-hero.png", 1320, 2868),
                ("en-US/iphone_6_9/02-sync.png", 1320, 2868),
                ("en-US/ios_product_page_header/00-header.png", 3840, 1646),
                ("en-US/ios_search_results/00-search.png", 3840, 2560),
            ):
                out_file = work / logical_path
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(_make_rgb_png(w, h))
                artifacts.append(
                    store.register(attempt["id"], out_file, "screenshot", inputs=[cap_in["id"]], logical_path=logical_path)
                )
            store.finish_attempt(attempt["id"], "succeeded")

            cand = store.select(run["id"], [a["id"] for a in artifacts])
            val = store.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = store.approve_design(cand["id"], val["id"], "owner", "msg:design")
            delivery = store.seal(cand["id"], val["id"], d_app["id"])

            subprocess.run(["git", "-C", str(repo), "add", "creative-releases"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "--quiet", "-m", "chore: commit sealed delivery"], check=True, capture_output=True)
            commit = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
            ).stdout.strip()

            target = {"app_id": "6824233035", "bundle_id": cfg["project"]["bundleId"], "version_id": "ios-v1", "platform": "IOS"}
            plan = store.plan_publication(delivery["id"], commit, target)
            exported = store.export_publication(plan["id"], write=True)

            cm_path = Path(exported["creative_manifest_path"])
            self.assertEqual(cm_path, Path(delivery["local_path"]) / "creative-assets.manifest.json")
            self.assertFalse((Path(exported["handoff_path"]).parent / "creative-assets.manifest.json").exists())
            self.assertTrue(cm_path.is_file())
            manifest = json.loads(cm_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["schemaVersion"], 1)
            self.assertEqual(
                {entry["placementType"] for entry in manifest["entries"]},
                {"PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"},
            )
            for entry in manifest["entries"]:
                entry_path = Path(entry["file"])
                self.assertFalse(entry_path.is_absolute(), entry["file"])
                self.assertNotIn("..", entry_path.parts, entry["file"])
                resolved = (cm_path.parent / entry_path).resolve()
                self.assertTrue(resolved.is_relative_to(cm_path.parent.resolve()), entry["file"])
                self.assertTrue(resolved.is_file(), f"Missing manifest target: {resolved}")
                expected_name = entry_path.name
                sealed_match = next(Path(delivery["local_path"]).rglob(expected_name))
                self.assertEqual(resolved.read_bytes(), sealed_match.read_bytes())

            # Second write must remain idempotent
            exported_again = store.export_publication(plan["id"], write=True)
            self.assertEqual(exported_again["creative_manifest_path"], str(cm_path))

    def test_legacy_delivery_export_stages_downward_creative_manifest_in_workspace(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            cfg = _base_config()
            cfg["artifactPolicy"] = {"schema_version": 1, "mediaBudgetBytes": 524288000}
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "git"}
            (repo / "creative.config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

            subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "add", "creative.config.json"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "--quiet", "-m", "chore: initial config"], check=True, capture_output=True)

            store = artifact_lifecycle.Lifecycle(repo, cfg)
            run = store.start_run({"platform": "IOS", "version": "1.0.0"})
            attempt = store.start_attempt(run["id"], "render", "test")
            work = store.work_path(attempt["id"])
            cap_file = work / "inputs" / "captures" / "source.png"
            cap_file.parent.mkdir(parents=True, exist_ok=True)
            cap_file.write_bytes(_make_rgb_png(1280, 720))
            cap_in = store.register(attempt["id"], cap_file, "capture", logical_path="captures/source.png")
            artifacts = []
            for logical_path, w, h in (
                ("en-US/iphone_6_9/01-hero.png", 1320, 2868),
                ("en-US/iphone_6_9/02-sync.png", 1320, 2868),
                ("en-US/ios_product_page_header/00-header.png", 3840, 1646),
                ("en-US/ios_search_results/00-search.png", 3840, 2560),
            ):
                out_file = work / logical_path
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(_make_rgb_png(w, h))
                artifacts.append(
                    store.register(attempt["id"], out_file, "screenshot", inputs=[cap_in["id"]], logical_path=logical_path)
                )
            store.finish_attempt(attempt["id"], "succeeded")

            cand = store.select(run["id"], [a["id"] for a in artifacts])
            val = store.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = store.approve_design(cand["id"], val["id"], "owner", "msg:design")

            orig_compile = publication_lifecycle.compile_creative_asset_manifest
            try:
                publication_lifecycle.compile_creative_asset_manifest = lambda *args, **kwargs: None
                delivery = store.seal(cand["id"], val["id"], d_app["id"])
            finally:
                publication_lifecycle.compile_creative_asset_manifest = orig_compile

            self.assertFalse((Path(delivery["local_path"]) / "creative-assets.manifest.json").exists())

            subprocess.run(["git", "-C", str(repo), "add", "creative-releases"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "--quiet", "-m", "chore: commit legacy delivery"], check=True, capture_output=True)
            commit = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
            ).stdout.strip()

            target = {"app_id": "6824233035", "bundle_id": cfg["project"]["bundleId"], "version_id": "ios-v1", "platform": "IOS"}
            plan = store.plan_publication(delivery["id"], commit, target)
            exported = store.export_publication(plan["id"], write=True)

            cm_path = Path(exported["creative_manifest_path"])
            self.assertTrue(cm_path.is_file())
            self.assertTrue(cm_path.is_relative_to(store.paths.workspace.resolve()))
            self.assertEqual(cm_path.name, "creative-assets.manifest.json")
            manifest = json.loads(cm_path.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["entries"]), 2)
            for entry in manifest["entries"]:
                entry_path = Path(entry["file"])
                self.assertFalse(entry_path.is_absolute(), entry["file"])
                self.assertNotIn("..", entry_path.parts, entry["file"])
                resolved = cm_path.parent / entry_path
                self.assertTrue(resolved.is_file())
                self.assertFalse(resolved.is_symlink())
                self.assertTrue(resolved.resolve().is_relative_to(cm_path.parent.resolve()))
                sealed_match = next(Path(delivery["local_path"]).rglob(entry_path.name))
                self.assertEqual(resolved.read_bytes(), sealed_match.read_bytes())

            # Second write must remain idempotent
            exported_again = store.export_publication(plan["id"], write=True)
            self.assertEqual(exported_again["creative_manifest_path"], str(cm_path))

    def test_cpp_export_compiles_creative_manifest_only_for_approved_selection(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            cfg = _base_config()
            cfg["project"]["locales"] = ["en-US", "fr-FR"]
            cfg["targets"] = ["ios_product_page_header"]
            cfg["cards"] = [
                {
                    "id": "00-header",
                    "headline": "Hero",
                    "targets": ["ios_product_page_header"],
                    "localizations": {"fr-FR": {"headline": "Héros"}},
                }
            ]
            cfg["artifactPolicy"] = {"schema_version": 1, "mediaBudgetBytes": 524288000}
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "git"}
            (repo / "creative.config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

            subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "add", "creative.config.json"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "--quiet", "-m", "chore: initial"], check=True, capture_output=True)

            store = artifact_lifecycle.Lifecycle(repo, cfg)
            run = store.start_run({"platform": "IOS", "version": "1.0.0"})
            attempt = store.start_attempt(run["id"], "render", "test")
            work = store.work_path(attempt["id"])
            cap_file = work / "inputs" / "captures" / "source.png"
            cap_file.parent.mkdir(parents=True, exist_ok=True)
            cap_file.write_bytes(_make_rgb_png(1280, 720))
            cap_in = store.register(attempt["id"], cap_file, "capture", logical_path="captures/source.png")
            artifacts = []
            for loc in ("en-US", "fr-FR"):
                out_file = work / loc / "ios_product_page_header" / "00-header.png"
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(_make_rgb_png(3840, 1646))
                artifacts.append(
                    store.register(
                        attempt["id"],
                        out_file,
                        "screenshot",
                        inputs=[cap_in["id"]],
                        logical_path=f"{loc}/ios_product_page_header/00-header.png",
                    )
                )
            store.finish_attempt(attempt["id"], "succeeded")

            cand = store.select(run["id"], [a["id"] for a in artifacts])
            val = store.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = store.approve_design(cand["id"], val["id"], "owner", "msg:design")
            delivery = store.seal(cand["id"], val["id"], d_app["id"])

            subprocess.run(["git", "-C", str(repo), "add", "creative-releases"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "--quiet", "-m", "chore: seal"], check=True, capture_output=True)
            commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

            en_asset = artifacts[0]
            cpp_target = {
                "kind": "customProductPageVersion",
                "app_id": "6824233035",
                "bundle_id": cfg["project"]["bundleId"],
                "platform": "IOS",
                "page_id": "page_1",
                "page_version_id": "pv_1",
                "cpp_localization_id": "cpp_loc_en",
                "locale": "en-US",
                "target": "ios_product_page_header",
                "display_type": "CREATIVE_ASSETS",
                "plan_digest": "e" * 64,
                "set_ids": {"PRODUCT_PAGE_HEADER_ASSET": "set_en"},
                "ordered_assets": [
                    {"artifactId": en_asset["id"], "role": "screenshot", "sha256": en_asset["sha256"]}
                ],
            }
            plan = store.plan_publication(delivery["id"], commit, cpp_target)
            # Both plan asc_guidance and write=False dry-run export must scope creative_manifest to approved en-US only
            guidance_entries = plan["asc_guidance"]["creative_manifest"]["entries"]
            self.assertEqual(len(guidance_entries), 1)
            self.assertEqual(guidance_entries[0]["locale"], "en-US")
            dry_export = store.export_publication(plan["id"], write=False)
            self.assertEqual(
                dry_export["handoff"]["asc_guidance"]["creative_manifest"]["entries"],
                guidance_entries,
            )

            exported = store.export_publication(plan["id"], write=True)

            cm_path = Path(exported["creative_manifest_path"])
            self.assertNotEqual(cm_path, Path(delivery["local_path"]) / "creative-assets.manifest.json")
            self.assertTrue(cm_path.is_relative_to(store.paths.workspace.resolve()))
            manifest = json.loads(cm_path.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["entries"]), 1)
            self.assertEqual(manifest["entries"][0]["locale"], "en-US")
            self.assertTrue((cm_path.parent / manifest["entries"][0]["file"]).is_file())

    def test_video_engine_creative_60fps_blur_pad_and_cover_no_black_bars(self):
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.skipTest("ffmpeg and ffprobe required")

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            src_vid = repo / "captures" / "wide_60fps.mp4"
            _encode_test_mp4(src_vid, 1280, 590, 60, 6.0, with_audio=False, color="#3388CC")

            for mode_name, extra_cfg in (("default_blur_pad", {}), ("cover", {"fitMode": "cover"})):
                cfg = _base_config()
                cfg["targets"] = ["iphone_6_9", "ios_search_results"]
                cfg["cards"] = [c for c in cfg["cards"] if c.get("targets") != ["ios_product_page_header"]]
                cfg["previewVideo"] = {
                    "targets": {
                        "ios_search_results": {
                            "enabled": True,
                            "source": "captures/wide_60fps.mp4",
                            "fps": 60,
                            "duration": 6,
                            "width": 1920,
                            "height": 1280,
                            "posterFrameTimeCode": "00:00:02:00",
                            **extra_cfg,
                        }
                    }
                }
                cfg_path = repo / f"creative.{mode_name}.json"
                cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

                out_dir = repo / f"artifacts_{mode_name}"
                (out_dir / "en-US" / "iphone_6_9").mkdir(parents=True)
                (out_dir / "en-US" / "ios_search_results").mkdir(parents=True)
                (out_dir / "en-US" / "iphone_6_9" / "01-hero.png").write_bytes(_make_rgb_png(1320, 2868))
                (out_dir / "en-US" / "iphone_6_9" / "02-sync.png").write_bytes(_make_rgb_png(1320, 2868))
                (out_dir / "en-US" / "ios_search_results" / "00-search.png").write_bytes(_make_rgb_png(3840, 2560))

                result = video_engine.produce_preview_from_config(repo, config_path=cfg_path, output_dir=out_dir)
                out_mp4 = Path(result["path"])
                self.assertTrue(out_mp4.is_file())

                probe = video_engine.probe_video(out_mp4)
                v_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
                self.assertEqual(v_stream["codec_name"], "h264")
                self.assertEqual((v_stream["width"], v_stream["height"]), (1920, 1280))
                self.assertEqual(v_stream["r_frame_rate"], "60/1")

                # Verify top margin pixel (960, 10) is NOT solid black letterboxing
                pix = subprocess.run(
                    [
                        ffmpeg,
                        "-hide_banner",
                        "-nostdin",
                        "-v",
                        "error",
                        "-i",
                        str(out_mp4),
                        "-frames:v",
                        "1",
                        "-vf",
                        "format=rgb24,crop=1:1:960:10",
                        "-f",
                        "rawvideo",
                        "-pix_fmt",
                        "rgb24",
                        "-",
                    ],
                    check=True,
                    capture_output=True,
                ).stdout
                self.assertEqual(len(pix), 3)
                self.assertGreater(sum(pix), 30, f"Unexpected black bar in {mode_name} output: rgb={list(pix)}")

                val = validator.run_validation(repo, cfg_path, out_dir)
                self.assertEqual(val["status"], "PASS", val["errors"])

    def test_companion_generator_includes_crop_preview_for_creative_targets(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            cfg = _base_config()
            cfg_path = repo / "creative.config.json"
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
            out_html = repo / "companion.html"

            res = companion_generator.generate_companion(
                repo,
                config_path=cfg_path,
                output_path=out_html,
                target="ios_product_page_header",
                locale="en-US",
            )
            self.assertEqual(res["status"], "ok")
            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn('data-safe-area="true"', html_text)
            for mode in ("iphone_portrait", "iphone_landscape", "ipad"):
                self.assertIn(f'data-crop-mode="{mode}"', html_text)

    def test_universal_incomplete_placements_and_duplicate_direct_media_rows(self):
        # Missing one placement from universal placement list must report found=False, not COMPLETE
        incomplete = asc_observation_adapter.creative_asset_facts(
            {
                "data": [
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_univ_hdr",
                        "attributes": {"placementType": "PRODUCT_PAGE_HEADER_ASSET", "state": "ACTIVE"},
                        "relationships": {"image": {"data": {"type": "appAssetLibraryImages", "id": "img_univ"}}},
                    }
                ],
                "included": [
                    {
                        "type": "appAssetLibraryImages",
                        "id": "img_univ",
                        "attributes": {"assetDeliveryState": {"state": "COMPLETE"}, "imageAsset": {"width": 5244, "height": 2950}},
                    }
                ],
                "links": {"self": "https://api.appstoreconnect.apple.com/v1/appStoreVersionLocalizations/loc-1/placements"},
            },
            "loc-1",
            "img_univ",
            expected_role="screenshot",
            expected_placements=("PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"),
        )
        self.assertEqual(incomplete, {"upload": {"found": False}})

        # Single-object placement response missing Search placement must also return found=False
        single_object_incomplete = asc_observation_adapter.creative_asset_facts(
            {
                "data": {
                    "type": "appAssetLibraryPlacements",
                    "id": "pl_univ_hdr",
                    "attributes": {"placementType": "PRODUCT_PAGE_HEADER_ASSET", "state": "ACTIVE"},
                    "relationships": {
                        "image": {"data": {"type": "appAssetLibraryImages", "id": "img_univ"}},
                        "appStoreVersionLocalization": {"data": {"type": "appStoreVersionLocalizations", "id": "loc-1"}},
                    },
                },
                "included": [
                    {
                        "type": "appAssetLibraryImages",
                        "id": "img_univ",
                        "attributes": {"assetDeliveryState": {"state": "COMPLETE"}, "imageAsset": {"width": 5244, "height": 2950}},
                    }
                ],
            },
            "loc-1",
            "pl_univ_hdr",
            expected_role="screenshot",
            expected_placements=("PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"),
        )
        self.assertEqual(single_object_incomplete, {"upload": {"found": False}})

        # Querying by one placement ID when both placements reference the same media ID must succeed
        by_placement_id = asc_observation_adapter.creative_asset_facts(
            {
                "data": [
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_univ_hdr",
                        "attributes": {"placementType": "PRODUCT_PAGE_HEADER_ASSET", "state": "ACTIVE"},
                        "relationships": {"image": {"data": {"type": "appAssetLibraryImages", "id": "img_univ"}}},
                    },
                    {
                        "type": "appAssetLibraryPlacements",
                        "id": "pl_univ_srch",
                        "attributes": {"placementType": "APP_STORE_SEARCH_RESULTS_ASSET", "state": "ACTIVE"},
                        "relationships": {"image": {"data": {"type": "appAssetLibraryImages", "id": "img_univ"}}},
                    },
                ],
                "included": [
                    {
                        "type": "appAssetLibraryImages",
                        "id": "img_univ",
                        "attributes": {"assetDeliveryState": {"state": "COMPLETE"}, "imageAsset": {"width": 5244, "height": 2950}},
                    }
                ],
                "links": {"self": "https://api.appstoreconnect.apple.com/v1/appStoreVersionLocalizations/loc-1/placements"},
            },
            "loc-1",
            "pl_univ_hdr",
            expected_role="screenshot",
            expected_placements=("PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"),
        )
        self.assertEqual(by_placement_id["upload"]["found"], True)
        self.assertEqual(by_placement_id["media"], {"image_width": 5244, "image_height": 2950})

        # Duplicate direct-media rows with the same ID must still raise duplicate identity
        with self.assertRaisesRegex(ValueError, "Duplicate ASC remote creative placement identity"):
            asc_observation_adapter.creative_asset_facts(
                {
                    "data": [
                        {
                            "type": "appAssetLibraryImages",
                            "id": "img_univ",
                            "attributes": {"assetDeliveryState": {"state": "PROCESSING"}},
                        },
                        {
                            "type": "appAssetLibraryImages",
                            "id": "img_univ",
                            "attributes": {"assetDeliveryState": {"state": "COMPLETE"}, "imageAsset": {"width": 5244, "height": 2950}},
                        },
                    ],
                    "versionLocalizationId": "loc-1",
                },
                "loc-1",
                "img_univ",
                expected_role="screenshot",
                expected_placements=("PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"),
            )

    def test_global_creative_preview_respects_preview_video_locales_and_cpp_rejects_dual_slot(self):
        cfg = _base_config()
        cfg["project"]["locales"] = ["en-US", "fr-FR"]
        cfg["targets"] = ["ios_product_page_header"]
        cfg["previewVideo"] = {"enabled": True, "locales": ["en-US"], "source": "captures/app.mov"}
        manifest = {
            "assets": [
                {"artifact_id": "scr_en", "path": "media/en-US/ios_product_page_header/00-h.png", "role": "screenshot", "sha256": "1" * 64},
                {"artifact_id": "scr_fr", "path": "media/fr-FR/ios_product_page_header/00-h.png", "role": "screenshot", "sha256": "2" * 64},
                {"artifact_id": "vid_global", "path": "media/preview/app_preview.mp4", "role": "preview", "sha256": "3" * 64},
            ]
        }
        planned = publication_lifecycle.publication_assets(manifest, cfg)
        self.assertEqual([a["artifact_id"] for a in planned], ["scr_fr", "vid_global"])

        compiled = publication_lifecycle.compile_creative_asset_manifest(manifest, cfg)
        self.assertEqual(
            [(e["locale"], e["file"]) for e in compiled["entries"]],
            [
                ("en-US", "media/preview/app_preview.mp4"),
                ("fr-FR", "media/fr-FR/ios_product_page_header/00-h.png"),
            ],
        )

        cpp_manifest = {
            "assets": [
                {"artifact_id": "scr_en", "path": "media/en-US/ios_product_page_header/00-h.png", "role": "screenshot", "sha256": "1" * 64},
                {"artifact_id": "vid_en", "path": "media/en-US/ios_product_page_header/preview/app_preview.mp4", "role": "preview", "sha256": "4" * 64},
            ]
        }
        cpp_target = {
            "kind": "customProductPageVersion",
            "locale": "en-US",
            "target": "ios_product_page_header",
            "ordered_assets": [
                {"artifactId": "scr_en", "role": "screenshot", "sha256": "1" * 64},
                {"artifactId": "vid_en", "role": "preview", "sha256": "4" * 64},
            ],
        }
        with self.assertRaisesRegex(ValueError, "at most 1 asset per slot"):
            publication_lifecycle.publication_assets(cpp_manifest, cfg, target=cpp_target)

    def test_local_delivery_reuse_verifies_media_hashes_on_export(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            cfg = _base_config()
            cfg["targets"] = ["ios_product_page_header"]
            cfg["cards"] = [
                {"id": "00-header", "headline": "Hero", "targets": ["ios_product_page_header"]},
            ]
            cfg["artifactPolicy"] = {"schema_version": 1, "mediaBudgetBytes": 524288000}
            cfg["archivePolicy"] = {"schema_version": 1, "mediaMode": "local"}
            (repo / "creative.config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

            store = artifact_lifecycle.Lifecycle(repo, cfg)
            run = store.start_run({"platform": "IOS", "version": "1.0.0"})
            attempt = store.start_attempt(run["id"], "render", "test")
            work = store.work_path(attempt["id"])
            cap_file = work / "inputs" / "captures" / "source.png"
            cap_file.parent.mkdir(parents=True, exist_ok=True)
            cap_file.write_bytes(_make_rgb_png(1280, 720))
            cap_in = store.register(attempt["id"], cap_file, "capture", logical_path="captures/source.png")
            out_file = work / "en-US" / "ios_product_page_header" / "00-header.png"
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(_make_rgb_png(3840, 1646))
            art = store.register(
                attempt["id"],
                out_file,
                "screenshot",
                inputs=[cap_in["id"]],
                logical_path="en-US/ios_product_page_header/00-header.png",
            )
            store.finish_attempt(attempt["id"], "succeeded")

            cand = store.select(run["id"], [art["id"]])
            val = store.validate_candidate(cand["id"])
            self.assertEqual(val["status"], "PASS", val["errors"])
            d_app = store.approve_design(cand["id"], val["id"], "owner", "msg:design")
            delivery = store.seal(cand["id"], val["id"], d_app["id"])

            target = {
                "app_id": "6824233035",
                "bundle_id": cfg["project"]["bundleId"],
                "platform": "IOS",
                "version_id": "v1",
                "version": "1.0.0",
                "target": "ios_product_page_header",
            }
            plan = store.plan_publication(delivery["id"], remote_target=target, local_delivery=True)
            store.approve_upload(plan["id"], "owner", "human:upload")

            # Clean export reuse must succeed twice (canonical local manifest matches expected sha256)
            first_export = store.export_publication(plan["id"], write=True)
            second_export = store.export_publication(plan["id"], write=True)
            self.assertEqual(first_export["local_delivery_path"], second_export["local_delivery_path"])

            # Equivalent legacy indented JSON manifest must also be accepted on reuse when media hashes match
            local_manifest_path = Path(first_export["local_delivery_path"]) / "manifest.json"
            parsed_manifest = json.loads(local_manifest_path.read_text(encoding="utf-8"))
            local_manifest_path.write_text(json.dumps(parsed_manifest, indent=2), encoding="utf-8")
            legacy_reuse = store.export_publication(plan["id"], write=True)
            self.assertEqual(legacy_reuse["local_delivery_path"], first_export["local_delivery_path"])

            # Tampering with copied creative file in local_delivery must fail hash verification on export
            copied_png = Path(first_export["local_delivery_path"]) / "media" / "en-US" / "ios_product_page_header" / "00-header.png"
            copied_png.write_bytes(b"corrupted-png-bytes")
            with self.assertRaisesRegex(ValueError, "Existing local delivery file missing or corrupted"):
                store.export_publication(plan["id"], write=True)

            # Tampering with local_delivery manifest content must also fail
            parsed_manifest["revision_id"] = "tampered-rev"
            local_manifest_path.write_text(json.dumps(parsed_manifest, indent=2), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Existing local delivery manifest differs"):
                store.export_publication(plan["id"], write=True)


if __name__ == "__main__":
    unittest.main()
