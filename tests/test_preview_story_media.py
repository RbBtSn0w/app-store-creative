"""Encode the delayed result and exercise scoped draft and poster recovery."""
import base64
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_preview_story import example_story
from artifact_lifecycle import Lifecycle
from record_primitives import digest
import preview_review
import preview_review_apply
import preview_take


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg media tools are required")
class PreviewStoryMediaTests(unittest.TestCase):
    def test_reviewed_revision_is_pinned_to_the_draft_and_accept_keeps_the_saved_recipe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "take.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=duration=39:size=320x180:rate=30", "-c:v", "libx264",
                            "-preset", "ultrafast", str(source)], check=True, capture_output=True, timeout=45)
            key = "zh-Hans/mac_16_10"
            story = example_story()
            story["takes"]["original"] = preview_take.describe(root, "take.mp4", "zh-Hans", "mac_16_10", "fixture")["take"]
            binding = story["variants"][key]["shots"][0]
            binding["result"]["region"] = [60, 145, 90, 20]
            binding.update(trim={"startMs": 10800, "endMs": 31800}, resultStillFrames=90)
            other_key = "en-US/mac_16_10"
            other = deepcopy(story["variants"][key])
            other["shots"][0]["reuseReason"] = "Language-neutral fixture"
            other["duration"] = 24
            story["variants"][other_key] = other
            config = {"project": {"id": "pinned-draft", "locales": ["zh-Hans", "en-US"]}, "targets": ["mac_16_10"],
                      "previewVideo": {"enabled": True, "duration": 24, "targets": {"mac_16_10": {}}},
                      "previewStory": story}
            config_path = root / "creative.config.json"
            config_path.write_text(json.dumps(config))
            core = Lifecycle.from_configuration(root)
            original = preview_review.render(core, key, core._configuration_layers.revision)

            binding.pop("resultStillFrames")
            binding["trim"] = {"startMs": 12800, "endMs": 37800}
            config["previewVideo"]["duration"] = 25
            config_path.write_text(json.dumps(config))
            saved = config_path.read_bytes()
            core = Lifecycle.from_configuration(root)
            revision = core._configuration_layers.revision
            proposal = preview_review.propose(core, key, revision, {"kind": "poster", "outputFrame": 690},
                                              "Use the held result I reviewed", draft=original["id"],
                                              recipe_sha256=original["recipeSha256"])
            changed = preview_review.render(core, key, revision, proposal["id"])
            self.assertEqual(changed["plan"]["shots"][0]["sourceEndMs"], 31800)
            self.assertEqual(changed["plan"]["posterFrame"], 690)
            self.assertEqual(changed["previewSha256"], original["previewSha256"])
            note = preview_review.note(core, {"draft": changed["id"], "outputFrame": 690, "text": "Held result"})
            self.assertTrue(note["held"])
            self.assertLess(note["sourceMs"], 31800)

            accepted = preview_review.decide(core, proposal["id"], revision, "accepted", draft=changed["id"])
            self.assertEqual(accepted["draft"], changed["id"])
            self.assertEqual(accepted["revision"], revision)
            self.assertEqual(config_path.read_bytes(), saved)

            plan = preview_review_apply.plan(core, proposal["id"], revision)
            self.assertEqual(plan["scope"], {"platform": "MAC_OS", "locale": "zh-Hans", "target": "mac_16_10"})
            self.assertEqual(plan["afterVariant"]["duration"], 24)
            record = core._record

            def interrupted(category, data, suffix=None, **kwargs):
                if category == preview_review_apply.APPLICATIONS and suffix == "outcome":
                    raise KeyboardInterrupt
                return record(category, data, suffix, **kwargs)

            with patch.object(core, "_record", side_effect=interrupted), self.assertRaises(KeyboardInterrupt):
                preview_review_apply.commit(core, proposal["id"], revision, plan["id"], plan["previewDigest"])
            core = Lifecycle.from_configuration(root)
            result = preview_review_apply.commit(core, proposal["id"], revision, plan["id"], plan["previewDigest"])
            self.assertEqual(result["status"], "applied")
            updated = json.loads(config_path.read_bytes())
            self.assertEqual(updated["previewStory"]["variants"][other_key], other)
            self.assertEqual(updated["previewStory"]["variants"][key]["poster"]["outputFrame"], 690)
            self.assertEqual(updated["previewVideo"]["duration"], 25)

            updated["project"]["name"] = "Independent edit"
            config_path.write_text(json.dumps(updated))
            core = Lifecycle.from_configuration(root)
            restore = preview_review_apply.plan(core, proposal["id"], core._configuration_layers.revision, result["id"])
            restored = preview_review_apply.commit(core, proposal["id"], restore["revision"], restore["id"],
                                                   restore["previewDigest"], result["id"])
            self.assertEqual(restored["status"], "restored")
            current = json.loads(config_path.read_bytes())
            self.assertEqual(current["previewStory"], json.loads(saved)["previewStory"])
            self.assertEqual(current["project"]["name"], "Independent edit")

    def test_extended_result_repeats_verified_pixels_instead_of_later_source_frames(self):
        from preview_story import geometry
        from produce_app_preview import build_command, validate_output

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "take.mp4", root / "preview.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=red:size=320x180:rate=30:duration=2", "-f", "lavfi", "-i",
                            "color=blue:size=320x180:rate=30:duration=2", "-filter_complex",
                            "[0:v][1:v]concat=n=2:v=1:a=0", "-c:v", "libx264", str(source)],
                           check=True, capture_output=True, timeout=30)
            contract = {"width": 320, "height": 180, "fps": 30, "duration": 3, "story": True,
                        "segments": [{"path": str(source), "geometry": geometry(320, 180, 320, 180, "pad"),
                                      "source_size": [320, 180], "start": 0.25, "duration": 3, "speed": 1,
                                      "has_audio": False, "result_still_frames": 45}]}
            subprocess.run(build_command(contract, output), check=True, capture_output=True, timeout=30)
            validate_output(output, contract)
            final = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", "2.8", "-i", str(output),
                                             "-frames:v", "1", "-vf", "scale=1:1",
                                             "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], timeout=15)
            self.assertGreater(final[0], 200)
            self.assertLess(final[2], 35)

    def test_frame_confirmed_capture_requires_a_continuous_final_result(self):
        from preview_capture_edit import verify_final_hold

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            task = {"holdMs": 500, "steps": [{"id": "copy", "frameCues": [{
                "region": [16, 16, 32, 32],
                "before": base64.b64encode(bytes(512)).decode(),
                "after": base64.b64encode(bytes([255]) * 512).decode(),
            }]}]}
            evidence = {"nativeStartedUptimeMs": 1000, "frameChecks": [{"displayUptimeMs": 1400}]}
            for end in (0.6, 1.2):
                output = root / f"take-{end}.mp4"
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                "color=black:size=64x64:rate=30:duration=2", "-vf",
                                f"drawbox=16:16:32:32:white:fill:enable='gte(t,0.4)*lt(t,{end})'",
                                "-c:v", "libx264", str(output)], check=True, capture_output=True, timeout=30)
                stream = {"nb_frames": "60"}
                with self.subTest(end=end):
                    if end == 0.6:
                        with self.assertRaisesRegex(ValueError, "did not remain visible"):
                            verify_final_hold(output, task, stream, evidence, 30)
                    else:
                        verify_final_hold(output, task, stream, evidence, 30)

    def test_static_story_masks_decoded_frames_before_frame_rate_conversion(self):
        from preview_story import compile_variant
        from preview_story_media import render
        from test_preview_story import ENTRY

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "take.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=white:size=320x180:rate=24:duration=16", "-vf",
                            "drawbox=x=16:y=16:w=32:h=32:color=magenta:t=fill:enable='gte(t,0.04)'",
                            "-c:v", "libx264", str(source)], check=True, capture_output=True, timeout=30)
            entry = {**ENTRY, "width": 320, "height": 180, "logical_path": "app_preview.mp4",
                     "config": {"duration": 15, "fps": 30}}
            story = example_story()
            story["takes"]["original"] = preview_take.describe(root, source.name, entry["locale"],
                                                               entry["target"], "fixture")["take"]
            sensitive = {"startMs": 40, "endMs": 16000, "region": [16, 16, 32, 32]}
            story["takes"]["original"]["sensitive"] = [sensitive]
            binding = story["variants"][entry["key"]]["shots"][0]
            binding.update(actionMs=1500, result={"startMs": 3000, "endMs": 5500,
                                                 "region": [200, 120, 50, 30], "method": "frame-review"},
                           trim={"startMs": 0, "endMs": 15000}, redactions=[sensitive])
            story["variants"][entry["key"]]["poster"]["sourceMs"] = 3200
            output = root / "preview.mp4"
            render(root, entry, compile_variant(story, entry), output)
            pixels = subprocess.check_output(
                ["ffmpeg", "-v", "error", "-i", str(output), "-vf", "crop=2:2:30:30",
                 "-frames:v", "3", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], timeout=15)
            self.assertGreater(min(pixels[:12]), 230)
            self.assertLess(max(pixels[12:36]), 25)

    def test_camera_tracks_real_pixels_and_applies_masks_before_zoom(self):
        from preview_camera import Camera
        from preview_story import geometry
        from produce_app_preview import build_command

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, output = root / "take.mp4", root / "preview.mp4"
            result, sensitive = [211, 107, 32, 25], [180, 71, 24, 20]
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=0xdddddd:duration=3:size=320x180:rate=30", "-vf",
                            "drawbox=211:107:32:25:red:fill,drawbox=180:71:24:20:magenta:fill",
                            "-c:v", "libx264", str(source)], check=True, timeout=30)
            mapping = geometry(320, 180, 320, 180, "pad")
            poses = [{"atMs": 0, "center": [160, 90], "zoom": 1},
                     {"atMs": 1200, "center": [211, 99], "zoom": 2}]
            layers = [{"type": "mask", "start": 0.5, "end": 2.5, "region": sensitive}]
            contract = {"width": 320, "height": 180, "fps": 30, "duration": 2, "story": True,
                        "segments": [{"path": str(source), "geometry": mapping, "source_size": [320, 180],
                                      "start": 0.5, "duration": 2, "speed": 1, "has_audio": False,
                                      "camera": poses, "source_layers": layers}]}
            subprocess.run(build_command(contract, output), check=True, capture_output=True, timeout=30)
            camera = Camera(poses, (320, 180), (320, 180), mapping, 2000)
            joined = root / "joined.mp4"
            template = contract["segments"][0]
            segments = [{**template, "start": 0.5 + second, "duration": 1,
                         "camera_timeline": {"startMs": second * 1000, "durationMs": 2000}}
                        for second in (0, 1)]
            subprocess.run(build_command({**contract, "segments": segments}, joined), check=True,
                           capture_output=True, timeout=30)
            for movie in (output, joined):
                for at in (0, 600, 1000, 1033, 1200, 1700):
                    window = camera.view(at)
                    decoded = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(at / 1000),
                                                       "-i", str(movie), "-frames:v", "1",
                                                       "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], timeout=15)

                    def pixel(bounds):
                        x, y, w, h = camera.project(bounds, window)
                        offset = ((y + h // 2) * 320 + x + w // 2) * 3
                        return decoded[offset:offset + 3]

                    red, green, blue = pixel(result)
                    self.assertGreater(red, 200)
                    self.assertLess(max(green, blue), 35)
                    self.assertLess(max(pixel(sensitive)), 25)

    def test_managed_candidate_archives_and_replays_story_recipe(self):
        from delivery_lifecycle import verify_archive
        from preview_story_media import replay
        import production_lifecycle
        from test_v2_workflow import create_mock_png

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            project = root / "project"
            project.mkdir()
            take = project / ".creative/inputs/video/take.mp4"
            take.parent.mkdir(parents=True)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=duration=18:size=320x180:rate=30", "-an",
                            "-c:v", "libx264", "-preset", "ultrafast", str(take)], timeout=60, check=True)
            still = project / "still.png"
            create_mock_png(still, 2880, 1800)
            story = example_story()
            story["takes"]["original"] = preview_take.describe(project, take.relative_to(project).as_posix(), "zh-Hans", "mac_16_10",
                                                                "fixture")["take"]
            variant = story["variants"]["zh-Hans/mac_16_10"]
            variant["shots"][0].update(actionMs=2600, result={"startMs": 4000, "endMs": 8000,
                                                            "region": [170, 110, 80, 30], "method": "frame-review"})
            variant["shots"][0]["camera"] = [{"atMs": 0, "center": [160, 90], "zoom": 1},
                                              {"atMs": 800, "center": [201, 112], "zoom": 1.6}]
            if sys.platform == "darwin" and shutil.which("swiftc"):
                variant["shots"][0]["captions"] = [{"id": "copy", "text": "操作完成。",
                                                   "startMs": 3000, "endMs": 5500, "position": "top",
                                                   "style": "compact", "align": "left"}]
            variant["poster"]["sourceMs"] = 5400
            variant.update(duration=16, fps=24)
            cfg = {"project": {"id": "story-archive-fixture", "defaultLocale": "zh-Hans", "locales": ["zh-Hans"]},
                   "targets": ["mac_16_10"], "theme": {}, "cards": [{"id": "hero", "screenshot": "still.png"}],
                   "artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 67108864},
                   "archivePolicy": {"schema_version": 1, "mediaMode": "local"},
                   "previewVideo": {"enabled": True, "duration": 15, "fps": 30, "allowSilentAudio": True,
                                    "targets": {"mac_16_10": {}}}, "previewStory": story}
            (project / "creative.config.json").write_text(json.dumps(cfg))

            def screenshot(snapshot, config_path, output_dir, **kwargs):
                name = "zh-Hans/mac_16_10/hero.png"
                destination = output_dir / name
                destination.parent.mkdir(parents=True)
                shutil.copyfile(snapshot / "still.png", destination)
                return {"status": "PASS", "artifacts": [{"path": str(destination), "name": name}]}

            with patch("export_engine.run_export", side_effect=screenshot):
                candidate = production_lifecycle.produce(project, with_video=True)
            self.assertEqual(candidate["status"], "PASS", candidate["validation"]["errors"])
            core = Lifecycle.from_configuration(project)
            approval = core.approve_design(candidate["candidate_id"], candidate["validation"]["id"],
                                           "fixture-reviewer", "fixture:synthetic-only")
            delivery = core.seal(candidate["candidate_id"], candidate["validation"]["id"], approval["id"])
            restored = root / "archive"
            shutil.copytree(delivery["local_path"], restored)
            shutil.rmtree(project)
            self.assertTrue(verify_archive(restored, delivery["manifest_sha256"])["recipe_verified"])
            result = replay(restored, "zh-Hans/mac_16_10", root / "replayed.mp4")
            self.assertTrue(result["matchesArchivedVideo"])
            self.assertTrue(result["matchesArchivedPoster"])

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "CoreText is required")
    def test_rasterizes_chinese_punctuation_and_rejects_overflow(self):
        from preview_story_media import caption_images
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            caption = {"text": "已复制，完成。", "fontSize": 32, "region": [0, 0, 360, 120]}
            images, identity = caption_images([caption], root / "caption", None)
            self.assertEqual(images[0].read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            self.assertRegex(identity["fontSha256"], "^[0-9a-f]{64}$")
            with self.assertRaisesRegex(ValueError, "overflow"):
                caption_images([{**caption, "text": "覆盖整段屏幕的字幕文字" * 8}], root / "long", None)

    def test_delayed_result_crop_and_incremental_recovery(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            source = root / "source.mp4"
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=0x203040:size=2560x1600:rate=24:duration=39.21",
                            "-vf", "drawbox=x=400:y=1531:w=500:h=17:color=white:t=fill:enable='between(t,28.96,31.96)',"
                            "drawbox=x=2000:y=900:w=80:h=80:color=magenta:t=fill",
                            "-an", "-c:v", "libx264", "-preset", "ultrafast", str(source)], check=True, timeout=90)
            story = example_story()
            take = preview_take.describe(root, "source.mp4", "zh-Hans", "mac_16_10", "fixture")["take"]
            region = [2000, 900, 80, 80]
            sensitive = {"startMs": 0, "endMs": take["durationMs"], "region": region}
            story["takes"]["original"] = {**take, "sensitive": [sensitive]}
            zh = story["variants"]["zh-Hans/mac_16_10"]
            zh["shots"][0]["redactions"] = [sensitive]
            en = deepcopy(zh)
            en["shots"][0]["reuseReason"] = "Language-neutral test fixture"
            story["variants"]["en-US/mac_16_10"] = en
            config = {"project": {"id": "preview-contract", "locales": ["en-US", "zh-Hans"]},
                      "targets": ["mac_16_10"], "cards": [],
                      "previewVideo": {"enabled": True, "duration": 24, "fps": 30, "targets": {"mac_16_10": {}}},
                      "previewStory": story}
            config_path = root / "creative.config.json"
            config_path.write_text(json.dumps(config))
            core = Lifecycle.from_configuration(root)
            rev = core._configuration_layers.revision
            first = preview_review.render(core, "zh-Hans/mac_16_10", rev)
            stable = preview_review.render(core, "en-US/mac_16_10", rev)
            movie = preview_review.media(core, first["id"], "video")
            poster = preview_review.media(core, first["id"], "poster")
            self.assertEqual(first["previewSha256"], digest(movie))
            self.assertEqual(first["posterSha256"], digest(poster))

            def sample(path, x, y, timestamp=None):
                seek = [] if timestamp is None else ["-ss", str(timestamp)]
                return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", *seek,
                                       "-i", str(path), "-vf", f"crop=4:4:{x}:{y}:exact=1,format=gray",
                                       "-frames:v", "1", "-f", "rawvideo", "-"],
                                      check=True, capture_output=True, timeout=15).stdout
            result = first["plan"]["shots"][0]
            x, y, _, _ = result["resultRegion"]
            self.assertLess(max(sample(movie, x + 6, y + 2, 4)), 100)
            self.assertGreater(min(sample(movie, x + 6, y + 2, result["resultOutputMs"] / 1000 + 0.3)), 200)
            self.assertGreater(min(sample(poster, x + 6, y + 2)), 200)
            mask = next(item for item in result["overlays"] if item["kind"] == "mask")
            self.assertLess(max(sample(movie, mask["region"][0] + 8, mask["region"][1] + 8, 4)), 10)

            new_variant = deepcopy(zh)
            new_variant["shots"][0]["highlights"] = [
                {"startMs": 29000, "endMs": 31500, "region": [380, 1520, 540, 40]}
            ]
            proposal = preview_review.propose(core, first["key"], rev, {"kind": "variant", "value": new_variant},
                                              "Highlight the real result briefly")
            with patch("preview_story_media.render", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                preview_review.render(core, first["key"], rev, proposal["id"])
            changed = preview_review.render(core, first["key"], rev, proposal["id"])
            self.assertNotEqual(first["previewSha256"], changed["previewSha256"])
            resumed = preview_review.render(core, changed["key"], rev, proposal["id"])
            self.assertEqual(resumed["cache"], {"video": True, "poster": True})
            for path in (core.paths.cache / "preview/poster").glob("*/poster.png"):
                path.write_bytes(b"damaged test cache")
            repaired = preview_review.render(core, changed["key"], rev, proposal["id"])
            self.assertEqual(repaired["cache"], {"video": True, "poster": False})
            self.assertEqual(changed["posterSha256"], repaired["posterSha256"])
            unchanged = preview_review.render(core, stable["key"], rev)
            self.assertTrue(unchanged["cache"]["video"])
            self.assertEqual(stable["previewSha256"], unchanged["previewSha256"])
            self.assertEqual(digest(source), take["sha256"])

            receipt = preview_review.note(core, {"draft": changed["id"], "outputMs": 17500, "text": "Check the result"})
            self.assertEqual(receipt["shot"], "prepare")
            decision = preview_review.decide(core, proposal["id"], rev, "accepted")
            core = Lifecycle.from_configuration(root)
            preview_review.decide(core, proposal["id"], decision["revision"], "restored")
            self.assertEqual(json.loads(config_path.read_text())["previewStory"], story)
            with source.open("ab") as stream:
                stream.write(b"substituted take bytes")
            with self.assertRaisesRegex(ValueError, "changed; inspect and rebind"):
                preview_take.source_hashes(root, first["plan"])
