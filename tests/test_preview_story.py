"""Contract checks for result-led App Preview planning."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

SCRIPTS = (Path(__file__).resolve().parents[1] /
           "plugins/app-store-creative/skills/app-store-creative/runtime/scripts")
sys.path.insert(0, str(SCRIPTS))

import preview_story
from preview_take import event_mapping, capture_decisions


def example_story():
    return {
        "schemaVersion": 1, "id": "copy-question", "benefit": "Copy the prepared question",
        "shots": [{"id": "prepare", "scene": "question", "purpose": "Show the full task",
                   "startState": "Saved selection", "action": "Select a range and copy",
                   "result": "The confirmation appears", "holdMs": 2000}],
        "takes": {"original": {"source": "recordings/question.webm", "sha256": "1" * 64,
                               "width": 2560, "height": 1600, "durationMs": 39210,
                               "timeBase": "1/1000", "locale": "zh-Hans", "target": "mac_16_10",
                               "provenance": "import", "revision": None}},
        "variants": {"zh-Hans/mac_16_10": {
            "shots": [{"id": "prepare", "take": "original", "actionMs": 13750,
                       "result": {"startMs": 28960, "endMs": 31960,
                                  "region": [400, 1531, 500, 17], "method": "frame-review"}}],
            "poster": {"shot": "prepare", "sourceMs": 30000},
        }},
    }


ENTRY = {"key": "zh-Hans/mac_16_10", "width": 1920, "height": 1080, "locale": "zh-Hans",
         "target": "mac_16_10", "config": {"duration": 24, "fps": 30}}


class PreviewStoryTests(unittest.TestCase):
    def test_result_still_keeps_the_last_verified_source_frame_and_overlay(self):
        story = example_story()
        shot = story["variants"][ENTRY["key"]]["shots"][0]
        shot.update(trim={"startMs": 10800, "endMs": 31800}, resultStillFrames=90)
        shot["highlights"] = [{"startMs": 28960, "endMs": 31960, "region": [400, 1531, 500, 17]}]
        compiled = preview_story.compile_variant(story, ENTRY)["shots"][0]
        self.assertEqual(compiled["sourceEndMs"], 31800)
        self.assertEqual(compiled["outputEndMs"], 24000)
        self.assertEqual(compiled["overlays"][0]["endMs"], 24000)
        shot.update(trim={"startMs": 10800, "endMs": 32100}, resultStillFrames=81)
        with self.assertRaisesRegex(ValueError, "inside the verified result"):
            preview_story.compile_variant(story, ENTRY)

    def test_review_picks_the_exact_composed_frame_during_a_hold(self):
        from preview_review import _apply_edit

        story = example_story()
        variant = story["variants"][ENTRY["key"]]
        variant["shots"][0].update(trim={"startMs": 10800, "endMs": 31800}, resultStillFrames=90)
        plan = preview_story.compile_variant(story, ENTRY)

        _apply_edit(variant, plan, {"kind": "poster", "outputMs": 23000})
        self.assertEqual(variant["poster"], {"shot": "prepare", "outputFrame": 690})
        revised = preview_story.compile_variant(story, ENTRY)
        self.assertEqual(revised["posterFrame"], 690)
        self.assertEqual(revised["posterSeconds"], 23)
        anchor = preview_story.frame_anchor(revised, 690)
        self.assertEqual(anchor["sourceMs"], preview_story.frame_anchor(revised, 629)["sourceMs"])
        self.assertLess(anchor["sourceMs"], 31800)
        self.assertTrue(anchor["held"])

        _apply_edit(variant, plan, {"kind": "poster", "outputFrame": 719})
        self.assertEqual(preview_story.compile_variant(story, ENTRY)["posterFrame"], 719)
        with self.assertRaisesRegex(ValueError, "output frame"):
            _apply_edit(variant, plan, {"kind": "poster", "outputFrame": 720})

    def test_poster_source_mark_does_not_round_into_the_next_shot(self):
        story = example_story()
        original = story["shots"][0]
        story["shots"] = [{**original, "id": identity} for identity in ("first", "second")]
        variant = story["variants"][ENTRY["key"]]
        binding = variant["shots"][0]
        variant["shots"] = [
            {**binding, "id": identity, "actionMs": start + 500,
             "trim": {"startMs": start, "endMs": end},
             "result": {**binding["result"], "startMs": start + 2000, "endMs": end}}
            for identity, start, end in [("first", 0, 7000), ("second", 7000, 15000)]
        ]
        variant["poster"] = {"shot": "first", "sourceMs": 6999}
        plan = preview_story.compile_variant(story, {**ENTRY, "config": {"duration": 15, "fps": 30}})
        self.assertEqual(plan["posterFrame"], 209)
        self.assertEqual(preview_story.frame_anchor(plan, plan["posterFrame"])["shot"], "first")

    def test_pre_action_result_cannot_satisfy_a_reviewed_action(self):
        from preview_capture_edit import _visible_intervals

        before, after = (True, False), (False, True)
        states = [before, *([after] * 6), before, before, *([after] * 7)]
        self.assertEqual(_visible_intervals([states], [500], 10, after_ms=[800]), [(9, 16)])

    def test_unbound_visual_change_is_not_verified_action_evidence(self):
        from preview_director import action_windows

        step = {"id": "copy", "frameCues": [{"region": [50, 50, 20, 10]}]}
        change = {"fromSourceMs": 1000, "throughSourceMs": 1300, "region": [40, 45, 20, 10]}
        with self.assertRaisesRegex(ValueError, "Mark the action|mark the action"):
            action_windows([step], [(2000, 3000)], [500], [change], {"width": 320, "height": 180})

    def test_held_source_pts_uses_the_last_decoded_moving_frame_at_variable_rate(self):
        from preview_take import source_frame_position

        # Output frame 1 uses the later input when two samples round to it.
        timestamps = [0, 125, 200, 260, 490, 530, 660]
        shot = {"sourceStartMs": 103, "sourceEndMs": 553, "speed": 1.5,
                "outputStartMs": 0, "outputEndMs": 500, "resultStillFrames": 2}
        self.assertEqual(source_frame_position(timestamps, "1/1000", shot, 10, 1)["sourcePts"], 260)
        held = source_frame_position(timestamps, "1/1000", shot, 10, 4)
        self.assertEqual(held, {"sourceMs": 490, "sourcePts": 490, "sourceFrame": 4,
                                "sourceTimeBase": "1/1000", "sourceTiming": "decoded"})

    def test_directed_cut_cannot_remove_aligned_action_when_result_is_late(self):
        from preview_director import direct

        entry = {**ENTRY, "config": {"duration": 15, "fps": 30}}
        original = {**example_story()["takes"]["original"], "durationMs": 19000}
        steps = [{"id": "copy", "action": "Copy the prepared question", "visibleResult": "Confirmation",
                  "frameCues": [{"region": [400, 1531, 500, 17]}],
                  "actionEvidence": {"method": "aligned-input", "sourceStartMs": 985, "sourceEndMs": 1015}}]
        with self.assertRaisesRegex(ValueError, "copy:.*remove.*action"):
            direct({"brief": "Show how to copy the question", "durationMs": 15000}, steps,
                   [(17000, 19000)], [1500], [], original, entry)

    def test_action_clock_requires_two_consistent_visible_anchors_or_reviewed_marks(self):
        from preview_capture_edit import _action_steps

        take = example_story()["takes"]["original"]
        steps = [{"id": "scope"}, {"id": "copy"}]
        results = [(2000, 2800), (6100, 7900)]
        session = {"stepActions": [{"step": "scope", "dispatchedUptimeMs": 100900},
                                   {"step": "copy", "dispatchedUptimeMs": 105500}],
                   "frameChecks": [{"step": "scope", "displayUptimeMs": 102000},
                                   {"step": "copy", "displayUptimeMs": 106100}]}
        aligned, clock = _action_steps(steps, results, take, session, 30, None)
        self.assertEqual(clock["status"], "aligned")
        self.assertEqual(aligned[1]["actionEvidence"]["method"], "aligned-input")
        self.assertLess(aligned[1]["actionEvidence"]["sourceStartMs"], 5500)
        self.assertGreater(aligned[1]["actionEvidence"]["sourceEndMs"], 5500)
        session["frameChecks"][1]["displayUptimeMs"] += 240
        unaligned, clock = _action_steps(steps, results, take, session, 30, None)
        self.assertEqual(unaligned, steps)
        self.assertEqual(clock["status"], "unverified")

        marks = {"schemaVersion": 1, "sourceSha256": take["sha256"], "steps": {
            "copy": {"sourceStartMs": 5470, "sourceEndMs": 5530}}}
        reviewed, _ = _action_steps(steps, results, take, session, 30, marks)
        self.assertEqual(reviewed[1]["actionEvidence"]["method"], "frame-review")
        with self.assertRaisesRegex(ValueError, "recording hash"):
            _action_steps(steps, results, take, session, 30, {**marks, "sourceSha256": "2" * 64})

    def test_capture_edit_requires_a_continuously_visible_result_after_a_before_state(self):
        from preview_capture_edit import _visible_intervals
        before, during, after = (True, False), (False, False), (False, True)
        states = [before, after, during, *([after] * 5), during]
        self.assertEqual(_visible_intervals([states], [500], 10), [(3, 8)])
        with self.assertRaisesRegex(ValueError, "complete readable hold"):
            _visible_intervals([states], [600], 10)
        with self.assertRaisesRegex(ValueError, "complete readable hold"):
            _visible_intervals([states[1:]], [500], 10)

    def test_planned_capture_cuts_keep_recorded_coverage_and_cap_the_ending(self):
        from preview_capture_edit import _assemble, _planned_trims

        entry = {**ENTRY, "config": {**ENTRY["config"], "duration": 15}}
        base = example_story()
        take = {**base["takes"]["original"], "durationMs": 18000}
        cue = {"region": [1700, 840, 410, 40]}
        steps = [
            {"id": step, "action": "Review the controls", "visibleResult": "The result appears",
             "holdMs": hold, "frameCues": [cue], "actionEvidence": {
                 "method": "frame-review", "sourceStartMs": action, "sourceEndMs": action + 30}}
            for step, hold, action in (("scope", 650, 2400), ("preview", 1500, 8250), ("copy", 0, 14900))
        ]
        cuts = [
            {"step": step, "durationMs": duration, "leadMs": lead, "coverage": f"Record {step} with context."}
            for step, duration, lead in (("scope", 6200, 4200), ("preview", 6600, 3500), ("copy", 2200, 650))
        ]
        cuts[0]["contextRegions"] = [[725, 770, 360, 168]]
        cuts[1]["contextRegions"] = [[1000, 760, 1550, 750]]
        edit_plan = {"durationMs": 15000, "shots": cuts}
        task = {"intent": base["shots"][0], "holdMs": 1500, "steps": steps, "editPlan": edit_plan}
        intervals = [(129, 156), (300, 360), (465, 535)]
        matches = [[[(False, False)] * 540] for _ in steps]
        story = _assemble({"story": base["id"], "variant": entry["key"]}, task, take, "recorded", steps, matches,
                          intervals, 30, entry, {"preview": "Review dates"})
        compiled = preview_story.compile_variant(story, entry)
        shots = compiled["shots"]
        self.assertEqual([(s["sourceStartMs"], s["sourceEndMs"]) for s in shots],
                         [(0, 6200), (6200, 12800), (14800, 17000)])
        self.assertEqual([s["holdMs"] for s in shots], [650, 1500, 1500])
        self.assertTrue(all(s["speed"] == 1 and "resultStillFrames" not in s for s in shots))
        self.assertEqual(shots[-1]["outputEndMs"], 15000)
        self.assertEqual(shots[-1]["resultOutputMs"], 13500)
        self.assertEqual(shots[-1]["actionEvidence"]["sourceStartMs"], 14900)
        self.assertGreater(shots[1]["camera"][-1]["zoom"], shots[1]["camera"][1]["zoom"])
        self.assertEqual(shots[1]["camera"][-1]["atMs"], 4200)
        self.assertEqual(shots[1]["overlays"][0]["endMs"], 11500)

        results = [(4300, 5200), (10000, 12000), (13200, 16000)]
        holds = [650, 1500, 1500]
        with self.assertRaisesRegex(ValueError, "5467 ms of the 15000 ms planned"):
            _planned_trims(edit_plan, results, holds, 5467)
        with self.assertRaisesRegex(ValueError, "copy.+650 ms.+1500 ms.+Record copy"):
            _planned_trims(edit_plan, results, holds, 18000)

        edit_plan["continuous"] = True
        with self.assertRaisesRegex(ValueError, "copy: continuous footage"):
            _planned_trims(edit_plan, [(4300, 5200), (10000, 12000), (15500, 17500)], holds, 18000)
        self.assertEqual(_planned_trims(edit_plan, [(5000, 5800), (11000, 12500), (14100, 15800)], holds, 15900),
                         [(600, 6800), (6800, 13400), (13400, 15600)])

        edit_plan["camera"] = [{"atMs": 0, "center": [1280, 800], "zoom": 1},
                               {"atMs": 7000, "center": [1400, 820], "zoom": 1.08}]
        cuts[1]["captionWindow"] = {"startMs": 2400, "endMs": 5800}
        shared_intervals = [(150, 174), (330, 375), (423, 474)]
        steps[2]["actionEvidence"].update(sourceStartMs=13600, sourceEndMs=13630)
        shared = _assemble({"story": base["id"], "variant": entry["key"]}, task, take, "recorded", steps, matches,
                           shared_intervals, 30, entry, {"preview": "Review dates"})
        by_shot = preview_story.compile_variant(shared, entry)["shots"]
        self.assertTrue(all(s["camera"] == edit_plan["camera"] for s in by_shot))
        self.assertEqual([s["cameraTimeline"]["startMs"] for s in by_shot], [0, 6200, 12800])
        self.assertEqual(by_shot[1]["overlays"][0]["startMs"], 8600)
        shared["variants"][entry["key"]]["shots"][1]["cameraTimeline"]["startMs"] += 1
        with self.assertRaisesRegex(ValueError, "retime its shared camera"):
            preview_story.compile_variant(shared, entry)

    def test_director_uses_local_persistent_activity_and_actual_result_regions(self):
        from preview_capture_edit import _assemble
        from preview_director import GRID_HEIGHT, GRID_WIDTH, _activity, direct

        size = (2560, 1600)
        unchanged = bytes([60]) * (GRID_WIDTH * GRID_HEIGHT)
        dimmed = bytes([28]) * len(unchanged)
        self.assertIsNone(_activity(unchanged, dimmed, dimmed, size))
        self.assertEqual(_activity(unchanged, dimmed, dimmed, size, include_wide=True), [0, 0, *size])
        popup = bytearray(dimmed)
        for y in range(64, 72):
            first = y * GRID_WIDTH + 60
            popup[first:first + 16] = bytes([158]) * 16
        self.assertIsNone(_activity(unchanged, popup, dimmed, size))
        region = _activity(unchanged, popup, popup, size)
        self.assertEqual(region, [1200, 1280, 320, 160])

        entry = {**ENTRY, "config": {**ENTRY["config"], "duration": 15}}
        story = example_story()
        take = {**story["takes"]["original"], "durationMs": 16200}
        steps = [
            {"id": key, "action": "Show the recorded change", "visibleResult": "The app shows the result",
             "holdMs": hold, "frameCues": [{"region": rect}]}
            for key, hold, rect in (("range", 650, [850, 1375, 180, 32]),
                                    ("preview", 1500, [1730, 965, 700, 175]),
                                    ("copied", 0, [2310, 675, 150, 40]))
        ]
        intervals = [(156, 180), (348, 395), (423, 474)]
        results = [(5200, 6000), (11600, 13166), (14100, 15800)]
        holds = [650, 1500, 1500]
        activity = [{"fromSourceMs": 1300, "throughSourceMs": 1500, "region": [740, 1270, 720, 195]},
                    {"fromSourceMs": 6500, "throughSourceMs": 6700, "region": region},
                    {"fromSourceMs": 11100, "throughSourceMs": 11300, "region": [1680, 670, 800, 590]}]
        for step, change in zip(steps[:2], activity):
            step["actionEvidence"] = {"method": "frame-review", "sourceStartMs": change["fromSourceMs"],
                                      "sourceEndMs": change["throughSourceMs"], "region": change["region"]}
        steps[-1]["actionEvidence"] = {"method": "aligned-input", "sourceStartMs": 13320, "sourceEndMs": 13350}
        spec = {"brief": "Preserve the range, preview and copy result.", "durationMs": 15000}
        edit, direction = direct(spec, steps, results, holds, activity, take, entry)
        self.assertEqual(direction["sourceWindowMs"], [600, 15600])
        self.assertEqual(direction["beats"][1]["observedChange"], activity[1])
        self.assertEqual(direction["beats"][2]["group"], "preview")
        self.assertNotIn("moves", direction["beats"][2])
        self.assertGreater(direction["beats"][1]["moves"][0]["startMs"], 5200 + 650 - 600)
        self.assertLess(direction["beats"][1]["moves"][0]["endMs"], 11600 - 600)
        repeated, shifted = direct(spec, steps, results, holds, [activity[0], {**activity[1],
                                   "fromSourceMs": 8100, "throughSourceMs": 8300}, activity[2]], take, entry)
        self.assertEqual(edit["camera"], repeated["camera"])
        self.assertEqual(shifted["beats"][1]["observedChange"]["fromSourceMs"], 8100)
        self.assertEqual(shifted["beats"][1]["actionEvidence"], steps[1]["actionEvidence"])
        wide = {"fromSourceMs": 6000, "throughSourceMs": 6200, "region": [0, 0, *size]}
        _, paced = direct(spec, steps, results, holds, [activity[0], wide, *activity[1:]], take, entry)
        self.assertEqual(paced["beats"][1]["sceneChange"], wide)
        self.assertEqual(paced["beats"][1]["observedChange"], activity[1])
        self.assertEqual(paced["beats"][1]["actionEvidence"], steps[1]["actionEvidence"])
        task = {"intent": story["shots"][0], "holdMs": 1500, "steps": steps, "editPlan": edit}
        matches = [[[(False, False)] * 486] for _ in steps]
        recipe = _assemble({"story": story["id"], "variant": entry["key"]}, task, take, "verified",
                           steps, matches, intervals, 30, entry, {}, direction=direction)
        compiled = preview_story.compile_variant(recipe, entry)
        self.assertEqual(compiled["shots"][-1]["actionEvidence"], steps[-1]["actionEvidence"])
        self.assertTrue(all("resultStillFrames" not in s for s in compiled["shots"]))
        self.assertEqual([s["holdMs"] for s in compiled["shots"]], holds)
        self.assertEqual(direction["beats"][2]["highlights"][0]["startMs"], 14100)
        early = {**steps[0], "actionEvidence": {**steps[0]["actionEvidence"],
                                                  "sourceStartMs": 100, "sourceEndMs": 300}}
        with self.assertRaisesRegex(ValueError, "remove an observed opening action"):
            direct(spec, [early, *steps[1:]], results, holds, activity, take, entry)
        with self.assertRaisesRegex(ValueError, "copied: no verified action"):
            direct(spec, [*steps[:-1], {key: value for key, value in steps[-1].items() if key != "actionEvidence"}],
                   results, holds, activity, take, entry)

    def test_delayed_confirmation_is_preserved_and_poster_maps_to_output(self):
        plan = preview_story.compile_variant(example_story(), ENTRY)
        shot = plan["shots"][0]
        self.assertLess(shot["sourceStartMs"], 13750)
        self.assertGreaterEqual(shot["sourceEndMs"], 30960)
        self.assertEqual(shot["outputEndMs"], 24000)
        self.assertAlmostEqual(plan["posterSeconds"], (30000 - shot["sourceStartMs"]) / 1000, delta=1/30)
        self.assertEqual(shot["geometry"]["offsetX"], 96)

    def test_same_device_cross_orientation_requires_deliberate_reuse(self):
        story = example_story()
        key = "zh-Hans/iphone_6_9"
        variant = story["variants"].pop(ENTRY["key"])
        story["variants"][key] = variant
        story["takes"]["original"].update(width=1920, height=886, target="iphone_6_9")
        variant["shots"][0]["result"]["region"] = [400, 450, 300, 50]
        entry = {**ENTRY, "key": key, "target": "iphone_6_9", "width": 886, "height": 1920}
        with self.assertRaisesRegex(ValueError, "orientation differs"):
            preview_story.compile_variant(story, entry)
        variant["shots"][0]["reuseReason"] = "Reviewed the landscape result in portrait at small player size"
        shot = preview_story.compile_variant(story, entry)["shots"][0]
        self.assertEqual(shot["orientationReview"], {"source": "landscape", "target": "portrait"})
        self.assertEqual(shot["geometry"]["height"], 408)

    def test_crop_reports_confirmation_loss_before_rendering(self):
        story = example_story()
        story["variants"][ENTRY["key"]]["shots"][0]["fit"] = "cover"
        with self.assertRaisesRegex(ValueError, "prepare.*Crop.*pad"):
            preview_story.compile_variant(story, ENTRY)
        story["variants"][ENTRY["key"]]["shots"][0]["focus"] = [720, 1500]
        shot = preview_story.compile_variant(story, ENTRY)["shots"][0]
        self.assertGreaterEqual(shot["resultRegion"][1], 0)
        self.assertLessEqual(shot["resultRegion"][1] + shot["resultRegion"][3], 1080)

    def test_camera_protects_the_result_through_each_pose(self):
        story = example_story()
        shot = story["variants"][ENTRY["key"]]["shots"][0]
        shot["camera"] = [{"atMs": 0, "center": [1280, 800], "zoom": 1},
                          {"atMs": 500, "center": [760, 1450], "zoom": 1.8}]
        compiled = preview_story.compile_variant(story, ENTRY)["shots"][0]
        self.assertEqual(compiled["camera"], shot["camera"])
        self.assertGreater(compiled["resultRegion"][2], 500)
        shot["camera"].extend([{"atMs": 17400, "center": [760, 1450], "zoom": 1.8},
                               {"atMs": 18100, "center": [760, 800], "zoom": 1.8},
                               {"atMs": 18800, "center": [760, 1450], "zoom": 1.8}])
        with self.assertRaisesRegex(ValueError, "prepare.*Camera.*result"):
            preview_story.compile_variant(story, ENTRY)

    def test_compact_caption_leaves_space_alongside_protected_ui(self):
        story = example_story()
        shot = story["variants"][ENTRY["key"]]["shots"][0]
        shot["protect"] = [{"startMs": 12500, "endMs": 15500, "region": [1550, 50, 250, 200]}]
        caption = {"id": "scope", "text": "选择分析范围", "startMs": 0, "endMs": 2600, "position": "top"}
        shot["captions"] = [caption]
        with self.assertRaisesRegex(ValueError, "Caption.*protected"):
            preview_story.compile_variant(story, ENTRY)
        caption.update(style="compact", align="left")
        result = preview_story.compile_variant(story, ENTRY)["shots"][0]["overlays"][0]
        self.assertLess(result["region"][2], 600)
        self.assertEqual(result["region"][0], result["region"][1])

    def test_click_without_a_readable_result_requires_more_evidence(self):
        for result in (None, {"startMs": 28960, "endMs": 29200,
                              "region": [400, 1531, 500, 17], "method": "frame-review"}):
            with self.subTest(result=result):
                story = example_story()
                story["variants"][ENTRY["key"]]["shots"][0]["result"] = result
                with self.assertRaisesRegex(ValueError, "prepare.*result"):
                    preview_story.compile_variant(story, ENTRY)

    def test_explicit_trim_may_not_remove_the_confirmation(self):
        story = example_story()
        story["variants"][ENTRY["key"]]["shots"][0]["trim"] = {"startMs": 0, "endMs": 24000}
        with self.assertRaisesRegex(ValueError, "prepare.*result"):
            preview_story.compile_variant(story, ENTRY)

    def test_locale_reuse_requires_an_explicit_reason(self):
        story = example_story()
        entry = {**ENTRY, "key": "en-US/mac_16_10", "locale": "en-US"}
        story["variants"][entry["key"]] = deepcopy(story["variants"][ENTRY["key"]])
        with self.assertRaisesRegex(ValueError, "prepare.*locale"):
            preview_story.compile_variant(story, entry)
        story["variants"][entry["key"]]["shots"][0]["reuseReason"] = "Language-neutral fixture"
        self.assertEqual(preview_story.compile_variant(story, entry)["locale"], "en-US")

    def test_redaction_may_not_hide_the_confirmed_result(self):
        story = example_story()
        story["variants"][ENTRY["key"]]["shots"][0]["redactions"] = [
            {"startMs": 28800, "endMs": 32000, "region": [390, 1520, 520, 40]}
        ]
        with self.assertRaisesRegex(ValueError, "prepare.*redaction.*result"):
            preview_story.compile_variant(story, ENTRY)

    def test_alignment_with_two_anchors_strips_protected_input(self):
        take = example_story()["takes"]["original"]
        events = [{"type": "click", "clockMs": 1100, "position": {"x": 12, "y": 100}},
                  {"type": "typing", "clockMs": 1200, "sensitive": True, "text": "protected"}]
        anchors = [{"clockMs": 1000, "sourceMs": 0, "uncertaintyMs": 10},
                   {"clockMs": 3000, "sourceMs": 2000, "uncertaintyMs": 20}]
        self.assertEqual(event_mapping(events, take)["events"], [])
        aligned = event_mapping(events, take, anchors)["events"]
        self.assertEqual(aligned, [{"type": "click", "sourceMs": 100, "uncertaintyMs": 20,
                                    "position": {"x": 12, "y": 100}}])
        anchors[1]["sourceMs"] = 2300
        with self.assertRaisesRegex(ValueError, "drift"):
            event_mapping(events, take, anchors)

    def test_capture_adapter_reports_manual_resolution_without_exposing_origin(self):
        fixture = {"version": 1, "recording": {"path": "/unrelated/host/path.webm",
                                               "dimensions": {"width": 2560, "height": 1600}},
                   "edit": {"clips": [{"start_ms": 11150, "end_ms": 35150}],
                            "cover": {"at_ms": 17810}, "camera": [{}]}}
        result = capture_decisions(fixture, example_story()["takes"]["original"])
        self.assertEqual(result["clips"][0]["trim"], {"startMs": 11150, "endMs": 35150})
        self.assertEqual(result["manualReview"], ["camera"])
        self.assertNotIn("/unrelated/", str(result))

    def test_localized_caption_collision_and_reading_time(self):
        story = example_story()
        shot = story["variants"][ENTRY["key"]]["shots"][0]
        shot["captions"] = [{"id": "confirmation", "text": "完成，问题已复制。", "startMs": 17000,
                            "endMs": 20500, "position": "bottom"}]
        shot["protect"] = [{"startMs": 28000, "endMs": 31500, "region": [400, 1450, 500, 17]}]
        with self.assertRaisesRegex(ValueError, "Caption.*protected"):
            preview_story.compile_variant(story, ENTRY)
        shot["captions"][0].update(position="top", endMs=17300)
        with self.assertRaisesRegex(ValueError, "reading time"):
            preview_story.compile_variant(story, ENTRY)
