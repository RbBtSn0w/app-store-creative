import json
import struct
import sys
import tempfile
import unittest
import zlib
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

import asc_display_types
import cpp_campaign
import cpp_delivery
import delivery_lifecycle
import export_engine
import ppo_assessment
import ppo_experiment
import studio_contract
import validator


def _make_rgb_png(width: int, height: int, rgb: tuple[int, int, int] = (20, 32, 64)) -> bytes:
    """Generate a valid opaque 24-bit RGB PNG of exact dimensions."""
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    compressed = zlib.compress(raw, level=1)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")


def _base_config() -> dict:
    return {
        "project": {
            "id": "demo-app",
            "name": "Demo App",
            "bundleId": "com.example.demo",
            "defaultLocale": "en-US",
            "locales": ["en-US"],
        },
        "targets": ["iphone_6_9", "ios_product_page_header", "ios_search_results"],
        "theme": {
            "stylePreset": "liquid_glass",
            "background": {"type": "gradient", "colors": ["#0F172A", "#1E293B"], "angle": 135},
        },
        "cards": [
            {
                "id": "01-hero",
                "headline": "Organize notes instantly",
                "layout": "pure_text",
            },
            {
                "id": "02-sync",
                "headline": "Sync across every Apple device",
                "layout": "pure_text",
            },
            {
                "id": "00-header",
                "headline": "Your workspace, reimagined",
                "subheadline": "Capture ideas in a single tap",
                "layout": "pure_text",
                "targets": ["ios_product_page_header"],
            },
            {
                "id": "00-search",
                "headline": "Instant AI Note Search",
                "layout": "pure_text",
                "targets": ["ios_search_results"],
            },
        ],
    }


class TestHeaderAndSearchContracts(unittest.TestCase):
    def test_target_specs_scaling_and_safe_areas_have_zero_rounding_drift(self):
        expected = {
            "ios_product_page_header": (1920, 823, 2.0, 3840, 1646),
            "ios_search_results": (960, 640, 4.0, 3840, 2560),
            "ios_header_search_universal": (2622, 1475, 2.0, 5244, 2950),
        }
        for target, (bw, bh, scale, pw, ph) in expected.items():
            self.assertIn(target, asc_display_types.IOS_CREATIVE_ASSET_TARGETS)
            self.assertEqual(asc_display_types.target_platform(target), "IOS")
            self.assertTrue(asc_display_types.is_landscape_target(target))
            got = export_engine.get_target_scaling(target)
            self.assertEqual(got, (bw, bh, scale, pw, ph))
            self.assertEqual(round(bw * scale), pw)
            self.assertEqual(round(bh * scale), ph)

        header_safe = asc_display_types.CREATIVE_SAFE_AREAS["ios_product_page_header"]
        self.assertEqual((header_safe["x"], header_safe["y"], header_safe["width"], header_safe["height"]), (1097, 493, 1646, 661))
        search_safe = asc_display_types.CREATIVE_SAFE_AREAS["ios_search_results"]
        self.assertEqual((search_safe["x"], search_safe["y"], search_safe["width"], search_safe["height"]), (836, 765, 2168, 1030))
        univ_safe = asc_display_types.CREATIVE_SAFE_AREAS["ios_header_search_universal"]
        self.assertEqual((univ_safe["x"], univ_safe["y"], univ_safe["width"], univ_safe["height"]), (1921, 660, 1402, 962))

    def test_asc_upload_spec_maps_creative_placements_and_blocks_universal_video(self):
        header_spec = asc_display_types.asc_upload_spec("ios_product_page_header", "screenshot")
        self.assertEqual(header_spec["surface"], "creative_assets")
        self.assertEqual(header_spec["asset_category"], "CREATIVE_ASSETS")
        self.assertEqual(header_spec["placement_group"], "DEFAULT_PROFILE")
        self.assertEqual(header_spec["placement_types"], ["PRODUCT_PAGE_HEADER_ASSET"])
        self.assertEqual(header_spec["standalone_review_item_type"], "appAssetLibraryImages")

        search_vid_spec = asc_display_types.asc_upload_spec("ios_search_results", "preview")
        self.assertEqual(search_vid_spec["placement_types"], ["APP_STORE_SEARCH_RESULTS_ASSET"])
        self.assertEqual(search_vid_spec["standalone_review_item_type"], "appAssetLibraryVideos")

        univ_spec = asc_display_types.asc_upload_spec("ios_header_search_universal", "screenshot")
        self.assertEqual(
            univ_spec["placement_types"],
            ["PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"],
        )
        with self.assertRaisesRegex(ValueError, "ios_header_search_universal.*does not support"):
            asc_display_types.default_preview_dimensions("ios_header_search_universal")

        self.assertEqual(asc_display_types.default_preview_dimensions("ios_product_page_header"), (3840, 1646))
        self.assertEqual(asc_display_types.default_preview_dimensions("ios_search_results"), (3840, 2560))

    def test_explicit_card_binding_prevents_deck_spillover_and_enforces_max_one_card(self):
        cfg = _base_config()
        studio_contract.check_config(cfg)

        # Unscoped cards 01-hero and 02-sync render for iphone_6_9, NOT for header/search!
        self.assertEqual([c["id"] for c in studio_contract.cards_for_target(cfg, "iphone_6_9")], ["01-hero", "02-sync"])
        self.assertEqual([c["id"] for c in studio_contract.cards_for_target(cfg, "ios_product_page_header")], ["00-header"])
        self.assertEqual([c["id"] for c in studio_contract.cards_for_target(cfg, "ios_search_results")], ["00-search"])

        # Missing explicit card for creative target fails check_config
        missing_card_cfg = _base_config()
        missing_card_cfg["cards"] = [c for c in missing_card_cfg["cards"] if c["id"] != "00-header"]
        with self.assertRaisesRegex(ValueError, "ios_product_page_header"):
            studio_contract.check_config(missing_card_cfg)

        # Two cards targeting ios_product_page_header violates maxCount=1
        dup_card_cfg = _base_config()
        dup_card_cfg["cards"].append(
            {"id": "00-header-2", "headline": "Second header", "layout": "pure_text", "targets": ["ios_product_page_header"]}
        )
        with self.assertRaisesRegex(ValueError, "at most 1 card"):
            studio_contract.check_config(dup_card_cfg)

        # Universal target collides with dedicated header/search targets
        collision_cfg = _base_config()
        collision_cfg["targets"].append("ios_header_search_universal")
        collision_cfg["cards"].append(
            {"id": "00-universal", "headline": "Universal banner", "layout": "pure_text", "targets": ["ios_header_search_universal"]}
        )
        with self.assertRaisesRegex(ValueError, "ios_header_search_universal"):
            studio_contract.check_config(collision_cfg)

        # Creative targets are strictly iOS-only; assigning to MAC_OS is rejected
        mac_cfg = _base_config()
        mac_cfg["targets"].append("mac_16_10")
        mac_cfg["publishing"] = {
            "platforms": {
                "IOS": {"version": "1.0", "targets": ["iphone_6_9"]},
                "MAC_OS": {"version": "1.0", "targets": ["mac_16_10", "ios_product_page_header"]},
            }
        }
        with self.assertRaisesRegex(ValueError, "does not belong to platform MAC_OS"):
            studio_contract.check_config(mac_cfg)

    def test_creative_copy_compliance_flags_price_urls_and_competitor_platforms(self):
        violations = studio_contract.check_creative_copy_compliance(
            "Save 50% OFF — only $4.99 at https://example.com vs Android",
            "Available on Google Play too",
        )
        self.assertGreaterEqual(len(violations), 3)

        clean = studio_contract.check_creative_copy_compliance(
            "Capture thoughts at the speed of light",
            "Private on-device intelligence built for iPhone",
        )
        self.assertEqual(clean, [])

    def test_validator_accepts_valid_header_search_and_universal_and_rejects_copy_violations(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir)
            cfg = _base_config()
            (repo / "creative.config.json").write_text(json.dumps(cfg), encoding="utf-8")

            art = repo / "artifacts"
            (art / "en-US" / "iphone_6_9").mkdir(parents=True)
            (art / "en-US" / "ios_product_page_header").mkdir(parents=True)
            (art / "en-US" / "ios_search_results").mkdir(parents=True)

            (art / "en-US" / "iphone_6_9" / "01-hero.png").write_bytes(_make_rgb_png(1320, 2868))
            (art / "en-US" / "iphone_6_9" / "02-sync.png").write_bytes(_make_rgb_png(1320, 2868))
            (art / "en-US" / "ios_product_page_header" / "00-header.png").write_bytes(_make_rgb_png(3840, 1646))
            # Search results supports 1920x1280 up to 3840x2560 at 3:2
            (art / "en-US" / "ios_search_results" / "00-search.png").write_bytes(_make_rgb_png(1920, 1280))

            res = validator.run_validation(repo, repo / "creative.config.json", art)
            self.assertEqual(res["status"], "PASS", res["errors"])

            # Inject prohibited pricing into header copy -> validation must fail
            cfg["cards"][2]["headline"] = "Flash Sale 50% OFF — $9.99 Today"
            (repo / "creative.config.json").write_text(json.dumps(cfg), encoding="utf-8")
            res_bad = validator.run_validation(repo, repo / "creative.config.json", art)
            self.assertEqual(res_bad["status"], "FAIL")
            self.assertTrue(any("pricing" in err.lower() or "compliance" in err.lower() for err in res_bad["errors"]), res_bad["errors"])

    def test_cpp_campaign_and_handoff_support_keyword_targeted_header_and_search_assets(self):
        import hashlib

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            (repo / "creative.config.json").write_text(json.dumps(_base_config()), encoding="utf-8")

            proof_dir = repo / "proof"
            proof_dir.mkdir()
            rel_txt = b"Release 1.0 ships instant AI note search and PDF scanner"
            (proof_dir / "release.txt").write_bytes(rel_txt)
            rel_sha = hashlib.sha256(rel_txt).hexdigest()

            phone_bytes = _make_rgb_png(1320, 2868)
            header_bytes = _make_rgb_png(3840, 1646)
            search_bytes = _make_rgb_png(3840, 2560)
            (proof_dir / "phone.png").write_bytes(phone_bytes)
            (proof_dir / "header.png").write_bytes(header_bytes)
            (proof_dir / "search.png").write_bytes(search_bytes)

            cdir = repo / ".creative" / "cpp" / "ai-search"
            cdir.mkdir(parents=True)
            (cdir / "brief.json").write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "campaignKey": "ai-search",
                        "appId": "123456789",
                        "bundleId": "com.example.demo",
                        "platform": "IOS",
                        "audience": "Power searchers",
                        "channel": "Organic Search + Apple Ads",
                        "intent": "Find notes with AI search",
                        "locales": ["en-US"],
                        "targets": ["iphone_6_9", "ios_search_results", "ios_product_page_header"],
                        "releaseEvidence": {"path": "proof/release.txt", "sha256": rel_sha},
                    }
                ),
                encoding="utf-8",
            )
            (cdir / "inventory.json").write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "appId": "123456789",
                        "bundleId": "com.example.demo",
                        "observedAt": "2026-12-03T10:00:00+00:00",
                        "complete": True,
                        "defaultPage": {
                            "localizations": {
                                "en-US": {
                                    "promotionalText": "Default promo",
                                    "media": {"iphone_6_9": ["phone1"], "ios_search_results": [], "ios_product_page_header": []},
                                }
                            }
                        },
                        "pages": [],
                        "approvedKeywords": {"en-US": ["ai note search"]},
                        "assets": {
                            "phone1": {
                                "path": "proof/phone.png",
                                "sha256": hashlib.sha256(phone_bytes).hexdigest(),
                                "artifactId": "art_phone_1",
                                "role": "screenshot",
                                "locale": "en-US",
                                "target": "iphone_6_9",
                            },
                            "search1": {
                                "path": "proof/search.png",
                                "sha256": hashlib.sha256(search_bytes).hexdigest(),
                                "artifactId": "art_search_1",
                                "role": "screenshot",
                                "locale": "en-US",
                                "target": "ios_search_results",
                            },
                            "header1": {
                                "path": "proof/header.png",
                                "sha256": hashlib.sha256(header_bytes).hexdigest(),
                                "artifactId": "art_header_1",
                                "role": "screenshot",
                                "locale": "en-US",
                                "target": "ios_product_page_header",
                            },
                        },
                        "evidence": {
                            "ev1": {
                                "path": "proof/release.txt",
                                "sha256": rel_sha,
                                "releaseSha256": rel_sha,
                                "supports": ["Instant AI Note Search"],
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            (cdir / "proposal.json").write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "decision": "createPage",
                        "name": "AI Search Funnel",
                        "rationale": "Match organic search keyword directly to custom 3:2 search card and 21:9 header.",
                        "claims": [{"text": "Instant AI Note Search", "evidenceRefs": ["ev1"]}],
                        "localizations": {
                            "en-US": {
                                "promotionalText": "Instant AI Note Search",
                                "keywords": ["ai note search"],
                                "media": {
                                    "iphone_6_9": ["phone1"],
                                    "ios_search_results": ["search1"],
                                    "ios_product_page_header": ["header1"],
                                },
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )

            plan = cpp_campaign.compile_plan(repo, "ai-search")
            self.assertEqual(plan["status"], "ready", plan["blockers"])

            # Simulate prepared CPP draft observation to verify handoff emits creative placement operations
            snap_bytes = json.dumps(
                {
                    "appId": "123456789",
                    "bundleId": "com.example.demo",
                    "page": {"pageId": "page_1", "name": "AI Search Funnel", "visible": False, "approved": False, "url": ""},
                    "version": {
                        "pageId": "page_1",
                        "pageVersionId": "pv_1",
                        "state": "PREPARE_FOR_SUBMISSION",
                        "deepLink": None,
                        "localizations": {
                            "en-US": {
                                "localizationId": "cpploc_1",
                                "pageVersionId": "pv_1",
                                "promotionalText": "Instant AI Note Search",
                                "keywords": ["ai note search"],
                                "media": {"iphone_6_9": [], "ios_search_results": [], "ios_product_page_header": []},
                            }
                        },
                    },
                }
            ).encode("utf-8")
            (cdir / "snap.json").write_bytes(snap_bytes)
            (cdir / "observation.json").write_text(
                json.dumps(
                    {
                        "appId": "123456789",
                        "bundleId": "com.example.demo",
                        "campaignKey": "ai-search",
                        "pageId": "page_1",
                        "pageVersionId": "pv_1",
                        "planDigest": plan["planDigest"],
                        "observedAt": "2026-12-03T10:05:00+00:00",
                        "evidence": {"path": ".creative/cpp/ai-search/snap.json", "sha256": hashlib.sha256(snap_bytes).hexdigest()},
                    }
                ),
                encoding="utf-8",
            )
            ho = cpp_delivery.handoff(repo, plan, None)
            self.assertEqual(ho["phase"], "reconcile")
            creative_ops = [
                op for op in ho["operations"]
                if op["kind"] == "reconcileMedia" and op["scope"]["target"] in ("ios_search_results", "ios_product_page_header")
            ]
            self.assertEqual(len(creative_ops), 2)
            search_op = next(op for op in creative_ops if op["scope"]["target"] == "ios_search_results")
            self.assertEqual(search_op["scope"]["display_type"], "CREATIVE_ASSETS")
            self.assertEqual(search_op["scope"]["placement_types"], ["APP_STORE_SEARCH_RESULTS_ASSET"])
            self.assertEqual(search_op["scope"]["placement_group"], "DEFAULT_PROFILE")

    def test_ppo_preflight_and_handoff_emit_asset_library_treatment_placements(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir).resolve()
            cfg = _base_config()
            cfg["publishing"] = {"appId": "123456789", "platform": "IOS", "version": "1.0"}
            cfg["experiments"] = {
                "header_search_cro": {
                    "name": "Header & Search Motion vs Lifestyle CRO",
                    "trafficProportion": 50,
                    "platform": "IOS",
                    "policy": {
                        "testedChange": "Custom 21:9 header + 3:2 search banner vs baseline",
                        "locales": ["en-US"],
                        "targets": ["iphone_6_9", "ios_product_page_header", "ios_search_results"],
                        "minRelativeLiftPct": 3.0,
                        "durationEstimateDays": 14,
                        "estimateSource": "App Analytics baseline",
                    },
                    "treatments": {
                        "bold_billboard": {
                            "name": "Treatment-Bold-Billboard",
                            "cardOverrides": {
                                "00-header": {"headline": "Capture Ideas Before They Fade"},
                                "00-search": {"headline": "AI Search for Instant Recall"},
                            },
                        }
                    },
                }
            }
            pf = ppo_assessment.preflight(cfg, cfg["experiments"]["header_search_cro"])
            self.assertEqual(pf["status"], "ready", pf)

            # Create mock delivery directories so compile_ppo_handoff discovers creative targets
            no_policy_cfg = json.loads(json.dumps(cfg))
            del no_policy_cfg["experiments"]["header_search_cro"]["policy"]
            treat_media = repo / "creative-releases" / "demo-app" / "IOS" / "1.0" / "del_treat_1" / "media" / "en-US"
            (treat_media / "iphone_6_9").mkdir(parents=True)
            (treat_media / "ios_product_page_header").mkdir(parents=True)
            (treat_media / "ios_search_results").mkdir(parents=True)
            (treat_media / "ios_product_page_header" / "00-header.png").write_bytes(_make_rgb_png(3840, 1646))
            (treat_media / "ios_search_results" / "00-search.png").write_bytes(_make_rgb_png(3840, 2560))

            handoff = ppo_experiment.compile_ppo_handoff(
                repo,
                no_policy_cfg,
                "header_search_cro",
                "<BASELINE_DELIVERY_ID>",
                {"bold_billboard": "del_treat_1"},
            )
            cmds = "\n".join(handoff["asc_execution_plan"])
            self.assertIn("PRODUCT_PAGE_HEADER_ASSET", cmds)
            self.assertIn("APP_STORE_SEARCH_RESULTS_ASSET", cmds)
            self.assertIn("asc product-pages experiments treatments localizations placements create", cmds)

    def test_creative_badges_and_auxiliary_screenshot_contract_and_provenance(self):
        self.assertEqual(
            studio_contract.check_creative_copy_compliance("Clean Header", "Clean Sub", ["26 Animals", "Local-First"]),
            [],
        )
        violations = studio_contract.check_creative_copy_compliance(
            "Clean Header", "Clean Sub", ["50% off", "visit example.com"]
        )
        self.assertTrue(any("pricing" in v for v in violations))
        self.assertTrue(any("external URLs" in v for v in violations))

        cfg = _base_config()
        header_card = next(c for c in cfg["cards"] if c["id"] == "00-header")
        header_card["auxiliaryScreenshot"] = "/api/inputs/abc123/capture.png"
        header_card["badges"] = ["A-Z Animals", "No Ads"]
        self.assertEqual(studio_contract.check_config(cfg)["project"]["id"], "demo-app")

        bad_badges = json.loads(json.dumps(cfg))
        bad_badges["cards"][2]["badges"] = ["One", "Two", "Three", "Four"]
        with self.assertRaisesRegex(ValueError, "at most 3"):
            studio_contract.check_config(bad_badges)

        rewritten = delivery_lifecycle.portable_recipe(cfg, {"api/inputs/abc123/capture.png"})
        rewritten_header = next(c for c in rewritten["cards"] if c["id"] == "00-header")
        self.assertEqual(rewritten_header["auxiliaryScreenshot"], "inputs/api/inputs/abc123/capture.png")

    def test_universal_swap_hint_and_ppo_unscoped_creative_video_paths(self):
        spec = asc_display_types.asc_upload_spec("ios_header_search_universal", "screenshot")
        hint = spec["standalone_swap_hint"]
        self.assertIn("--placement-type PRODUCT_PAGE_HEADER_ASSET --placement-id <OLD_PRODUCT_PAGE_HEADER_ASSET_PLACEMENT_ID>", hint)
        self.assertIn("--placement-type APP_STORE_SEARCH_RESULTS_ASSET --placement-id <OLD_APP_STORE_SEARCH_RESULTS_ASSET_PLACEMENT_ID>", hint)

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir)
            cfg = {
                "project": {"id": "demo-app", "name": "Demo App", "bundleId": "com.example.demo", "locales": ["en-US"]},
                "targets": ["ios_product_page_header"],
                "publishing": {"platform": "IOS", "appId": "123456789", "version": "1.0", "versionId": "v1"},
                "cards": [
                    {"id": "00-header", "headline": "Hero", "targets": ["ios_product_page_header"]},
                ],
                "previewVideo": {"enabled": True, "source": "captures/loop.mp4"},
                "experiments": {
                    "header_video_cro": {
                        "name": "Header Video CRO",
                        "trafficProportion": 25,
                        "hypothesis": "Motion header boosts conversion",
                        "control": {"cardOrder": ["00-header"]},
                        "treatments": {"vid": {"name": "Motion", "cardOrder": ["00-header"]}},
                    }
                },
            }
            # 1) Locale-scoped preview: media/en-US/preview/app_preview.mp4
            treat1_media = repo / "creative-releases" / "demo-app" / "IOS" / "1.0" / "del_loc" / "media"
            (treat1_media / "en-US" / "ios_product_page_header").mkdir(parents=True)
            (treat1_media / "en-US" / "ios_product_page_header" / "00-header.png").write_bytes(_make_rgb_png(3840, 1646))
            (treat1_media / "en-US" / "preview").mkdir(parents=True)
            (treat1_media / "en-US" / "preview" / "app_preview.mp4").write_bytes(b"mp4-locale")

            h1 = ppo_experiment.compile_ppo_handoff(repo, cfg, "header_video_cro", "<BASE>", {"vid": "del_loc"})
            cmds1 = "\n".join(h1["asc_execution_plan"])
            self.assertIn("asc asset-library videos upload", cmds1)
            self.assertIn("en-US/preview/app_preview.mp4", cmds1)
            self.assertIn("--video-id '<ASSET_ID>'", cmds1)

            # 2) Global unscoped preview: media/preview/app_preview.mp4 (even without locale dir)
            treat2_media = repo / "creative-releases" / "demo-app" / "IOS" / "1.0" / "del_glob" / "media"
            (treat2_media / "preview").mkdir(parents=True)
            (treat2_media / "preview" / "app_preview.mp4").write_bytes(b"mp4-global")

            h2 = ppo_experiment.compile_ppo_handoff(repo, cfg, "header_video_cro", "<BASE>", {"vid": "del_glob"})
            cmds2 = "\n".join(h2["asc_execution_plan"])
            self.assertIn("asc asset-library videos upload", cmds2)
            self.assertIn("media/preview/app_preview.mp4", cmds2)
            self.assertIn("PRODUCT_PAGE_HEADER_ASSET", cmds2)

    def test_ppo_handoff_global_preview_respects_preview_video_locales(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir)
            cfg = {
                "project": {
                    "id": "demo-app",
                    "name": "Demo App",
                    "bundleId": "com.example.demo",
                    "locales": ["en-US", "fr-FR"],
                },
                "targets": ["ios_product_page_header"],
                "publishing": {"platform": "IOS", "appId": "123456789", "version": "1.0", "versionId": "v1"},
                "cards": [
                    {"id": "00-header", "headline": "Hero", "targets": ["ios_product_page_header"]},
                ],
                "previewVideo": {"enabled": True, "source": "captures/loop.mp4", "locales": ["en-US"]},
                "experiments": {
                    "header_video_cro": {
                        "name": "Header Video CRO",
                        "trafficProportion": 25,
                        "hypothesis": "Motion header boosts conversion",
                        "control": {"cardOrder": ["00-header"]},
                        "treatments": {"vid": {"name": "Motion", "cardOrder": ["00-header"]}},
                    }
                },
            }
            # Case A: Both locale screenshots exist + global media/preview/app_preview.mp4
            treat_media = repo / "creative-releases" / "demo-app" / "IOS" / "1.0" / "del_mixed" / "media"
            for loc in ("en-US", "fr-FR"):
                (treat_media / loc / "ios_product_page_header").mkdir(parents=True)
                (treat_media / loc / "ios_product_page_header" / "00-header.png").write_bytes(_make_rgb_png(3840, 1646))
            (treat_media / "preview").mkdir(parents=True)
            (treat_media / "preview" / "app_preview.mp4").write_bytes(b"mp4-global")

            h_mixed = ppo_experiment.compile_ppo_handoff(repo, cfg, "header_video_cro", "<BASE>", {"vid": "del_mixed"})
            cmds_mixed = "\n".join(h_mixed["asc_execution_plan"])
            self.assertIn("asc asset-library videos upload", cmds_mixed)
            self.assertIn("media/preview/app_preview.mp4", cmds_mixed)
            self.assertIn("--video-id '<ASSET_ID>'", cmds_mixed)
            self.assertIn("asc asset-library images upload", cmds_mixed)
            self.assertIn("fr-FR/ios_product_page_header/00-header.png", cmds_mixed)
            self.assertIn("--image-id '<ASSET_ID>'", cmds_mixed)

            # Case B: Only global media/preview/app_preview.mp4 without locale directories
            treat_only_glob = repo / "creative-releases" / "demo-app" / "IOS" / "1.0" / "del_only_glob" / "media"
            (treat_only_glob / "preview").mkdir(parents=True)
            (treat_only_glob / "preview" / "app_preview.mp4").write_bytes(b"mp4-global")

            h_glob = ppo_experiment.compile_ppo_handoff(repo, cfg, "header_video_cro", "<BASE>", {"vid": "del_only_glob"})
            self.assertEqual(h_glob["treatments"][0]["locales"], ["en-US"])
            cmds_glob = "\n".join(h_glob["asc_execution_plan"])
            self.assertIn("--locale en-US", cmds_glob)
            self.assertNotIn("--locale fr-FR", cmds_glob)

    def test_measured_ppo_policy_rejects_creative_preview_video(self):
        import ppo_assessment

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = Path(tmp_dir)
            base_cfg = {
                "project": {
                    "id": "demo-app",
                    "name": "Demo App",
                    "bundleId": "com.example.demo",
                    "locales": ["en-US", "fr-FR"],
                },
                "targets": ["ios_product_page_header"],
                "publishing": {"platform": "IOS", "appId": "123456789", "version": "1.0", "versionId": "v1"},
                "cards": [
                    {"id": "00-header", "headline": "Hero", "targets": ["ios_product_page_header"]},
                ],
                "previewVideo": {"enabled": True, "source": "captures/loop.mp4", "locales": ["en-US"]},
                "experiments": {
                    "header_measured": {
                        "name": "Header Measured CRO",
                        "trafficProportion": 25,
                        "hypothesis": "Static artwork test",
                        "policy": {
                            "locales": ["en-US"],
                            "targets": ["ios_product_page_header"],
                            "testedChange": "Headline color",
                            "minRelativeLiftPct": 5,
                            "durationEstimateDays": 14,
                            "estimateSource": "historical",
                        },
                        "control": {"cardOrder": ["00-header"]},
                        "treatments": {"t1": {"name": "Warm", "cardOrder": ["00-header"]}},
                    }
                },
            }
            # 1) Enabled previewVideo on measured locale/target fails preflight & parse_experiments
            with self.assertRaisesRegex(ValueError, "static screenshots only"):
                ppo_assessment.preflight(base_cfg, base_cfg["experiments"]["header_measured"])

            # 2) Measured policy scoped to excluded fr-FR locale passes preflight
            fr_cfg = json.loads(json.dumps(base_cfg))
            fr_cfg["experiments"]["header_measured"]["policy"]["locales"] = ["fr-FR"]
            self.assertEqual(
                ppo_assessment.preflight(fr_cfg, fr_cfg["experiments"]["header_measured"])["status"],
                "ready",
            )

            # 3) On-disk creative preview video in a measured non-reorder delivery is rejected during handoff compilation
            no_pv_cfg = json.loads(json.dumps(base_cfg))
            no_pv_cfg.pop("previewVideo")
            no_pv_cfg["experiments"]["header_measured"]["treatments"]["t1"] = {
                "name": "Warm",
                "theme": {"headlineColor": "#FFFFFF"},
            }
            treat_media = repo / "creative-releases" / "demo-app" / "IOS" / "1.0" / "del_vid" / "media"
            (treat_media / "en-US" / "ios_product_page_header" / "preview").mkdir(parents=True)
            (treat_media / "en-US" / "ios_product_page_header" / "00-header.png").write_bytes(_make_rgb_png(3840, 1646))
            (treat_media / "en-US" / "ios_product_page_header" / "preview" / "app_preview.mp4").write_bytes(b"mp4")
            with self.assertRaisesRegex(ValueError, "static screenshots only"):
                ppo_experiment.compile_ppo_handoff(repo, no_pv_cfg, "header_measured", "del_base", {"t1": "del_vid"})


if __name__ == "__main__":
    unittest.main()
