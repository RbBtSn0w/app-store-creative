"""Local App Preview drafts, scoped revision proposals and reviewer notes."""
from copy import deepcopy
import json
from pathlib import Path
import time

from record_primitives import digest, identifier, safe_id
import preview_story
import preview_take
import video_engine

DRAFTS = "preview-drafts"
NOTES = "preview-notes"
REVISIONS = "preview-revisions"
DECISIONS = "preview-decisions"


def _plan(config, key):
    entry = next((item for item in video_engine.resolve_preview_entries(config) if item["key"] == key), None)
    if entry is None:
        raise ValueError(f"No enabled App Preview for {key}")
    plan = preview_story.plan_for_entry(config, entry)
    if plan is None:
        raise ValueError(f"{key} uses a single recording; add an editable story binding")
    return entry, plan


def _records(core, category):
    directory = core.paths.workspace / "records" / category
    if directory.resolve() != directory:
        raise ValueError("Review record directory has been substituted")
    return sorted((core._read(category, path.stem) for path in directory.glob("*.json")),
                  key=lambda item: (item["created_at"], item["id"]), reverse=True)


def status(core, verify_sources=False):
    startup = core.config.get("previewStory")
    etag = core._configuration_layers.revision
    if startup is None:
        return {"story": None, "variants": [], "revision": etag}
    preview_story.validate_story(startup)
    variants = []
    by_take = {}
    for entry in video_engine.resolve_preview_entries(core.config):
        key = entry["key"]
        try:
            plan = preview_story.plan_for_entry(core.config, entry)
            if plan is None:
                continue
            if verify_sources:
                preview_take.source_hashes(core.paths.project, plan)
            for take in plan["takes"].values():
                by_take.setdefault(take["sha256"], set()).add(key)
            variants.append({"key": key, "target": entry["target"], "locale": entry["locale"], "plan": plan})
        except (ValueError, OSError) as error:
            variants.append({"key": key, "target": entry["target"], "locale": entry["locale"], "error": str(error)})
    story_id = startup["id"]
    saved_plans = {item['key']: item.get('plan') for item in variants}
    drafts = [{"id": draft["id"], "matchesSaved": draft["plan"] == saved_plans.get(draft["key"]),
               "captureId": draft.get("captureId"), "hasRecipe": "recipe" in draft["media"],
               **({"direction": draft["direction"]} if "direction" in draft else {}),
               **{k: draft[k] for k in (
        "key", "plan", "revisionId", "elapsedSeconds", "previewSha256", "posterSha256", "cache", "baseRevision"
    )}} for draft in _records(core, DRAFTS) if draft["plan"]["story"] == story_id]
    reviews = [record for record in _records(core, REVISIONS) if record["story"] == story_id]
    decisions = {}
    for record in _records(core, DECISIONS):
        decisions.setdefault(record["proposal"], record["decision"])
    duplicate_outputs = {}
    for draft in drafts:
        duplicate_outputs.setdefault(draft["previewSha256"], set()).add(draft["key"])
    return {"story": {"id": story_id, "benefit": startup["benefit"]}, "variants": variants,
            "sharedTakes": [{"sha256": sha, "variants": sorted(keys)} for sha, keys in by_take.items() if len(keys) > 1],
            "identicalOutputs": [sorted(keys) for keys in duplicate_outputs.values() if len(keys) > 1],
            "revision": etag, "drafts": drafts,
            "notes": [record for record in _records(core, NOTES) if record["story"] == story_id],
            "proposals": [{**record, "decision": decisions.get(record["id"], "pending")} for record in reviews]}


def _expected(core, expected):
    if expected != core._configuration_layers.revision:
        raise ValueError("Project changed; reload the current story before applying this action")


def _apply_edit(variant, plan, edit):
    kind = edit.get("kind")
    if kind == "variant":
        preview_story.record(edit, ("kind", "value"), label="variant edit")
        return deepcopy(edit["value"])
    if kind == "poster":
        preview_story.record(edit, ("kind", "outputMs"), label="poster edit")
        output = preview_story.integer(edit["outputMs"], "poster output time", max_value=int(plan["duration"] * 1000) - 1)
        shot = next(item for item in plan["shots"] if item["outputStartMs"] <= output < item["outputEndMs"])
        variant["poster"] = {"shot": shot["id"],
                             "sourceMs": round(shot["sourceStartMs"] + (output - shot["outputStartMs"]) * shot["speed"])}
        return variant
    if kind not in ("caption", "hold", "camera"):
        raise ValueError("Choose a caption, hold, camera, poster or explicit variant edit")
    shot_id = safe_id(edit.get("shot"))
    binding = next((item for item in variant["shots"] if item["id"] == shot_id), None)
    if binding is None:
        raise ValueError(f"Unknown shot {shot_id}")
    if kind == "hold":
        preview_story.record(edit, ("kind", "shot", "holdMs"), label="hold edit")
        binding["holdMs"] = edit["holdMs"]
    elif kind == "camera":
        preview_story.record(edit, ("kind", "shot", "keyframes"), label="camera edit")
        binding.pop("cameraTimeline", None)
        if edit["keyframes"] is None:
            binding.pop("camera", None)
        else:
            binding["camera"] = deepcopy(edit["keyframes"])
    else:
        fields = ("text", "position", "style", "align")
        preview_story.record(edit, ("kind", "shot", "caption"), fields, "caption edit")
        caption_id = safe_id(edit["caption"])
        caption = next((item for item in binding.get("captions", []) if item["id"] == caption_id), None)
        if caption is None:
            raise ValueError(f"Unknown caption {caption_id}")
        caption.update({field: edit[field] for field in fields if field in edit})
    return variant


def propose(core, key, expected, edit, reason):
    _expected(core, expected)
    preview_story.text(reason, "revision reason", 2000)
    entry, previous = _plan(core.config, key)
    story = deepcopy(core.config["previewStory"])
    before = deepcopy(story["variants"][key])
    after = _apply_edit(story["variants"][key], previous, edit)
    story["variants"][key] = after
    if before == after:
        raise ValueError("The proposal does not change the selected variant")
    plan = preview_story.compile_variant(story, entry)
    before_shots = {shot["id"]: shot for shot in previous["shots"]}
    changed = [{"id": shot["id"], "beforeMs": [old["outputStartMs"], old["outputEndMs"]],
                "afterMs": [shot["outputStartMs"], shot["outputEndMs"]]}
               for shot in plan["shots"] if (old := before_shots[shot["id"]]) != shot]
    with core.transaction():
        return core._record(REVISIONS, {"id": identifier(), "story": story["id"], "key": key,
                                        "baseRevision": expected, "reason": reason, "before": before, "after": after,
                                        "impact": {"variant": key, "shots": changed,
                                                   "posterChanged": before["poster"] != after["poster"],
                                                   "takeIds": list(plan["takes"])}})


def _note_fields(value):
    preview_story.record(value, ("draft", "outputMs", "text"), label="review note")
    return safe_id(value["draft"]), preview_story.text(value["text"], "review note", 2000, multiline=True)


def note(core, value):
    draft_id, comment = _note_fields(value)
    draft = core._read(DRAFTS, draft_id)
    plan = draft["plan"]
    output = preview_story.integer(value["outputMs"], "note timestamp",
                                   max_value=int(plan["duration"] * 1000) - 1)
    shot = next(shot for shot in plan["shots"] if shot["outputStartMs"] <= output < shot["outputEndMs"])
    original = shot["sourceStartMs"] + (output - shot["outputStartMs"]) * shot["speed"]
    with core.transaction():
        return core._record(NOTES, {"id": identifier(), "draft": draft_id, "story": plan["story"],
                                    "key": draft["key"], "shot": shot["id"], "outputMs": output,
                                    "sourceMs": round(original), "text": comment})


def capture_draft(core, spec, shot, artifact, expected, captions=None, duration=None):
    import preview_capture_edit
    _expected(core, expected)
    assembled = preview_capture_edit.assemble(core, spec, shot, artifact, captions, duration)
    return render(core, assembled["entry"]["key"], expected, assembled=assembled)


def render(core, key, expected, proposal=None, *, assembled=None):
    from managed_poster import produce as produce_poster
    from managed_preview import portable_receipt
    from preview_story_media import render as render_story
    from record_primitives import canonical
    from safe_staging import clone_or_copy
    started = time.monotonic()
    _expected(core, expected)
    config = deepcopy(core.config)
    if proposal:
        revision = core._read(REVISIONS, proposal)
        if (revision["key"] != key or revision["baseRevision"] != expected
                or any(item["proposal"] == proposal and item["decision"] == "discarded"
                       for item in _records(core, DECISIONS))):
            raise ValueError("Proposal is for a different variant, has been discarded or needs rebasing")
        config["previewStory"]["variants"][key] = revision["after"]
    if assembled:
        config["previewStory"] = assembled["story"]
        entry, plan = assembled["entry"], assembled["plan"]
    else:
        entry, plan = _plan(config, key)
    hashes = preview_take.source_hashes(core.paths.project, plan)
    audio = entry["config"].get("audioSource") or entry["config"].get("audio_source")
    if audio:
        hashes[audio] = digest(preview_take.project_file(core.paths.project, audio))
    target = {"purpose": "preview-draft", "variant": key, "proposal": proposal}
    if assembled:
        target["capture"] = assembled["capture"]
    run = core.start_run(target, source_hashes=hashes)
    attempt = core.start_attempt(run["id"], "preview", "preview-editor")
    work = core.work_path(attempt["id"])
    inputs = work / "inputs"
    try:
        with core.keep_lease(attempt["id"]):
            inputs.mkdir()
            parents = []
            capture_sources = {take["source"] for take in plan["takes"].values()} if assembled else set()
            for name, sha in hashes.items():
                path = preview_take.project_file(core.paths.project, name)
                provenance = {"inputs": [assembled["capture"]]} if name in capture_sources else {}
                artifact = core.register(attempt["id"], path, "source", logical_path=name, **provenance)
                if artifact["sha256"] != sha:
                    raise ValueError("Recording changed during draft preparation")
                target = inputs / name
                target.parent.mkdir(parents=True, exist_ok=True)
                clone_or_copy(core.object_path(sha), target)
                parents.append(artifact["id"])
            recipe = work / "draft-recipe.json"
            recipe_data = {"previewStory": config["previewStory"], "plan": plan}
            if assembled:
                recipe_data.update(entry=entry, captureId=assembled["capture"], captureReceiptId=assembled["receipt"])
                for field in ("editPlan", "direction"):
                    if field in assembled:
                        recipe_data[field] = assembled[field]
            recipe.write_bytes(canonical(recipe_data))
            recipe_id = core.register(attempt["id"], recipe, "source", logical_path="draft-recipe.json",
                                      inputs=parents)["id"]
            parents.append(recipe_id)
            result = render_story(inputs, entry, plan, work / "preview.mp4", cache_root=core.paths.cache)
            for image in result["render_inputs"]:
                parents.append(core.register(attempt["id"], inputs / image, "source", logical_path=image)["id"])
            outputs = [(Path(result["path"]), "preview", entry["logical_path"]),
                       (Path(result["receipt_path"]), "producer-evidence", "evidence/preview-receipt.json"),
                       (Path(result["frames_path"]), "producer-evidence", "evidence/preview-frames.png")]
            receipt = outputs[1][0]
            receipt.write_bytes(canonical(portable_receipt(json.loads(receipt.read_bytes()),
                                                            inputs, outputs, input_prefix="")))
            objects = {}
            for path, role, logical in reversed(outputs):
                artifact = core.register(attempt["id"], path, role, logical_path=logical, inputs=parents)
                objects[path.name] = artifact
                parents = [*parents, artifact["id"]]
            if any(digest(preview_take.project_file(core.paths.project, name)) != sha for name, sha in hashes.items()):
                raise ValueError("Recording changed during draft rendering")
        core.finish_attempt(attempt["id"], "succeeded")
    except BaseException as error:
        try:
            core.finish_attempt(attempt["id"], "cancelled" if isinstance(error, KeyboardInterrupt) else "failed",
                                type(error).__name__)
        except (ValueError, OSError) as evidence_error:
            error.add_note(str(evidence_error))
        raise
    movie = objects["preview.mp4"]
    poster = produce_poster(core, run["id"], movie["id"], plan["posterSeconds"], "preview-editor",
                            frame=plan["posterFrame"], cache_root=core.paths.cache)
    frame = core.verify_artifact(poster["poster_artifact_id"])
    with core.transaction():
        media = {"video": movie["id"], "poster": frame["id"], "frames": objects["preview.frames.png"]["id"]}
        capture = {}
        if assembled:
            media["recipe"] = recipe_id
            capture = {"captureId": assembled["capture"]}
            if "direction" in assembled:
                capture["direction"] = assembled["direction"]
        return core._record(DRAFTS, {"id": identifier(), "key": key, "plan": plan, "revisionId": proposal,
                                     "baseRevision": expected, "runId": run["id"], "attemptId": attempt["id"],
                                     "previewSha256": movie["sha256"], "posterSha256": frame["sha256"],
                                     "media": media, **capture,
                                     "cache": {"video": result["derivative"].get("reused", False),
                                               "poster": poster["reused"]},
                                     "elapsedSeconds": round(time.monotonic() - started, 3)})


def media(core, draft, kind):
    record = core._read(DRAFTS, draft)
    if kind not in record["media"]:
        raise ValueError("Unknown draft media")
    artifact = core.verify_artifact(record["media"][kind])
    expected = {"video": "preview", "poster": "poster", "frames": "producer-evidence", "recipe": "source"}
    if artifact["run_id"] != record["runId"] or artifact["role"] != expected[kind] or artifact["partial"]:
        raise ValueError("Draft media binding differs")
    return core.object_path(artifact["sha256"])


def decide(core, proposal, expected, decision):
    from configuration_layers import load
    from safe_staging import staged_file
    if decision not in ("accepted", "discarded", "restored"):
        raise ValueError("Unknown revision decision")
    _expected(core, expected)
    revision = core._read(REVISIONS, proposal)
    key = revision["key"]
    with core.transaction():
        config = deepcopy(core._configuration_layers.project_config)
        variants = config["previewStory"]["variants"]
        prior = [item for item in _records(core, DECISIONS) if item["proposal"] == proposal]
        state = prior[0]["decision"] if prior else "pending"
        if decision in ("accepted", "discarded") and state not in ("pending", "restored"):
            raise ValueError(f"Proposal is already {state}")
        if decision == "restored" and state != "accepted":
            raise ValueError("Only an accepted revision can be restored")
        if decision == "accepted":
            drafts = [item for item in _records(core, DRAFTS) if item["revisionId"] == proposal]
            if not drafts:
                raise ValueError("Render the proposal before accepting it")
            media(core, drafts[0]["id"], "video")
            media(core, drafts[0]["id"], "poster")
        if decision != "discarded":
            current = revision["after"] if decision == "restored" else revision["before"]
            if variants.get(key) != current or (decision == "accepted" and state == "pending"
                                                 and revision["baseRevision"] != expected):
                raise ValueError("The revision no longer applies to the current story")
            replacement = revision["before"] if decision == "restored" else revision["after"]
            variants[key] = replacement
            _, plan = _plan(config, key)
            preview_take.source_hashes(core.paths.project, plan)
            core._live_configuration()
            with staged_file(core.config_path.parent) as staged:
                staged.stream.write((json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode())
                core._live_configuration()
                staged.replace(core.config_path)
        record = core._record(DECISIONS, {"id": identifier(), "proposal": proposal, "decision": decision})
    return {**record, "revision": load(core.paths.project, core.config_path).revision}
