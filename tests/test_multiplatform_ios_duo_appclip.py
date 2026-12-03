"""Regression tests for Issue #76: universal multi-platform, landscape iOS/iPad, iPhone Duo, multi-target previews, and App Clip."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parents[0]
SCRIPTS = ROOT / "plugins/app-store-creative/skills/app-store-creative/runtime/scripts"
SCHEMA_PATH = ROOT / "plugins/app-store-creative/skills/app-store-creative/runtime/schemas/creative.config.schema.json"
TYPES_TS_PATH = ROOT / "plugins/app-store-creative/studio/src/types.ts"

for _p in (str(SCRIPTS), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app_store_creative
import artifact_lifecycle
import asc_display_types
import asc_observation_adapter
import companion_generator
import cpp_campaign
import delivery_lifecycle
import export_engine
import ppo_experiment
import production_lifecycle
import publication_lifecycle
import release_review
import studio_contract
import validator
import video_engine
from test_v2_workflow import create_mock_png


NEW_TARGETS = {
    "iphone_6_9_landscape": (2868, 1320, 956, 440, 3.0),
    "iphone_6_7_landscape": (2796, 1290, 932, 430, 3.0),
    "iphone_6_5_landscape": (2688, 1242, 896, 414, 3.0),
    "iphone_5_5_landscape": (2208, 1242, 736, 414, 3.0),
    "iphone_duo_outer": (1398, 2034, 466, 678, 3.0),
    "iphone_duo_outer_landscape": (2034, 1398, 678, 466, 3.0),
    "iphone_duo_inner": (2007, 2853, 669, 951, 3.0),
    "iphone_duo_inner_landscape": (2853, 2007, 951, 669, 3.0),
    "ipad_13_landscape": (2752, 2064, 688, 516, 4.0),
    "ipad_12_9_landscape": (2732, 2048, 683, 512, 4.0),
    "app_clip_header": (1800, 1200, 600, 400, 3.0),
}


def _create_rgba_png(path: Path, width: int, height: int) -> None:
    import struct
    import zlib

    path.parent.mkdir(parents=True, exist_ok=True)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw = b"\x00" + b"\xFF" * (width * 4)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw * height)) + chunk(b"IEND", b"")
    path.write_bytes(data)


class TargetParityAndSpecsTests(unittest.TestCase):
    def test_all_new_targets_match_exact_integer_scaling_and_schema_parity(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        schema_targets = set(schema["properties"]["targets"]["items"]["enum"])
        variant_targets = set(schema["properties"]["cards"]["items"]["properties"]["variants"]["propertyNames"]["enum"])
        types_ts = TYPES_TS_PATH.read_text(encoding="utf-8")

        for target, (phys_w, phys_h, base_w, base_h, scale) in NEW_TARGETS.items():
            with self.subTest(target=target):
                self.assertIn(target, export_engine.TARGET_SPECS)
                self.assertIn(target, export_engine.TARGET_BASE_SCALING)
                self.assertEqual(export_engine.TARGET_SPECS[target]["width"], phys_w)
                self.assertEqual(export_engine.TARGET_SPECS[target]["height"], phys_h)
                got_bw, got_bh, got_scale, got_pw, got_ph = export_engine.get_target_scaling(target)
                self.assertEqual((got_bw, got_bh, got_scale, got_pw, got_ph), (base_w, base_h, scale, phys_w, phys_h))
                self.assertEqual(round(got_bw * got_scale), phys_w)
                self.assertEqual(round(got_bh * got_scale), phys_h)
                self.assertIn(target, schema_targets)
                self.assertIn(target, variant_targets)
                self.assertIsNotNone(re.search(rf"\b{re.escape(target)}\b", types_ts))

    def test_asc_display_types_and_upload_guidance(self):
        for duo_target in (
            "iphone_duo_outer",
            "iphone_duo_outer_landscape",
            "iphone_duo_inner",
            "iphone_duo_inner_landscape",
        ):
            self.assertEqual(asc_display_types.IOS_SCREENSHOT_TYPES[duo_target], "IPHONE_DUO")
            self.assertEqual(asc_display_types.ASSET_LIBRARY_PLACEMENT_GROUPS[duo_target], "IPHONE_DUO_PROFILE")
            self.assertEqual(asc_display_types.target_platform(duo_target), "IOS")
            spec = asc_display_types.asc_upload_spec(duo_target, "screenshot")
            self.assertEqual(spec["upload_method"], "asset-library")
            self.assertEqual(spec["placement_group"], "IPHONE_DUO_PROFILE")
            self.assertEqual(spec["display_type"], "IPHONE_DUO")

        self.assertEqual(asc_display_types.IOS_SCREENSHOT_TYPES["iphone_6_9_landscape"], "IPHONE_69")
        self.assertEqual(asc_display_types.IOS_SCREENSHOT_TYPES["ipad_13_landscape"], "IPAD_PRO_3GEN_129")
        self.assertEqual(asc_display_types.target_platform("mac_16_10"), "MAC_OS")
        self.assertEqual(asc_display_types.target_platform("app_clip_header"), "IOS")

        clip_spec = asc_display_types.asc_upload_spec("app_clip_header", "screenshot")
        self.assertEqual(clip_spec["upload_method"], "app-clips-header-images")
        self.assertEqual(clip_spec["dimensions"], [1800, 1200])
        self.assertIn("asc app-clips header-images create", clip_spec["command_hint"])

        self.assertEqual(asc_display_types.default_preview_dimensions("iphone_6_9_landscape"), (1920, 886))
        self.assertEqual(asc_display_types.default_preview_dimensions("iphone_6_9"), (886, 1920))
        self.assertEqual(asc_display_types.default_preview_dimensions("ipad_13_landscape"), (1600, 1200))
        self.assertEqual(asc_display_types.default_preview_dimensions("ipad_13"), (1200, 1600))
        self.assertEqual(asc_display_types.default_preview_dimensions("iphone_duo_inner_landscape"), (1920, 886))
        self.assertEqual(asc_display_types.default_preview_dimensions("iphone_duo_outer"), (886, 1920))
        self.assertEqual(asc_display_types.default_preview_dimensions("mac_16_10"), (1920, 1080))


class MultiPlatformUniversalWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        create_mock_png(self.root / "captures/mac.png", 2880, 1800)
        create_mock_png(self.root / "captures/iphone_land.png", 2868, 1320)
        create_mock_png(self.root / "captures/ipad_land.png", 2752, 2064)
        create_mock_png(self.root / "captures/duo_outer.png", 1398, 2034)
        create_mock_png(self.root / "captures/duo_inner_land.png", 2853, 2007)
        create_mock_png(self.root / "captures/app_clip.png", 1800, 1200)

        self.config = {
            "project": {
                "id": "keytales",
                "name": "KeyTales",
                "bundleId": "com.example.keytales",
                "defaultLocale": "en-US",
                "locales": ["en-US"],
            },
            "targets": [
                "mac_16_10",
                "iphone_6_9_landscape",
                "ipad_13_landscape",
                "iphone_duo_outer",
                "iphone_duo_inner_landscape",
                "app_clip_header",
            ],
            "publishing": {
                "platforms": {
                    "MAC_OS": {
                        "version": "1.2.0",
                        "targets": ["mac_16_10"],
                    },
                    "IOS": {
                        "version": "2.0.0",
                        "uploadMethod": "asset-library",
                        "targets": [
                            "iphone_6_9_landscape",
                            "ipad_13_landscape",
                            "iphone_duo_outer",
                            "iphone_duo_inner_landscape",
                            "app_clip_header",
                        ],
                    },
                }
            },
            "theme": {"background": {"type": "solid", "colors": ["#0F172A"]}},
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "cards": [
                {
                    "id": "hero",
                    "headline": "Type & Play",
                    "screenshot": "captures/iphone_land.png",
                    "variants": {
                        "mac_16_10": {"screenshot": "captures/mac.png", "layout": "mac_native_hero"},
                        "iphone_6_9_landscape": {"screenshot": "captures/iphone_land.png", "layout": "landscape_hero"},
                        "ipad_13_landscape": {"screenshot": "captures/ipad_land.png", "layout": "landscape_left"},
                        "iphone_duo_outer": {"screenshot": "captures/duo_outer.png", "layout": "phone_bottom"},
                        "iphone_duo_inner_landscape": {"screenshot": "captures/duo_inner_land.png", "layout": "landscape_hero"},
                        "app_clip_header": {"screenshot": "captures/app_clip.png", "layout": "app_clip_banner"},
                    },
                }
            ],
        }
        self.cfg_path = self.root / "creative.config.json"
        self.cfg_path.write_text(json.dumps(self.config, indent=2), encoding="utf-8")

    def _git(self, *args: str) -> str:
        res = subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True)
        return res.stdout.strip()

    def test_publishing_validation_rejects_mismatched_platform_targets_and_duplicates(self):
        bad_target = json.loads(json.dumps(self.config))
        bad_target["publishing"]["platforms"]["IOS"]["targets"].append("mac_16_10")
        with self.assertRaisesRegex(ValueError, "does not belong to platform IOS"):
            studio_contract.check_config(bad_target)

        bad_dup = json.loads(json.dumps(self.config))
        bad_dup["publishing"]["platforms"]["ios"] = {"version": "2.0.1"}
        with self.assertRaisesRegex(ValueError, "Duplicate publishing.platforms entry"):
            studio_contract.check_config(bad_dup)

    def test_ambiguous_multiplatform_produce_without_platform_raises(self):
        with self.assertRaisesRegex(ValueError, "pass --platform"):
            production_lifecycle.produce(self.root, self.cfg_path)

        with self.assertRaisesRegex(ValueError, "does not belong to platform IOS"):
            studio_contract.resolve_platform_scope(self.config, platform="IOS", targets=["mac_16_10"])

    def test_single_config_produces_seals_and_plans_separate_macos_and_ios_releases(self):
        self._git("init", "-q")
        self._git("config", "user.email", "test@example.invalid")
        self._git("config", "user.name", "Tester")

        def fake_run_export(repo_root, config_path=None, output_dir=None, targets=None, locales=None, progress=None, expected_revision=None):
            out = Path(output_dir)
            artifacts = []
            for loc in (locales or ["en-US"]):
                for tgt in (targets or []):
                    spec = export_engine.TARGET_SPECS[tgt]
                    rel = f"{loc}/{tgt}/hero.png"
                    create_mock_png(out / rel, spec["width"], spec["height"])
                    artifacts.append({
                        "card_id": "hero",
                        "target": tgt,
                        "locale": loc,
                        "path": str(out / rel),
                        "name": rel,
                        "browser_identity": {"status": "MOCK"},
                    })
            return {"status": "PASS", "errors": [], "total_rendered": len(artifacts), "artifacts": artifacts}

        with mock.patch("export_engine.run_export", side_effect=fake_run_export):
            mac_res = production_lifecycle.produce(self.root, self.cfg_path, platform="MAC_OS")
            ios_res = production_lifecycle.produce(self.root, self.cfg_path, platform="IOS")

        self.assertEqual(mac_res["status"], "PASS", mac_res["validation"].get("errors"))
        self.assertEqual(ios_res["status"], "PASS", ios_res["validation"].get("errors"))

        core = artifact_lifecycle.Lifecycle.from_configuration(self.root, self.cfg_path)
        mac_app = core.approve_design(mac_res["candidate_id"], mac_res["validation"]["id"], "owner", "human:mac-ok")
        ios_app = core.approve_design(ios_res["candidate_id"], ios_res["validation"]["id"], "owner", "human:ios-ok")
        mac_del = core.seal(mac_res["candidate_id"], mac_res["validation"]["id"], mac_app["id"])
        ios_del = core.seal(ios_res["candidate_id"], ios_res["validation"]["id"], ios_app["id"])

        self.assertEqual(mac_del["target"]["platform"], "MAC_OS")
        self.assertEqual(mac_del["target"]["version"], "1.2.0")
        self.assertEqual(ios_del["target"]["platform"], "IOS")
        self.assertEqual(ios_del["target"]["version"], "2.0.0")

        mac_manifest = json.loads((Path(mac_del["local_path"]) / "manifest.json").read_text())
        ios_manifest = json.loads((Path(ios_del["local_path"]) / "manifest.json").read_text())
        self.assertEqual([a["path"] for a in mac_manifest["assets"]], ["media/en-US/mac_16_10/hero.png"])
        self.assertEqual(
            [a["path"] for a in ios_manifest["assets"]],
            [
                "media/en-US/iphone_6_9_landscape/hero.png",
                "media/en-US/ipad_13_landscape/hero.png",
                "media/en-US/iphone_duo_outer/hero.png",
                "media/en-US/iphone_duo_inner_landscape/hero.png",
                "media/en-US/app_clip_header/hero.png",
            ],
        )

        self.assertTrue(delivery_lifecycle.verify_archive(Path(mac_del["local_path"]))["package_verified"])
        self.assertTrue(delivery_lifecycle.verify_archive(Path(ios_del["local_path"]))["package_verified"])

        # Per-platform release review plan should stay isolated to each platform
        mac_plan_diff = release_review.screenshot_plan(core, mac_del["id"], platform="MAC_OS")
        ios_plan_diff = release_review.screenshot_plan(core, ios_del["id"], platform="IOS")
        self.assertEqual([a["path"] for a in mac_plan_diff["assets"]], ["en-US/mac_16_10/hero.png"])
        self.assertEqual(len(ios_plan_diff["assets"]), 5)

        # Commit sealed packages to git and plan publications
        self._git("add", "creative.config.json", "captures", "creative-releases")
        self._git("commit", "-qm", "Seal universal release packages")
        commit = self._git("rev-parse", "HEAD")

        mac_pub = core.plan_publication(
            mac_del["id"],
            commit,
            {"app_id": "111", "version_id": "v-mac", "platform": "MAC_OS", "bundle_id": "com.example.keytales"},
        )
        ios_pub = core.plan_publication(
            ios_del["id"],
            commit,
            {"app_id": "111", "version_id": "v-ios", "platform": "IOS", "bundle_id": "com.example.keytales"},
        )
        self.assertEqual(mac_pub["target"]["platform"], "MAC_OS")
        self.assertEqual(ios_pub["target"]["platform"], "IOS")
        guidance_targets = {g["target"]: g for g in ios_pub["asc_guidance"]["targets"]}
        self.assertEqual(guidance_targets["iphone_duo_outer"]["placement_group"], "IPHONE_DUO_PROFILE")
        self.assertEqual(guidance_targets["iphone_duo_inner_landscape"]["upload_method"], "asset-library")
        self.assertEqual(guidance_targets["app_clip_header"]["upload_method"], "app-clips-header-images")


class MultiTargetPreviewAndValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "videos").mkdir(parents=True, exist_ok=True)
        (self.root / "videos/iphone_land.mov").write_bytes(b"iphone-land")
        (self.root / "videos/ipad_land.mov").write_bytes(b"ipad-land")
        (self.root / "videos/duo_land.mov").write_bytes(b"duo-land")
        (self.root / "videos/mac.mov").write_bytes(b"mac")
        create_mock_png(self.root / "captures/iphone_land.png", 2868, 1320)
        create_mock_png(self.root / "captures/ipad_land.png", 2752, 2064)
        create_mock_png(self.root / "captures/duo_land.png", 2853, 2007)
        create_mock_png(self.root / "captures/mac.png", 2880, 1800)

    def test_multi_target_preview_video_matrix_dimensions_and_validation(self):
        config = {
            "project": {"id": "demo", "name": "Demo", "bundleId": "com.example.demo", "locales": ["en-US"]},
            "targets": ["iphone_6_9_landscape", "ipad_13_landscape", "iphone_duo_inner_landscape", "mac_16_10"],
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "cards": [
                {
                    "id": "hero",
                    "headline": "Hello",
                    "variants": {
                        "iphone_6_9_landscape": {"screenshot": "captures/iphone_land.png"},
                        "ipad_13_landscape": {"screenshot": "captures/ipad_land.png"},
                        "iphone_duo_inner_landscape": {"screenshot": "captures/duo_land.png"},
                        "mac_16_10": {"screenshot": "captures/mac.png"},
                    },
                }
            ],
            "previewVideo": {
                "enabled": True,
                "fps": 30,
                "duration": 20,
                "allowSilentAudio": True,
                "targets": {
                    "iphone_6_9_landscape": {"source": "videos/iphone_land.mov"},
                    "ipad_13_landscape": {"source": "videos/ipad_land.mov"},
                    "iphone_duo_inner_landscape": {"source": "videos/duo_land.mov"},
                    "mac_16_10": {"source": "videos/mac.mov"},
                },
            },
        }
        cfg = self.root / "creative.config.json"
        cfg.write_text(json.dumps(config), encoding="utf-8")

        recorded_contracts = []

        def fake_execute(contract, output, receipt, frames):
            recorded_contracts.append((output.relative_to(self.root / "artifacts").as_posix(), contract["width"], contract["height"]))
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"mp4-" + str(contract["width"]).encode())
            receipt.write_text(json.dumps({"inputs": [], "outputs": []}))
            create_mock_png(frames, 64, 64)
            return {"output": {"probe": {"width": contract["width"], "height": contract["height"]}}}

        with mock.patch("video_engine.probe_video", return_value={"streams": [{"codec_type": "video"}]}), \
             mock.patch("produce_app_preview.execute", side_effect=fake_execute):
            res = video_engine.produce_preview_from_config(self.root, cfg, output_dir=self.root / "artifacts")

        self.assertEqual(
            sorted(recorded_contracts),
            [
                ("en-US/ipad_13_landscape/preview/app_preview.mp4", 1600, 1200),
                ("en-US/iphone_6_9_landscape/preview/app_preview.mp4", 1920, 886),
                ("en-US/iphone_duo_inner_landscape/preview/app_preview.mp4", 1920, 886),
                ("en-US/mac_16_10/preview/app_preview.mp4", 1920, 1080),
            ],
        )
        self.assertIn("en-US/ipad_13_landscape", res["videos"])

        # Populate matching screenshots for validator
        art = self.root / "artifacts"
        create_mock_png(art / "en-US/iphone_6_9_landscape/hero.png", 2868, 1320)
        create_mock_png(art / "en-US/ipad_13_landscape/hero.png", 2752, 2064)
        create_mock_png(art / "en-US/iphone_duo_inner_landscape/hero.png", 2853, 2007)
        create_mock_png(art / "en-US/mac_16_10/hero.png", 2880, 1800)

        def fake_inspect_video(path: Path):
            dims = {
                "iphone_6_9_landscape": (1920, 886),
                "ipad_13_landscape": (1600, 1200),
                "iphone_duo_inner_landscape": (1920, 886),
                "mac_16_10": (1920, 1080),
            }
            for key, (w, h) in dims.items():
                if key in str(path):
                    return {
                        "streams": [
                            {"codec_type": "video", "codec_name": "h264", "width": w, "height": h, "r_frame_rate": "30/1"},
                            {"codec_type": "audio", "codec_name": "aac"},
                        ],
                        "format": {"duration": "20.0"},
                    }
            raise AssertionError(f"Unexpected video path {path}")

        with mock.patch("validator.inspect_video_file", side_effect=fake_inspect_video), \
             mock.patch("validator.inspect_audio_loudness", return_value={"mean_volume": -18.0, "max_volume": -2.0}):
            validation = validator.run_validation(self.root, cfg, art)
        self.assertEqual(validation["status"], "PASS", validation.get("errors"))

    def test_universal_config_portrait_iphone_preview_no_longer_overridden_by_mac_target(self):
        config = {
            "project": {"id": "uni", "locales": ["en-US"]},
            "targets": ["mac_16_10", "iphone_6_9"],
            "cards": [{"id": "hero"}],
            "previewVideo": {
                "enabled": True,
                "source": "videos/iphone_land.mov",
                "orientation": "portrait",
                "allowSilentAudio": True,
                "duration": 20,
                "fps": 30,
            },
        }
        cfg = self.root / "creative.config.json"
        cfg.write_text(json.dumps(config), encoding="utf-8")
        art = self.root / "artifacts"
        create_mock_png(art / "en-US/mac_16_10/hero.png", 2880, 1800)
        create_mock_png(art / "en-US/iphone_6_9/hero.png", 1320, 2868)
        (art / "preview").mkdir(parents=True, exist_ok=True)
        (art / "preview/app_preview.mp4").write_bytes(b"portrait-iphone")
        probe = {
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 886, "height": 1920, "r_frame_rate": "30/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
            "format": {"duration": "20.0"},
        }
        with mock.patch("validator.inspect_video_file", return_value=probe), \
             mock.patch("validator.inspect_audio_loudness", return_value={"mean_volume": -16.0, "max_volume": -1.0}):
            res = validator.run_validation(self.root, cfg, art)
        self.assertEqual(res["status"], "PASS", res.get("errors"))

    def test_validator_rejects_swapped_landscape_and_alpha_app_clip_and_enforces_duo_slot_limit(self):
        # 1. Swapped portrait PNG placed in iphone_6_9_landscape directory must fail
        art = self.root / "artifacts"
        create_mock_png(art / "en-US/iphone_6_9_landscape/hero.png", 1320, 2868)
        cfg = self.root / "creative.config.json"
        cfg.write_text(json.dumps({
            "project": {"id": "land", "locales": ["en-US"]},
            "targets": ["iphone_6_9_landscape"],
            "cards": [{"id": "hero"}],
        }))
        res = validator.run_validation(self.root, cfg, art)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("Dimension mismatch for iphone_6_9_landscape" in e for e in res["errors"]))

        # 2. Alpha channel on app_clip_header fails; 24-bit RGB 1800x1200 passes
        art2 = self.root / "artifacts_clip"
        _create_rgba_png(art2 / "en-US/app_clip_header/hero.png", 1800, 1200)
        cfg2 = self.root / "clip.config.json"
        cfg2.write_text(json.dumps({
            "project": {"id": "clip", "locales": ["en-US"]},
            "targets": ["app_clip_header"],
            "cards": [{"id": "hero"}],
        }))
        res_alpha = validator.run_validation(self.root, cfg2, art2)
        self.assertEqual(res_alpha["status"], "FAIL")
        self.assertTrue(any("Alpha channel" in e for e in res_alpha["errors"]))

        create_mock_png(art2 / "en-US/app_clip_header/hero.png", 1800, 1200)
        res_ok = validator.run_validation(self.root, cfg2, art2)
        self.assertEqual(res_ok["status"], "PASS", res_ok.get("errors"))

        # 3. Mixed iphone_duo_outer + iphone_duo_inner_landscape passes when <= 10, fails when > 10
        art3 = self.root / "artifacts_duo"
        cards_6 = [{"id": f"c{i}"} for i in range(6)]
        for i in range(6):
            create_mock_png(art3 / f"en-US/iphone_duo_outer/c{i}.png", 1398, 2034)
            create_mock_png(art3 / f"en-US/iphone_duo_inner_landscape/c{i}.png", 2853, 2007)
        cfg3 = self.root / "duo.config.json"
        cfg3.write_text(json.dumps({
            "project": {"id": "duo", "locales": ["en-US"]},
            "targets": ["iphone_duo_outer", "iphone_duo_inner_landscape"],
            "cards": cards_6,
        }))
        res_over = validator.run_validation(self.root, cfg3, art3)
        self.assertEqual(res_over["status"], "FAIL")
        self.assertTrue(any("IPHONE_DUO" in e and "maximum is 10" in e for e in res_over["errors"]))

        # Reduce to 5 cards * 2 Duo targets = 10 total screenshots -> PASS
        art4 = self.root / "artifacts_duo_ok"
        cards_5 = [{"id": f"c{i}"} for i in range(5)]
        for i in range(5):
            create_mock_png(art4 / f"en-US/iphone_duo_outer/c{i}.png", 1398, 2034)
            create_mock_png(art4 / f"en-US/iphone_duo_inner_landscape/c{i}.png", 2853, 2007)
        cfg4 = self.root / "duo_ok.config.json"
        cfg4.write_text(json.dumps({
            "project": {"id": "duo", "locales": ["en-US"]},
            "targets": ["iphone_duo_outer", "iphone_duo_inner_landscape"],
            "cards": cards_5,
        }))
        res_duo_ok = validator.run_validation(self.root, cfg4, art4)
        self.assertEqual(res_duo_ok["status"], "PASS", res_duo_ok.get("errors"))

    def test_target_scoped_preview_with_poster_seals_and_verifies_archive(self):
        config = {
            "project": {"id": "kt", "name": "KeyTales", "bundleId": "com.example.kt", "locales": ["en-US"]},
            "targets": ["iphone_6_9_landscape", "ipad_13_landscape"],
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "cards": [
                {
                    "id": "hero",
                    "headline": "Type & Play",
                    "variants": {
                        "iphone_6_9_landscape": {"screenshot": "captures/iphone_land.png"},
                        "ipad_13_landscape": {"screenshot": "captures/ipad_land.png"},
                    },
                }
            ],
            "previewVideo": {
                "enabled": True,
                "fps": 30,
                "duration": 20,
                "posterRequired": True,
                "posterFrameTimeCode": "00:00:05:00",
                "allowSilentAudio": True,
                "targets": {
                    "iphone_6_9_landscape": {"source": "videos/iphone_land.mov"},
                    "ipad_13_landscape": {"source": "videos/ipad_land.mov"},
                },
            },
        }
        cfg = self.root / "creative.config.json"
        cfg.write_text(json.dumps(config), encoding="utf-8")

        def fake_run_export(repo_root, config_path=None, output_dir=None, targets=None, locales=None, progress=None, expected_revision=None):
            out = Path(output_dir)
            artifacts = []
            for loc in (locales or ["en-US"]):
                for tgt in (targets or []):
                    spec = export_engine.TARGET_SPECS[tgt]
                    rel = f"{loc}/{tgt}/hero.png"
                    create_mock_png(out / rel, spec["width"], spec["height"])
                    artifacts.append({
                        "card_id": "hero", "target": tgt, "locale": loc,
                        "path": str(out / rel), "name": rel, "browser_identity": {"status": "MOCK"},
                    })
            return {"status": "PASS", "errors": [], "total_rendered": len(artifacts), "artifacts": artifacts}

        def fake_execute(contract, output, receipt, frames):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"mp4-" + str(contract["width"]).encode())
            receipt.write_text(json.dumps({"inputs": [], "outputs": []}))
            create_mock_png(frames, 64, 64)
            return {"output": {"probe": {"width": contract["width"], "height": contract["height"]}}}

        def fake_extract(source, output, timestamp):
            data = Path(source).read_bytes()
            w, h = (1600, 1200) if b"1600" in data else (1920, 886)
            create_mock_png(Path(output), w, h)
            return {"tools": {}, "width": w, "height": h, "duration": 20.0}

        def fake_inspect_video(path: Path):
            w, h = (1600, 1200) if "ipad_13_landscape" in str(path) else (1920, 886)
            return {
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "width": w, "height": h, "r_frame_rate": "30/1"},
                    {"codec_type": "audio", "codec_name": "aac"},
                ],
                "format": {"duration": "20.0"},
            }

        with mock.patch("export_engine.run_export", side_effect=fake_run_export), \
             mock.patch("video_engine.probe_video", return_value={"streams": [{"codec_type": "video"}]}), \
             mock.patch("produce_app_preview.execute", side_effect=fake_execute), \
             mock.patch("managed_poster.extract", side_effect=fake_extract), \
             mock.patch("validator.inspect_video_file", side_effect=fake_inspect_video), \
             mock.patch("validator.inspect_audio_loudness", return_value={"mean_volume": -16.0, "max_volume": -1.0}):
            res = production_lifecycle.produce(self.root, cfg, with_video=True)

        self.assertEqual(res["status"], "PASS", res["validation"].get("errors"))
        core = artifact_lifecycle.Lifecycle.from_configuration(self.root, cfg)
        app = core.approve_design(res["candidate_id"], res["validation"]["id"], "owner", "human:video-ok")
        delivery = core.seal(res["candidate_id"], res["validation"]["id"], app["id"])
        manifest = json.loads((Path(delivery["local_path"]) / "manifest.json").read_text())
        asset_paths = [a["path"] for a in manifest["assets"]]
        self.assertIn("media/en-US/iphone_6_9_landscape/preview/app_preview.mp4", asset_paths)
        self.assertIn("media/en-US/iphone_6_9_landscape/preview/poster.png", asset_paths)
        self.assertIn("media/en-US/ipad_13_landscape/preview/app_preview.mp4", asset_paths)
        self.assertIn("media/en-US/ipad_13_landscape/preview/poster.png", asset_paths)
        self.assertTrue(delivery_lifecycle.verify_archive(Path(delivery["local_path"]))["package_verified"])


class CompanionAndCliTests(unittest.TestCase):
    def test_companion_renders_exact_aspect_ratios_and_platform_scope(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            cfg = root / "creative.config.json"
            cfg.write_text(json.dumps({
                "project": {"id": "kt", "name": "KeyTales", "bundleId": "com.example.kt", "locales": ["en-US"]},
                "targets": ["mac_16_10", "iphone_6_9_landscape", "iphone_duo_inner_landscape", "app_clip_header"],
                "publishing": {
                    "platforms": {
                        "MAC_OS": {"targets": ["mac_16_10"]},
                        "IOS": {"targets": ["iphone_6_9_landscape", "iphone_duo_inner_landscape", "app_clip_header"]},
                    }
                },
                "theme": {"background": {"type": "solid", "colors": ["#000"]}},
                "cards": [{"id": "hero", "headline": "Learn Typing"}],
            }))
            out_ios = root / "comp_ios.html"
            companion_generator.generate_companion(root, cfg, out_ios, platform="IOS")
            self.assertIn("aspect-ratio: 2868 / 1320", out_ios.read_text())

            out_duo = root / "comp_duo.html"
            companion_generator.generate_companion(root, cfg, out_duo, target="iphone_duo_inner_landscape")
            self.assertIn("aspect-ratio: 2853 / 2007", out_duo.read_text())

            out_clip = root / "comp_clip.html"
            companion_generator.generate_companion(root, cfg, out_clip, target="app_clip_header")
            self.assertIn("aspect-ratio: 1800 / 1200", out_clip.read_text())

    def test_cli_parsers_accept_platform_and_upload_method(self):
        parser = app_store_creative.build_parser()
        exp = parser.parse_args(["export", "--platform", "IOS", "--with-video"])
        self.assertEqual(exp.platform, "IOS")
        self.assertTrue(exp.with_video)

        comp = parser.parse_args(["companion", "--platform", "MAC_OS"])
        self.assertEqual(comp.platform, "MAC_OS")

        deliv = parser.parse_args(["delivery", "screenshot-plan", "--id", "del-1", "--platform", "IOS"])
        self.assertEqual(deliv.platform, "IOS")

        pub = parser.parse_args([
            "publication", "plan",
            "--delivery-id", "del-1",
            "--local-delivery",
            "--target", "target.json",
            "--upload-method", "asset-library",
        ])
        self.assertEqual(pub.upload_method, "asset-library")

    def test_card_targets_scoping_and_app_clip_single_image_limit(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            for rel in (
                "captures/iphone.png",
                "captures/clip.png",
            ):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
            create_mock_png(root / "captures/iphone.png", 2868, 1320)
            create_mock_png(root / "captures/clip.png", 1800, 1200)

            config = {
                "project": {"id": "kt", "name": "KeyTales", "bundleId": "com.example.kt", "locales": ["en-US"]},
                "targets": ["iphone_6_9_landscape", "app_clip_header"],
                "theme": {"background": {"type": "solid", "colors": ["#000"]}},
                "cards": [
                    {
                        "id": "store-1",
                        "headline": "Store 1",
                        "targets": ["iphone_6_9_landscape"],
                        "screenshot": "captures/iphone.png",
                    },
                    {
                        "id": "store-2",
                        "headline": "Store 2",
                        "targets": ["iphone_6_9_landscape"],
                        "screenshot": "captures/iphone.png",
                    },
                    {
                        "id": "clip-card",
                        "headline": "Clip Header",
                        "targets": ["app_clip_header"],
                        "screenshot": "captures/clip.png",
                    },
                ],
            }
            cfg = root / "creative.config.json"
            cfg.write_text(json.dumps(config), encoding="utf-8")

            studio_contract.check_config(config)
            self.assertEqual(
                validator.declared_screenshots(config),
                [
                    "en-US/iphone_6_9_landscape/store-1.png",
                    "en-US/iphone_6_9_landscape/store-2.png",
                    "en-US/app_clip_header/clip-card.png",
                ],
            )
            sources, errs = studio_contract.input_hashes(root, config, targets=["app_clip_header"], locales=["en-US"])
            self.assertEqual(errs, [])
            self.assertEqual(sources, {"captures/clip.png": studio_contract.digest((root / "captures/clip.png").read_bytes())})

            out_clip = root / "comp_clip.html"
            companion_generator.generate_companion(root, cfg, out_clip, target="app_clip_header")
            clip_html = out_clip.read_text()
            self.assertIn("clip-card", clip_html)
            self.assertNotIn("store-1", clip_html)

            art = root / "artifacts"
            create_mock_png(art / "en-US/iphone_6_9_landscape/store-1.png", 2868, 1320)
            create_mock_png(art / "en-US/iphone_6_9_landscape/store-2.png", 2868, 1320)
            create_mock_png(art / "en-US/app_clip_header/clip-card.png", 1800, 1200)
            res = validator.run_validation(root, cfg, art)
            self.assertEqual(res["status"], "PASS", res.get("errors"))

            # Adding a second App Clip card per locale must fail App Clip single-image validation
            config["cards"].append({
                "id": "clip-card-2",
                "headline": "Extra Clip",
                "targets": ["app_clip_header"],
                "screenshot": "captures/clip.png",
            })
            cfg.write_text(json.dumps(config), encoding="utf-8")
            create_mock_png(art / "en-US/app_clip_header/clip-card-2.png", 1800, 1200)
            fail_res = validator.run_validation(root, cfg, art)
            self.assertEqual(fail_res["status"], "FAIL")
            self.assertTrue(any("App Clip header for en-US has 2 images" in err for err in fail_res["errors"]))

            # Undeclared target on card.targets fails check_config
            config["cards"][0]["targets"] = ["nonexistent_target"]
            with self.assertRaises(ValueError):
                studio_contract.check_config(config)


class CodeReviewRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def test_video_merge_precedence_mixed_mode_and_path_traversal_guard(self):
        (self.root / "videos").mkdir(parents=True, exist_ok=True)
        for name in ("mac_en.mov", "zh_legacy.mov", "ja_phone.mov", "bgm.m4a"):
            (self.root / "videos" / name).write_bytes(name.encode())

        config = {
            "project": {"id": "p", "name": "P", "bundleId": "com.example.p", "locales": ["en-US", "zh-Hans", "ja"]},
            "targets": ["iphone_6_9", "mac_16_10"],
            "cards": [{"id": "hero", "headline": "Hi"}],
            "previewVideo": {
                "enabled": True,
                "fps": 30,
                "duration": 20,
                "allowSilentAudio": True,
                "targets": {
                    "mac_16_10": {"source": "videos/mac_en.mov"},
                },
            },
            "localizations": {
                "en-US": {
                    "previewVideo": {"source": "videos/zh_legacy.mov"}  # must NOT override targets.mac_16_10.source
                },
                "ja": {
                    "previewVideo": {"targets": {"iphone_6_9": {"source": "videos/ja_phone.mov"}}}
                },
            },
        }
        entries = {e["key"]: e for e in video_engine.resolve_preview_entries(config)}
        self.assertEqual(entries["en-US/mac_16_10"]["config"]["source"], "videos/mac_en.mov")
        self.assertEqual(entries["ja/iphone_6_9"]["config"]["source"], "videos/ja_phone.mov")
        self.assertEqual(entries["ja/mac_16_10"]["config"]["source"], "videos/mac_en.mov")

        # Mixed mode without global previewVideo.targets preserves non-target locale previews
        mixed = {
            "project": {"id": "m", "name": "M", "bundleId": "com.example.m", "locales": ["en-US", "ja"]},
            "targets": ["iphone_6_9"],
            "cards": [{"id": "hero", "headline": "Hi"}],
            "previewVideo": {"enabled": True, "source": "videos/zh_legacy.mov", "allowSilentAudio": True},
            "localizations": {
                "ja": {"previewVideo": {"targets": {"iphone_6_9": {"source": "videos/ja_phone.mov"}}}},
            },
        }
        mixed_entries = {e["key"]: e for e in video_engine.resolve_preview_entries(mixed)}
        self.assertIn("en-US", mixed_entries)
        self.assertEqual(mixed_entries["en-US"]["logical_path"], "en-US/preview/app_preview.mp4")
        self.assertIn("ja/iphone_6_9", mixed_entries)

        # Path traversal & symlink rejection + unsupported target rejection
        outside = Path(self.tmp.name).parent / f"outside_{self.tmp.name[-6:]}.mov"
        outside.write_bytes(b"secret")
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        with self.assertRaisesRegex(ValueError, "escapes project root"):
            video_engine._resolve_repo_media(self.root, f"../{outside.name}", "Preview source")
        with self.assertRaisesRegex(ValueError, "escapes project root"):
            video_engine._resolve_repo_media(self.root, "/etc/passwd", "Preview source")
        link = self.root / "videos/sym.mov"
        link.symlink_to(self.root / "videos/mac_en.mov")
        with self.assertRaisesRegex(ValueError, "symlink"):
            video_engine._resolve_repo_media(self.root, "videos/sym.mov", "Preview source")
        with self.assertRaisesRegex(ValueError, "does not support App Preview"):
            asc_display_types.default_preview_dimensions("app_clip_header")

    def test_studio_api_multiplatform_status_export_and_partial_locale_validation(self):
        import urllib.request
        create_mock_png(self.root / "captures/mac.png", 2880, 1800)
        create_mock_png(self.root / "captures/ios.png", 1320, 2868)
        config = {
            "project": {"id": "uni", "name": "Uni", "bundleId": "com.example.uni", "defaultLocale": "en-US", "locales": ["en-US", "zh-Hans"]},
            "targets": ["mac_16_10", "iphone_6_9"],
            "publishing": {
                "platforms": {
                    "MAC_OS": {"version": "1.0.0", "targets": ["mac_16_10"]},
                    "IOS": {"version": "2.0.0", "targets": ["iphone_6_9"]},
                }
            },
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "theme": {"background": {"type": "solid", "colors": ["#000"]}},
            "cards": [
                {
                    "id": "hero",
                    "headline": "Hello",
                    "screenshot": "captures/ios.png",
                    "variants": {
                        "mac_16_10": {"screenshot": "captures/mac.png"},
                        "iphone_6_9": {"screenshot": "captures/ios.png"},
                    },
                    "localizations": {},
                }
            ],
            "localizations": {"zh-Hans": {"hero": {"headline": "你好", "screenshot": "captures/ios.png"}}},
        }
        config["cards"][0]["variants"]["mac_16_10"]["localizations"] = {"zh-Hans": {"screenshot": "captures/mac.png"}}
        cfg = self.root / "creative.config.json"
        cfg.write_text(json.dumps(config), encoding="utf-8")

        def fake_run_export(repo_root, config_path=None, output_dir=None, targets=None, locales=None, progress=None, expected_revision=None):
            out = Path(output_dir)
            artifacts = []
            for loc in (locales or ["en-US", "zh-Hans"]):
                for tgt in (targets or []):
                    spec = export_engine.TARGET_SPECS[tgt]
                    rel = f"{loc}/{tgt}/hero.png"
                    create_mock_png(out / rel, spec["width"], spec["height"])
                    artifacts.append({
                        "card_id": "hero", "target": tgt, "locale": loc,
                        "path": str(out / rel), "name": rel, "browser_identity": {"status": "MOCK"},
                    })
            return {"status": "PASS", "errors": [], "total_rendered": len(artifacts), "artifacts": artifacts}

        with export_engine.LocalServerContext(self.root, cfg) as ctx, \
             mock.patch("export_engine.run_export", side_effect=fake_run_export):
            base = f"http://127.0.0.1:{ctx.port}"
            etag = studio_contract.revision(cfg)
            for plat in ("MAC_OS", "IOS"):
                req = urllib.request.Request(
                    base + "/api/export",
                    data=json.dumps({"scope": "all", "platform": plat}).encode(),
                    headers={"Content-Type": "application/json", "If-Match": etag},
                )
                with urllib.request.urlopen(req) as resp:
                    body = json.load(resp)
                    self.assertTrue(body["ok"], body)

            # /api/status?platform=... keeps MAC_OS and IOS candidates distinct instead of masking
            with urllib.request.urlopen(base + "/api/status?platform=MAC_OS") as resp:
                mac_status = json.load(resp)
            with urllib.request.urlopen(base + "/api/status?platform=IOS") as resp:
                ios_status = json.load(resp)
            self.assertNotEqual(mac_status["candidate_id"], ios_status["candidate_id"])
            self.assertIn("MAC_OS", ios_status["candidates_by_platform"])
            self.assertIn("IOS", ios_status["candidates_by_platform"])

            # Single-locale selected export passes validation (C1), but cannot be sealed as full release
            req_sel = urllib.request.Request(
                base + "/api/export",
                data=json.dumps({"scope": "selected", "target": "iphone_6_9", "locale": "en-US"}).encode(),
                headers={"Content-Type": "application/json", "If-Match": etag},
            )
            with urllib.request.urlopen(req_sel) as resp:
                sel_body = json.load(resp)
            self.assertTrue(sel_body["ok"], sel_body)
            core = artifact_lifecycle.Lifecycle.from_configuration(self.root, cfg)
            sel_cand = sel_body["result"]["candidate_id"]
            sel_val = sel_body["validation"]["id"]
            sel_app = core.approve_design(sel_cand, sel_val, "owner", "human:partial")
            with self.assertRaisesRegex(ValueError, "partial-locale"):
                core.seal(sel_cand, sel_val, sel_app["id"])

    def test_audio_source_sealed_portability_and_validation_and_contract_guards(self):
        self.assertRaisesRegex(ValueError, "multiple platforms", studio_contract.resolve_platform_scope, {
            "project": {"id": "p", "name": "P", "bundleId": "b"},
            "targets": ["mac_16_10", "iphone_6_9"],
            "cards": [{"id": "c"}],
        }, targets=["mac_16_10", "iphone_6_9"])

        # audioSource rewritten into inputs/ inside portable_recipe and verified in archive (H1)
        create_mock_png(self.root / "captures/ios.png", 1320, 2868)
        (self.root / "videos").mkdir(parents=True, exist_ok=True)
        (self.root / "videos/rec.mov").write_bytes(b"vid")
        (self.root / "videos/bgm.m4a").write_bytes(b"aud")
        cfg = self.root / "creative.config.json"
        config = {
            "project": {"id": "aud", "name": "Aud", "bundleId": "com.example.aud", "locales": ["en-US"]},
            "targets": ["iphone_6_9"],
            "publishing": {"platforms": {"IOS": {"version": "1.0.0"}}},
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "theme": {"background": {"type": "solid", "colors": ["#000"]}},
            "cards": [{"id": "hero", "headline": "Hi", "screenshot": "captures/ios.png"}],
            "previewVideo": {
                "enabled": True, "fps": 30, "duration": 20, "allowSilentAudio": True,
                "targets": {"iphone_6_9": {"source": "videos/rec.mov", "audioSource": "videos/bgm.m4a"}},
            },
        }
        cfg.write_text(json.dumps(config), encoding="utf-8")

        def fake_run_export(repo_root, config_path=None, output_dir=None, targets=None, locales=None, progress=None, expected_revision=None):
            out = Path(output_dir)
            rel = "en-US/iphone_6_9/hero.png"
            create_mock_png(out / rel, 1320, 2868)
            return {"status": "PASS", "errors": [], "total_rendered": 1, "artifacts": [{
                "card_id": "hero", "target": "iphone_6_9", "locale": "en-US",
                "path": str(out / rel), "name": rel, "browser_identity": {"status": "MOCK"},
            }]}

        def fake_execute(contract, output, receipt, frames):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"mp4")
            receipt.write_text(json.dumps({"inputs": [], "outputs": []}))
            create_mock_png(frames, 64, 64)
            return {"output": {"probe": {"width": 886, "height": 1920}}}

        probe = {
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 886, "height": 1920, "r_frame_rate": "30/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
            "format": {"duration": "20.0"},
        }
        with mock.patch("export_engine.run_export", side_effect=fake_run_export), \
             mock.patch("video_engine.probe_video", return_value={"streams": [{"codec_type": "video"}]}), \
             mock.patch("produce_app_preview.execute", side_effect=fake_execute), \
             mock.patch("validator.inspect_video_file", return_value=probe), \
             mock.patch("validator.inspect_audio_loudness", return_value={"mean_volume": -16.0, "max_volume": -1.0}):
            res = production_lifecycle.produce(self.root, cfg, with_video=True)
        self.assertEqual(res["status"], "PASS", res.get("validation"))
        core = artifact_lifecycle.Lifecycle.from_configuration(self.root, cfg)
        app = core.approve_design(res["candidate_id"], res["validation"]["id"], "owner", "human:aud-ok")
        delivery = core.seal(res["candidate_id"], res["validation"]["id"], app["id"])
        recipe = json.loads((Path(delivery["local_path"]) / "recipe/config.json").read_text())
        self.assertEqual(recipe["previewVideo"]["targets"]["iphone_6_9"]["audioSource"], "inputs/videos/bgm.m4a")
        self.assertTrue(delivery_lifecycle.verify_archive(Path(delivery["local_path"]))["package_verified"])

        # Contract & validator guards (H3, H7, M1)
        bad_bool = json.loads(json.dumps(config))
        bad_bool["previewVideo"]["duration"] = True
        with self.assertRaisesRegex(ValueError, "duration"):
            studio_contract.check_config(bad_bool)

        bad_var = json.loads(json.dumps(config))
        bad_var["cards"][0]["variants"] = {"iphone_69": {"headline": "typo"}}
        with self.assertRaisesRegex(ValueError, "unknown device"):
            studio_contract.check_config(bad_var)

        bad_loc = json.loads(json.dumps(config))
        bad_loc["previewVideo"]["targets"]["iphone_6_9"]["locales"] = ["bad-loc"]
        with self.assertRaisesRegex(ValueError, "locales"):
            validator._validate_declared_preview_locales(bad_loc)

    def test_app_clip_observation_ppo_platforms_cpp_landscape_and_bgm_repo_flag(self):
        # 1. App Clip header observation adapter (H2)
        plan = {
            "target": {"app_id": "app", "version_id": "v1", "platform": "IOS", "bundle_id": "b"},
            "assets": [{
                "artifact_id": "a" * 32,
                "path": "del/media/en-US/app_clip_header/clip.png",
                "role": "screenshot",
                "surface": "app_clip_header",
                "sha256": "b" * 64,
                "source_checksum": "c" * 32,
            }],
        }
        clip_resp = json.dumps({
            "appClipDefaultExperienceLocalizationId": "loc-clip-1",
            "data": {
                "type": "appClipHeaderImages",
                "id": "hdr-1",
                "attributes": {
                    "sourceFileChecksum": "c" * 32,
                    "assetDeliveryState": {"state": "COMPLETE"},
                    "imageAsset": {"width": 1800, "height": 1200},
                },
            },
        }).encode()
        obs = asc_observation_adapter.screenshot_observations(plan, clip_resp, {
            "target": plan["target"],
            "artifact_id": "a" * 32,
            "localization_id": "loc-clip-1",
            "remote_id": "hdr-1",
            "observed_at": "2026-12-02T10:00:00+00:00",
            "evidence_reference": "asc:clip-1",
        })
        by_gate = {row["gate"]: row["facts"] for row in obs}
        self.assertEqual(by_gate["upload"], {"found": True, "source_checksum": "c" * 32})
        self.assertEqual(by_gate["processing"], {"processing_state": "COMPLETE"})
        self.assertEqual(by_gate["media"], {"image_width": 1800, "image_height": 1200})

        # Multi-target legacy locale preview guidance (H2)
        guidance = publication_lifecycle.asc_delivery_guidance(
            {"assets": [{"path": "media/en-US/preview/app_preview.mp4", "role": "preview"}]},
            {"targets": ["iphone_6_9_landscape", "app_clip_header"], "publishing": {"platforms": {"IOS": {"uploadMethod": "asset-library"}}}},
            delivery_target={"platform": "IOS", "targets": ["iphone_6_9_landscape", "app_clip_header"]},
        )
        self.assertEqual([item["target"] for item in guidance["targets"]], ["iphone_6_9_landscape"])

        # 2. PPO multi-platform version & IPHONE_DUO Asset Library commands (H5)
        duo_dir = self.root / "creative-releases/p/IOS/2.4.0/del-1/media/en-US/iphone_duo_outer"
        duo_dir.mkdir(parents=True)
        (self.root / "creative-releases/p/IOS/2.4.0/del-1/media/en-US/app_clip_header").mkdir(parents=True)
        handoff = ppo_experiment.compile_ppo_handoff(
            self.root,
            {
                "project": {"id": "p", "name": "P", "bundleId": "com.example.p", "appStoreId": "12345"},
                "publishing": {"platforms": {"IOS": {"version": "2.4.0", "uploadMethod": "asset-library"}}},
                "cards": [{"id": "hero"}],
                "experiments": {
                    "exp1": {
                        "name": "Exp 1",
                        "trafficProportion": 25,
                        "platform": "IOS",
                        "treatments": {"t1": {"name": "T1"}},
                    }
                },
            },
            "exp1",
            "base-1",
            {"t1": "del-1"},
        )
        self.assertEqual(handoff["project"]["version"], "2.4.0")
        upload_cmds = [c for c in handoff["asc_execution_plan"] if "screenshot-sets upload" in c]
        self.assertEqual(len(upload_cmds), 1)
        self.assertIn("--asset-library --placement-group IPHONE_DUO_PROFILE", upload_cmds[0])

        # 3. CPP rejects app_clip_header & swapped landscape dimensions (M3)
        campaign = self.root / ".creative/cpp/camp-1"
        campaign.mkdir(parents=True)
        rel_doc = self.root / "release.txt"
        rel_doc.write_text("Landscape gameplay release notes")
        shot = self.root / "port.png"
        create_mock_png(shot, 1320, 2868)
        ref = lambda p: {"path": str(p.relative_to(self.root)), "sha256": studio_contract.digest(p.read_bytes())}
        loc = {"media": {"iphone_6_9_landscape": ["a1"]}, "promotionalText": "Play now", "keywords": ["play"]}
        (campaign / "brief.json").write_text(json.dumps({
            "schemaVersion": 1, "campaignKey": "camp-1", "appId": "123", "bundleId": "com.example.p",
            "platform": "ios", "audience": "Kids", "channel": "search", "intent": "Play",
            "locales": ["en-US"], "targets": ["iphone_6_9_landscape"], "releaseEvidence": ref(rel_doc),
        }))
        (campaign / "proposal.json").write_text(json.dumps({
            "schemaVersion": 1, "decision": "createPage", "name": "Camp",
            "rationale": "Landscape showcase", "localizations": {"en-US": loc},
            "claims": [{"text": "Play now", "evidenceRefs": ["acc"]}],
        }))
        (campaign / "inventory.json").write_text(json.dumps({
            "schemaVersion": 1, "appId": "123", "bundleId": "com.example.p", "complete": True,
            "observedAt": "2026-12-02T10:00:00Z", "pages": [], "approvedKeywords": {"en-US": ["play"]},
            "assets": {"a1": {**ref(shot), "locale": "en-US", "target": "iphone_6_9_landscape", "role": "screenshot", "artifactId": "a1"}},
            "defaultPage": {"localizations": {"en-US": loc}},
            "evidence": {"acc": {**ref(rel_doc), "supports": ["Play now"], "releaseSha256": ref(rel_doc)["sha256"]}},
        }))
        with self.assertRaisesRegex(ValueError, "Landscape screenshot dimensions"):
            cpp_campaign.compile_plan(self.root, "camp-1")

        # App Clip header is also rejected for CPP screenshot sets
        clip_shot = self.root / "clip.png"
        create_mock_png(clip_shot, 1800, 1200)
        clip_loc = {"media": {"app_clip_header": ["c1"]}, "promotionalText": "Play now", "keywords": ["play"]}
        (campaign / "brief.json").write_text(json.dumps({
            "schemaVersion": 1, "campaignKey": "camp-1", "appId": "123", "bundleId": "com.example.p",
            "platform": "ios", "audience": "Kids", "channel": "search", "intent": "Play",
            "locales": ["en-US"], "targets": ["app_clip_header"], "releaseEvidence": ref(rel_doc),
        }))
        (campaign / "proposal.json").write_text(json.dumps({
            "schemaVersion": 1, "decision": "createPage", "name": "Camp",
            "rationale": "Clip test", "localizations": {"en-US": clip_loc},
            "claims": [{"text": "Play now", "evidenceRefs": ["acc"]}],
        }))
        (campaign / "inventory.json").write_text(json.dumps({
            "schemaVersion": 1, "appId": "123", "bundleId": "com.example.p", "complete": True,
            "observedAt": "2026-12-02T10:00:00Z", "pages": [], "approvedKeywords": {"en-US": ["play"]},
            "assets": {"c1": {**ref(clip_shot), "locale": "en-US", "target": "app_clip_header", "role": "screenshot", "artifactId": "c1"}},
            "defaultPage": {"localizations": {"en-US": clip_loc}},
            "evidence": {"acc": {**ref(rel_doc), "supports": ["Play now"], "releaseSha256": ref(rel_doc)["sha256"]}},
        }))
        with self.assertRaisesRegex(ValueError, "Unsupported CPP.*target"):
            cpp_campaign.compile_plan(self.root, "camp-1")

        # 4. bgm subcommands accept --repo after action (M4 / AGENTS.md §3)
        bgm_args = app_store_creative.build_parser().parse_args(["bgm", "scan", "--repo", str(self.root)])
        self.assertEqual(bgm_args.repo, self.root)

    def test_pr77_review_findings_regressions(self):
        import ppo_assessment
        import studio_server
        from unittest.mock import Mock

        # T2 / T9: publication_assets poster timecode precedence (global < locale < global.targets < locale.targets)
        pub_assets = publication_lifecycle.publication_assets(
            {
                "assets": [{
                    "path": "media/en-US/iphone_6_9/preview/app_preview.mp4",
                    "artifact_id": "a" * 32,
                    "role": "preview",
                    "sha256": "b" * 64,
                }]
            },
            {
                "previewVideo": {
                    "enabled": True,
                    "posterFrameTimeCode": "00:00:01:00",
                    "targets": {"iphone_6_9": {"source": "v.mov", "posterFrameTimeCode": "00:00:07:00"}},
                },
                "localizations": {
                    "en-US": {"previewVideo": {"posterFrameTimeCode": "00:00:03:00"}}
                },
            },
        )
        self.assertEqual(pub_assets[0]["poster_frame_time_code"], "00:00:07:00")

        # T3: ppo_assessment.reproduction_project prunes incompatible publishing.platforms
        rel_dir = self.root / "rel/app-u/IOS/1.0/del-win"
        (rel_dir / "recipe/inputs").mkdir(parents=True)
        cap = self.root / "cap.png"
        create_mock_png(cap, 1320, 2868)
        cap_sha = studio_contract.digest(cap.read_bytes())
        (rel_dir / "recipe/inputs/cap.png").write_bytes(cap.read_bytes())
        (rel_dir / "manifest.json").write_text(json.dumps({
            "recipe_inputs": [{"path": "recipe/inputs/cap.png", "sha256": cap_sha}]
        }))
        uni_cfg = {
            "project": {"id": "app-u", "name": "App U", "bundleId": "com.example.u", "defaultLocale": "en-US", "locales": ["en-US"]},
            "targets": ["iphone_6_9", "mac_16_10"],
            "publishing": {
                "platforms": {
                    "IOS": {"appId": "111", "version": "1.0", "targets": ["iphone_6_9"]},
                    "MAC_OS": {"appId": "222", "version": "2.0", "targets": ["mac_16_10"]},
                }
            },
            "storage": {"releaseRoot": "rel", "publicationRoot": "pub"},
            "theme": {"background": {"type": "solid", "colors": ["#000"]}},
            "cards": [{"id": "hero", "headline": "Hi", "screenshot": "cap.png"}],
        }
        repro_root, repro_cfg_path = ppo_assessment.reproduction_project(
            self.root,
            uni_cfg,
            {
                "project": {"id": "app-u", "platform": "IOS", "version": "1.0"},
                "selected_delivery": "del-win",
                "selected_treatment": "t1",
                "measured_scope": {"targets": ["iphone_6_9"], "locales": ["en-US"]},
            },
            uni_cfg,
            execute=True,
        )
        repro_cfg = json.loads(repro_cfg_path.read_text())
        self.assertEqual(list(repro_cfg["publishing"]["platforms"].keys()), ["IOS"])
        studio_contract.check_config(repro_cfg)

        # T4: _resolve_repo_media rejects symlinked parent directory
        real_dir = self.root / "outside_dir"
        real_dir.mkdir(exist_ok=True)
        (real_dir / "clip.mov").write_bytes(b"mov")
        sym_dir = self.root / "media_symlink_dir"
        sym_dir.symlink_to(real_dir)
        with self.assertRaisesRegex(ValueError, "symlink"):
            video_engine._resolve_repo_media(self.root, "media_symlink_dir/clip.mov", "Preview source")

        # T13: app_clip_header_facts requires explicit localization identity
        missing_loc_resp = {
            "data": {
                "type": "appClipHeaderImages",
                "id": "hdr-1",
                "attributes": {"assetDeliveryState": {"state": "COMPLETE"}},
            }
        }
        with self.assertRaisesRegex(ValueError, "identify its localization"):
            asc_observation_adapter.app_clip_header_facts(missing_loc_resp, "loc-clip-1", "hdr-1")
        rel_loc_resp = {
            "data": {
                "type": "appClipHeaderImages",
                "id": "hdr-1",
                "attributes": {"assetDeliveryState": {"state": "COMPLETE"}},
                "relationships": {"appClipDefaultExperienceLocalization": {"data": {"type": "loc", "id": "loc-clip-2"}}},
            }
        }
        with self.assertRaisesRegex(ValueError, "differs from the requested scope"):
            asc_observation_adapter.app_clip_header_facts(rel_loc_resp, "loc-clip-1", "hdr-1")

        # T6 & T7: policy experiment keeps platform appId and compile_reproduction_plan scopes targets
        policy_uni = json.loads(json.dumps(uni_cfg))
        policy_uni["publishing"]["platforms"]["IOS"]["appId"] = "999888"
        policy_uni["experiments"] = {
            "exp_p": {
                "name": "Policy Exp",
                "trafficProportion": 50,
                "platform": "IOS",
                "policy": {"testedChange": "Hero headline", "locales": ["en-US"], "targets": ["iphone_6_9"]},
                "treatments": {"t1": {"name": "T1"}},
            }
        }
        policy_handoff = ppo_experiment.compile_ppo_handoff(self.root, policy_uni, "exp_p", "del-base", {"t1": "del-win"})
        self.assertEqual(policy_handoff["project"]["app_id"], "999888")
        repro_plan = ppo_experiment.ppo_reproduce_plan(policy_uni, "exp_p", "t1")
        self.assertEqual(repro_plan["scope"]["targets"], ["iphone_6_9"])

        # T8: resolve_platform_scope rejects undeclared mapped target on inferred platform
        with self.assertRaisesRegex(ValueError, "does not belong to platform IOS"):
            studio_contract.resolve_platform_scope(uni_cfg | {"targets": ["iphone_6_9", "ipad_13", "mac_16_10"]}, targets=["ipad_13"])

        # T12: publishing.platforms rejects TV_OS/VISION_OS with clear error
        tv_cfg = json.loads(json.dumps(uni_cfg))
        tv_cfg["publishing"]["platforms"] = {"TV_OS": {"version": "1.0"}}
        with self.assertRaisesRegex(ValueError, "not supported yet"):
            studio_contract.check_config(tv_cfg)

        # T11: release_review.screenshot_plan rejects mismatched platform config
        class _FakeCore:
            def __init__(self, root_path, cfg_obj):
                self.paths = Mock(project=root_path)
                self.config = cfg_obj
                self._delivery = {
                    "id": "del-mac",
                    "project_id": "app-u",
                    "target": {"platform": "MAC_OS", "version": "2.0"},
                }
            def _read(self, kind, ident):
                return self._delivery

        with self.assertRaisesRegex(ValueError, "same project and platform"):
            release_review.screenshot_plan(
                _FakeCore(self.root, {
                    "project": {"id": "app-u", "name": "U", "bundleId": "com.example.u"},
                    "targets": ["iphone_6_9"],
                    "cards": [{"id": "hero", "screenshot": "cap.png"}],
                }),
                "del-mac",
            )

        # T15 (server guard): google_play target in multi-platform project does not pass ANDROID to resolve_platform_scope
        gp_cfg = {
            "project": {"id": "app-u", "name": "U", "bundleId": "com.example.u", "defaultLocale": "en-US", "locales": ["en-US"]},
            "targets": ["iphone_6_9", "mac_16_10", "google_play_phone"],
            "publishing": {"platforms": {"IOS": {"version": "1.0", "targets": ["iphone_6_9"]}, "MAC_OS": {"version": "2.0", "targets": ["mac_16_10"]}}},
            "theme": {"background": {"type": "solid", "colors": ["#000"]}},
            "cards": [{"id": "hero", "headline": "Hi", "screenshot": "cap.png"}],
        }
        gp_cfg_path = self.root / "creative.gp.json"
        gp_cfg_path.write_text(json.dumps(gp_cfg))
        handler = object.__new__(studio_server.StudioRequestHandler)
        handler.repo_root = self.root
        handler.config_path = gp_cfg_path
        handler.path = "/api/export"
        handler.job = {}
        raw_body = json.dumps({"scope": "all", "target": "google_play_phone", "locale": "en-US"}).encode()
        import configuration_layers
        rev = '"' + configuration_layers.load(self.root, gp_cfg_path).revision + '"'
        handler.headers = {"Content-Type": "application/json", "Content-Length": str(len(raw_body)), "If-Match": rev}
        handler.connection = Mock()
        import io
        handler.rfile = io.BytesIO(raw_body)
        handler._local_request = Mock(return_value=True)
        handler._json = Mock()
        with mock.patch("production_lifecycle.produce", return_value={"status": "PASS", "validation": {"status": "PASS", "errors": []}, "export": {"total_rendered": 1}, "candidate_id": "c1", "run_id": "r1"}) as mocked_produce:
            handler.do_POST()
        self.assertIsNone(mocked_produce.call_args.kwargs["platform"])

    def test_pr77_codex_followup_regressions(self):
        import artifact_lifecycle
        import ppo_assessment

        cap_ios = self.root / "cap_ios.png"
        cap_mac = self.root / "cap_mac.png"
        create_mock_png(cap_ios, 1320, 2868)
        create_mock_png(cap_mac, 2880, 1800)

        cfg_obj = {
            "project": {
                "id": "app-t16",
                "name": "App T16",
                "bundleId": "com.example.t16",
                "appStoreId": "111222333",
                "defaultLocale": "en-US",
                "locales": ["en-US"],
            },
            "targets": ["iphone_6_9", "mac_16_10"],
            "publishing": {
                "platforms": {
                    "IOS": {"appId": "111222333", "version": "1.0", "targets": ["iphone_6_9"]},
                    "MAC_OS": {"appId": "444555666", "version": "2.0", "targets": ["mac_16_10"]},
                }
            },
            "storage": {"releaseRoot": "releases", "publicationRoot": "pubs"},
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "theme": {"background": {"type": "solid", "colors": ["#000000"]}},
            "cards": [
                {"id": "ios_hero", "headline": "iOS", "screenshot": "cap_ios.png", "targets": ["iphone_6_9"]},
                {"id": "mac_hero", "headline": "Mac", "screenshot": "cap_mac.png", "targets": ["mac_16_10"]},
            ],
            "experiments": {
                "exp_ios": {
                    "name": "iOS Policy Exp",
                    "trafficProportion": 50,
                    "platform": "IOS",
                    "policy": {"testedChange": "Test headline", "locales": ["en-US"], "targets": ["iphone_6_9"]},
                    "treatments": {"t1": {"name": "Treatment 1"}},
                }
            },
        }
        cfg_path = self.root / "creative.t16.json"
        cfg_path.write_text(json.dumps(cfg_obj), encoding="utf-8")

        # T16: explicit --variant --execute forwards resolved platform, targets, and locales
        with mock.patch(
            "production_lifecycle.produce",
            return_value={"status": "PASS", "candidate_id": "c1", "run_id": "r1"},
        ) as mocked_produce:
            repro_res = app_store_creative.run(
                app_store_creative.build_parser().parse_args([
                    "ppo", "--repo", str(self.root), "reproduce",
                    "--config", str(cfg_path),
                    "--experiment", "exp_ios",
                    "--variant", "t1",
                    "--execute",
                ])
            )
        Path(repro_res["config_path"]).unlink(missing_ok=True)
        self.assertEqual(mocked_produce.call_args.kwargs["platform"], "IOS")
        self.assertEqual(mocked_produce.call_args.kwargs["targets"], ["iphone_6_9"])
        self.assertEqual(mocked_produce.call_args.kwargs["locales"], ["en-US"])

        # T17: deployed_assets & bind succeed when universal config scopes cards per target
        def fake_ios_export(repo_root, config_path=None, output_dir=None, targets=None, locales=None, progress=None, expected_revision=None):
            out = Path(output_dir)
            rel = "en-US/iphone_6_9/ios_hero.png"
            create_mock_png(out / rel, 1320, 2868)
            return {
                "status": "PASS",
                "errors": [],
                "total_rendered": 1,
                "artifacts": [{
                    "card_id": "ios_hero", "target": "iphone_6_9", "locale": "en-US",
                    "path": str(out / rel), "name": rel, "browser_identity": {"status": "MOCK"},
                }],
            }

        with mock.patch("export_engine.run_export", side_effect=fake_ios_export):
            prod = production_lifecycle.produce(self.root, cfg_path, platform="IOS")
        self.assertEqual(prod["status"], "PASS", prod.get("validation"))
        core = artifact_lifecycle.Lifecycle.from_configuration(self.root, cfg_path)
        approval = core.approve_design(prod["candidate_id"], prod["validation"]["id"], "owner", "human:t17")
        delivery = core.seal(prod["candidate_id"], prod["validation"]["id"], approval["id"])

        handoff_path = self.root / "t17-handoff.json"
        handoff = ppo_experiment.compile_ppo_handoff(
            self.root, cfg_obj, "exp_ios", delivery["id"], {"t1": delivery["id"]}, output_path=handoff_path
        )
        binding = ppo_assessment.bind(self.root, cfg_obj, handoff_path, "111222333", "asc-exp-1", {"t1": "remote-t1"})
        self.assertIn("en-US/iphone_6_9/ios_hero.png", binding["assets"]["original"])
        self.assertNotIn("en-US/iphone_6_9/mac_hero.png", binding["assets"]["original"])
        self.assertEqual(set(handoff["policy"]["targets"]), {"iphone_6_9"})

    def test_pr77_codex_round3_regressions(self):
        import ppo_assessment

        cap_ios = self.root / "cap_ios3.png"
        cap_mac = self.root / "cap_mac3.png"
        create_mock_png(cap_ios, 1320, 2868)
        create_mock_png(cap_mac, 2880, 1800)

        # 1. PRRT_kwDOTzg--86-rnMc: reproduction_project prunes cards outside measured targets
        rel_dir = self.root / "rel3/app-r3/IOS/1.0/del-r3"
        (rel_dir / "recipe/inputs").mkdir(parents=True)
        cap_sha = studio_contract.digest(cap_ios.read_bytes())
        (rel_dir / "recipe/inputs/cap_ios3.png").write_bytes(cap_ios.read_bytes())
        (rel_dir / "manifest.json").write_text(json.dumps({
            "recipe_inputs": [{"path": "recipe/inputs/cap_ios3.png", "sha256": cap_sha}]
        }))
        uni_scoped_cfg = {
            "project": {"id": "app-r3", "name": "R3", "bundleId": "com.example.r3", "defaultLocale": "en-US", "locales": ["en-US", "zh-Hans"]},
            "targets": ["iphone_6_9", "mac_16_10"],
            "publishing": {
                "platforms": {
                    "IOS": {"appId": "111", "version": "1.0", "targets": ["iphone_6_9"]},
                    "MAC_OS": {"appId": "222", "version": "2.0", "targets": ["mac_16_10"]},
                }
            },
            "storage": {"releaseRoot": "rel3", "publicationRoot": "pub3"},
            "archivePolicy": {"schema_version": 1, "mediaMode": "git"},
            "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824},
            "theme": {"background": {"type": "solid", "colors": ["#000000"]}},
            "cards": [
                {"id": "ios_only", "headline": "iOS", "screenshot": "cap_ios3.png", "targets": ["iphone_6_9"]},
                {"id": "shared_both", "headline": "Shared", "screenshot": "cap_ios3.png", "targets": ["iphone_6_9", "mac_16_10"]},
                {"id": "mac_only", "headline": "Mac", "screenshot": "cap_mac3.png", "targets": ["mac_16_10"]},
            ],
        }
        _, repro_cfg_path = ppo_assessment.reproduction_project(
            self.root,
            uni_scoped_cfg,
            {
                "project": {"id": "app-r3", "platform": "IOS", "version": "1.0"},
                "selected_delivery": "del-r3",
                "selected_treatment": "t1",
                "measured_scope": {"targets": ["iphone_6_9"], "locales": ["en-US"]},
            },
            uni_scoped_cfg,
            execute=True,
        )
        repro_cfg = json.loads(repro_cfg_path.read_text(encoding="utf-8"))
        self.assertEqual([c["id"] for c in repro_cfg["cards"]], ["ios_only", "shared_both"])
        self.assertEqual(repro_cfg["cards"][1]["targets"], ["iphone_6_9"])
        studio_contract.check_config(repro_cfg)

        # 2. PRRT_kwDOTzg--86-rnMp: resolve_platform_scope rejects Google Play targets mixed or alone
        gp_mixed = {
            **uni_scoped_cfg,
            "targets": ["iphone_6_9", "mac_16_10", "google_play_phone"],
        }
        with self.assertRaisesRegex(ValueError, "multiple platforms"):
            studio_contract.resolve_platform_scope(gp_mixed, targets=["iphone_6_9", "google_play_phone"])
        with self.assertRaisesRegex(ValueError, "not an Apple publishing platform"):
            studio_contract.resolve_platform_scope(gp_mixed, targets=["google_play_phone"])

        # 3. PRRT_kwDOTzg--86-rnMj: production_lifecycle.latest exposes partial export scope accurately
        cfg_path = self.root / "creative.r3.json"
        cfg_obj_min = {
            **uni_scoped_cfg,
            "cards": [{"id": "ios_only", "headline": "iOS", "screenshot": "cap_ios3.png", "targets": ["iphone_6_9"]},
                      {"id": "mac_only", "headline": "Mac", "screenshot": "cap_mac3.png", "targets": ["mac_16_10"]}],
            "localizations": {"zh-Hans": {"ios_only": {"headline": "中文", "screenshot": "cap_ios3.png"},
                                          "mac_only": {"headline": "中文", "screenshot": "cap_mac3.png"}}},
        }
        cfg_path.write_text(json.dumps(cfg_obj_min), encoding="utf-8")

        def fake_partial_export(repo_root, config_path=None, output_dir=None, targets=None, locales=None, progress=None, expected_revision=None):
            out = Path(output_dir)
            artifacts = []
            for loc in (locales or ["en-US", "zh-Hans"]):
                rel = f"{loc}/iphone_6_9/ios_only.png"
                create_mock_png(out / rel, 1320, 2868)
                artifacts.append({
                    "card_id": "ios_only", "target": "iphone_6_9", "locale": loc,
                    "path": str(out / rel), "name": rel, "browser_identity": {"status": "MOCK"},
                })
            return {"status": "PASS", "errors": [], "total_rendered": len(artifacts), "artifacts": artifacts}

        with mock.patch("export_engine.run_export", side_effect=fake_partial_export):
            partial = production_lifecycle.produce(self.root, cfg_path, platform="IOS", locales=["en-US"])
        self.assertEqual(partial["status"], "PASS", partial.get("validation"))
        latest_partial = production_lifecycle.latest(self.root, cfg_path, platform="IOS")
        self.assertTrue(latest_partial["scoped_export"])
        self.assertEqual(latest_partial["scope"], {"targets": ["iphone_6_9"], "locales": ["en-US"]})

        with mock.patch("export_engine.run_export", side_effect=fake_partial_export):
            full_ios = production_lifecycle.produce(self.root, cfg_path, platform="IOS")
        self.assertEqual(full_ios["status"], "PASS", full_ios.get("validation"))
        latest_full = production_lifecycle.latest(self.root, cfg_path, platform="IOS")
        self.assertFalse(latest_full["scoped_export"])
        self.assertEqual(latest_full["platform"], "IOS")
        self.assertNotIn("locales", latest_full.get("scope", {}))

    def test_pr77_coderabbit_round4_regressions(self):
        # 1. PRRT_kwDOTzg--86-uNMZ: use_v2 uses resolved platform appId when project.appStoreId is absent
        ios_app_cfg = {
            "project": {"id": "p-v2", "name": "P V2", "bundleId": "com.example.pv2", "defaultLocale": "en-US", "locales": ["en-US"]},
            "targets": ["iphone_6_9"],
            "publishing": {"platforms": {"IOS": {"appId": "777888", "version": "1.0", "targets": ["iphone_6_9"]}}},
            "cards": [{"id": "hero", "headline": "Hi"}],
            "experiments": {
                "exp_v2": {
                    "name": "Exp V2",
                    "trafficProportion": 50,
                    "platform": "IOS",
                    "treatments": {"t1": {"name": "T1"}},
                }
            },
        }
        handoff = ppo_experiment.compile_ppo_handoff(self.root, ios_app_cfg, "exp_v2", "base-1", {"t1": "del-1"})
        self.assertEqual(handoff["project"]["app_id"], "777888")
        self.assertTrue(any("--v2 --app 777888 --platform IOS" in cmd for cmd in handoff["asc_execution_plan"]))

        # 2. PRRT_kwDOTzg--86-uNMi: legacy mixed-target baseline without targets filters baseline_targets by platform
        cap_ios = self.root / "cap_rr4.png"
        cap_mac = self.root / "cap_mac_rr4.png"
        create_mock_png(cap_ios, 1320, 2868)
        create_mock_png(cap_mac, 2880, 1800)
        mixed_cfg = {
            "project": {"id": "app-rr4", "name": "RR4", "bundleId": "com.example.rr4", "defaultLocale": "en-US", "locales": ["en-US"]},
            "targets": ["iphone_6_9", "mac_16_10"],
            "cards": [
                {"id": "ios_c", "headline": "iOS", "screenshot": "cap_rr4.png", "targets": ["iphone_6_9"]},
                {"id": "mac_c", "headline": "Mac", "screenshot": "cap_mac_rr4.png", "targets": ["mac_16_10"]},
            ],
        }
        del_dir = self.root / "del_rr4"
        (del_dir / "evidence").mkdir(parents=True)
        (del_dir / "evidence/reviewed-config.json").write_text(json.dumps(mixed_cfg), encoding="utf-8")
        (del_dir / "manifest.json").write_text(json.dumps({
            "recipe_inputs": [
                {"path": "recipe/inputs/cap_rr4.png", "sha256": studio_contract.digest(cap_ios.read_bytes())},
                {"path": "recipe/inputs/cap_mac_rr4.png", "sha256": studio_contract.digest(cap_mac.read_bytes())},
            ]
        }), encoding="utf-8")

        class _FakeCore:
            def __init__(self, project_root, cfg, del_root):
                self.paths = mock.Mock(project=project_root)
                self.config = cfg
                self._del_root = del_root
            def _read(self, kind, ident):
                return {"id": ident, "project_id": "app-rr4", "target": {"platform": "IOS", "version": "1.0"}}
            def delivery_path(self, delivery):
                return self._del_root

        plan = release_review.screenshot_plan(_FakeCore(self.root, mixed_cfg, del_dir), "del-rr4")
        paths = {row["path"] for row in plan["assets"]}
        self.assertEqual(paths, {"en-US/iphone_6_9/ios_c.png"})
        self.assertFalse(any("Removed placement" in row["reasons"] for row in plan["assets"]))


if __name__ == "__main__":
    unittest.main()
