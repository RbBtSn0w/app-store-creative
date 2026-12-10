"""Local App Preview drafts, scoped revision proposals and reviewer notes."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import time
import unicodedata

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


def _recipe_artifact(core, draft):
    video = core._read("artifacts", draft["media"]["video"])
    recipe_id = draft["media"].get("recipe")
    if recipe_id is None:
        # Older drafts already registered the recipe as a direct video input.
        recipe_id = next((identity for identity in video["inputs"]
                          if core._read("artifacts", identity).get("logical_path") == "draft-recipe.json"), None)
    if recipe_id not in video["inputs"]:
        raise ValueError("Draft is missing its registered recipe")
    artifact = core._read("artifacts", recipe_id)
    if (video["run_id"] != draft["runId"] or video["sha256"] != draft["previewSha256"]
            or artifact["run_id"] != draft["runId"] or artifact["role"] != "source"
            or artifact["partial"] or artifact["logical_path"] != "draft-recipe.json"
            or draft.get("recipeSha256", artifact["sha256"]) != artifact["sha256"]):
        raise ValueError("Draft recipe binding differs from the reviewed video")
    return artifact


def _draft_snapshot(core, draft_id, recipe_sha256):
    from configuration_layers import _document, _read_regular

    draft = core._read(DRAFTS, safe_id(draft_id))
    artifact = _recipe_artifact(core, draft)
    if recipe_sha256 != artifact["sha256"]:
        raise ValueError("Draft recipe hash differs from the reviewed revision")
    raw = _read_regular(core.object_path(artifact["sha256"]))
    if hashlib.sha256(raw).hexdigest() != recipe_sha256:
        raise ValueError("Draft recipe bytes changed")
    recipe = _document(raw)
    if recipe.get("plan") != draft["plan"]:
        raise ValueError("Draft recipe plan differs from the reviewed timeline")
    if "entry" not in recipe:
        config = {**core._run(draft["runId"])["config"], "previewStory": recipe["previewStory"]}
        recipe["entry"], _ = _plan(config, draft["key"])
    return draft, recipe


def _repeated_beats(story):
    groups = {}
    for shot in story["shots"]:
        intent = tuple("".join(char for char in unicodedata.normalize("NFKC", shot[field]).casefold()
                               if char.isalnum()) for field in ("action", "result"))
        if all(intent):
            groups.setdefault(intent, []).append(shot["id"])
    return [ids for ids in groups.values() if len(ids) > 1]


def status(core, verify_sources=False):
    from preview_review_apply import outcomes, recover
    core = recover(core)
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
    drafts = []
    for draft in _records(core, DRAFTS):
        if draft["plan"]["story"] != story_id:
            continue
        row = {k: draft[k] for k in ("id", "key", "plan", "revisionId", "elapsedSeconds", "previewSha256",
                                    "posterSha256", "cache", "baseRevision")}
        row.update({key: draft[key] for key in ("captureId", "direction", "assemblySeconds", "baseDraftId") if key in draft})
        row["matchesSaved"] = draft["plan"] == saved_plans.get(draft["key"])
        try:
            row.update(hasRecipe=True, recipeSha256=_recipe_artifact(core, draft)["sha256"])
        except (ValueError, OSError) as error:
            row.update(hasRecipe=False, recipeError=str(error))
        drafts.append(row)
    reviews = [record for record in _records(core, REVISIONS) if record["story"] == story_id]
    decisions = {}
    for record in _records(core, DECISIONS):
        decisions.setdefault(record["proposal"], record)
    duplicate_outputs = {}
    for draft in drafts:
        duplicate_outputs.setdefault(draft["previewSha256"], set()).add(draft["key"])
    return {"story": {"id": story_id, "benefit": startup["benefit"]}, "variants": variants,
            "sharedTakes": [{"sha256": sha, "variants": sorted(keys)} for sha, keys in by_take.items() if len(keys) > 1],
            "identicalOutputs": [sorted(keys) for keys in duplicate_outputs.values() if len(keys) > 1],
            "repeatedBeats": _repeated_beats(startup),
            "revision": etag, "drafts": drafts,
            "applications": outcomes(core),
            "notes": [record for record in _records(core, NOTES) if record["story"] == story_id],
            "proposals": [{**record, "decision": decisions.get(record["id"], {}).get("decision", "pending"),
                           "acceptedDraft": decisions.get(record["id"], {}).get("draft")}
                          for record in reviews]}


def _expected(core, expected):
    if expected != core._configuration_layers.revision:
        raise ValueError("Project changed; reload the current story before applying this action")


def _frame_at(plan, selection):
    if ("outputMs" in selection) == ("outputFrame" in selection):
        raise ValueError("Select one output time or output frame")
    if "outputFrame" in selection:
        frame = selection["outputFrame"]
    else:
        output = preview_story.integer(selection["outputMs"], "output time",
                                       max_value=math.ceil(plan["duration"] * 1000) - 1)
        frame = output * plan["fps"] // 1000
    return preview_story.frame_anchor(plan, frame)


def _apply_edit(variant, plan, edit):
    kind = edit.get("kind")
    if kind == "variant":
        preview_story.record(edit, ("kind", "value"), label="variant edit")
        return deepcopy(edit["value"])
    if kind == "poster":
        preview_story.record(edit, ("kind",), ("outputMs", "outputFrame"), "poster edit")
        anchor = _frame_at(plan, edit)
        variant["poster"] = {"shot": anchor["shot"], "outputFrame": anchor["outputFrame"]}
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


def propose(core, key, expected, edit, reason, *, draft=None, recipe_sha256=None):
    _expected(core, expected)
    preview_story.text(reason, "revision reason", 2000)
    if (draft is None) != (recipe_sha256 is None):
        raise ValueError("Select both the reviewed draft and its recipe hash")
    basis = {}
    if draft is None:
        entry, previous = _plan(core.config, key)
        story = deepcopy(core.config["previewStory"])
    else:
        original, recipe = _draft_snapshot(core, draft, recipe_sha256)
        if original["key"] != key:
            raise ValueError("The reviewed draft belongs to another variant")
        entry, previous, story = recipe["entry"], recipe["plan"], deepcopy(recipe["previewStory"])
        basis = {"baseDraftId": original["id"], "baseRecipeSha256": recipe_sha256}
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
                                        **basis,
                                        "impact": {"variant": key, "shots": changed,
                                                   "posterChanged": before["poster"] != after["poster"],
                                                   "takeIds": list(plan["takes"])}})


def _note_fields(value):
    preview_story.record(value, ("draft", "text"), ("outputMs", "outputFrame"), "review note")
    return safe_id(value["draft"]), preview_story.text(value["text"], "review note", 2000, multiline=True)


def _note_source(core, draft, anchor):
    plan = draft["plan"]
    shot = next(shot for shot in plan["shots"] if shot["id"] == anchor["shot"])
    take = plan["takes"][shot["take"]]
    video = core._read("artifacts", draft["media"]["video"])
    try:
        for identity in video["inputs"]:
            artifact = core._read("artifacts", identity)
            if (artifact["role"] == "source" and not artifact["partial"] and artifact["run_id"] == draft["runId"]
                    and artifact["logical_path"] == take["source"] and artifact["sha256"] == take["sha256"]):
                core.verify_artifact(identity)
                path = core.object_path(take["sha256"])
                decoded = preview_take.decoded_source_position(path, take, shot, plan["fps"], anchor["outputFrame"])
                if digest(path) == take["sha256"]:
                    return decoded
    except (ValueError, OSError):
        pass
    return {"sourceTiming": "edit-clock"}


def note(core, value):
    draft_id, comment = _note_fields(value)
    draft = core._read(DRAFTS, draft_id)
    plan = draft["plan"]
    anchor = _frame_at(plan, value)
    source = _note_source(core, draft, anchor)
    with core.transaction():
        return core._record(NOTES, {"id": identifier(), "draft": draft_id, "story": plan["story"],
                                    "key": draft["key"], "previewSha256": draft["previewSha256"],
                                    **anchor, **source, "text": comment})


def capture_draft(core, spec, shot, artifact, expected, captions=None, duration=None, *, action_marks=None):
    import preview_capture_edit
    started = time.monotonic()
    _expected(core, expected)
    assembled = preview_capture_edit.assemble(core, spec, shot, artifact, captions, duration, action_marks=action_marks)
    assembled["assemblySeconds"] = round(time.monotonic() - started, 3)
    return render(core, assembled["entry"]["key"], expected, assembled=assembled, started=started)


def render(core, key, expected, proposal=None, *, assembled=None, started=None):
    from managed_poster import produce as produce_poster
    from managed_preview import portable_receipt
    from preview_story_media import render as render_story
    from record_primitives import canonical
    from safe_staging import clone_or_copy
    started = time.monotonic() if started is None else started
    _expected(core, expected)
    config = deepcopy(core.config)
    entry = None
    origin = {}
    ancestry = {}
    if proposal:
        revision = core._read(REVISIONS, proposal)
        pinned = "baseDraftId" in revision
        if (revision["key"] != key or (not pinned and revision["baseRevision"] != expected)
                or _decision(core, proposal).get("decision") == "discarded"):
            raise ValueError("Proposal is for a different variant, has been discarded or needs rebasing")
        if pinned:
            original, snapshot = _draft_snapshot(core, revision["baseDraftId"], revision["baseRecipeSha256"])
            config["previewStory"], entry = deepcopy(snapshot["previewStory"]), snapshot["entry"]
            ancestry["baseDraftId"] = original["id"]
            origin = {field: snapshot[field] for field in ("captureId", "captureReceiptId", "actionClock", "requestedRevision")
                      if field in snapshot}
        config["previewStory"]["variants"][key] = revision["after"]
    if assembled:
        config["previewStory"] = assembled["story"]
        entry, plan = assembled["entry"], assembled["plan"]
        origin = {"captureId": assembled["capture"], "captureReceiptId": assembled["receipt"],
                  **{field: assembled[field] for field in ("editPlan", "direction", "actionClock", "requestedRevision")
                     if field in assembled}}
    elif entry is not None:
        plan = preview_story.compile_variant(config["previewStory"], entry)
    else:
        entry, plan = _plan(config, key)
    hashes = preview_take.source_hashes(core.paths.project, plan)
    audio = entry["config"].get("audioSource") or entry["config"].get("audio_source")
    if audio:
        hashes[audio] = digest(preview_take.project_file(core.paths.project, audio))
    target = {"purpose": "preview-draft", "variant": key, "proposal": proposal}
    if "captureId" in origin:
        target["capture"] = origin["captureId"]
    run = core.start_run(target, source_hashes=hashes)
    attempt = core.start_attempt(run["id"], "preview", "preview-editor")
    work = core.work_path(attempt["id"])
    inputs = work / "inputs"
    try:
        with core.keep_lease(attempt["id"]):
            inputs.mkdir()
            parents = []
            capture_id = origin.get("captureId")
            capture_sha = core._read("artifacts", capture_id)["sha256"] if capture_id else None
            capture_sources = {take["source"] for take in plan["takes"].values() if take["sha256"] == capture_sha}
            for name, sha in hashes.items():
                path = preview_take.project_file(core.paths.project, name)
                provenance = {"inputs": [capture_id]} if name in capture_sources else {}
                artifact = core.register(attempt["id"], path, "source", logical_path=name, **provenance)
                if artifact["sha256"] != sha:
                    raise ValueError("Recording changed during draft preparation")
                target = inputs / name
                target.parent.mkdir(parents=True, exist_ok=True)
                clone_or_copy(core.object_path(sha), target)
                parents.append(artifact["id"])
            recipe = work / "draft-recipe.json"
            recipe_data = {"previewStory": config["previewStory"], "plan": plan, "entry": entry, **origin}
            recipe.write_bytes(canonical(recipe_data))
            registered_recipe = core.register(attempt["id"], recipe, "source", logical_path="draft-recipe.json",
                                              inputs=parents)
            recipe_id = registered_recipe["id"]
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
        media = {"video": movie["id"], "poster": frame["id"], "frames": objects["preview.frames.png"]["id"],
                 "recipe": recipe_id}
        capture = {field: origin[field] for field in ("captureId", "direction") if field in origin}
        if assembled and "assemblySeconds" in assembled:
            capture["assemblySeconds"] = assembled["assemblySeconds"]
        return core._record(DRAFTS, {"id": identifier(), "key": key, "plan": plan, "revisionId": proposal,
                                     "baseRevision": expected, "runId": run["id"], "attemptId": attempt["id"],
                                     "previewSha256": movie["sha256"], "posterSha256": frame["sha256"],
                                     "recipeSha256": registered_recipe["sha256"], "media": media, **capture, **ancestry,
                                     "cache": {"video": result["derivative"].get("reused", False),
                                               "poster": poster["reused"]},
                                     "elapsedSeconds": round(time.monotonic() - started, 3)})


def media(core, draft, kind):
    record = core._read(DRAFTS, draft)
    if kind == "recipe":
        artifact = core.verify_artifact(_recipe_artifact(core, record)["id"])
        return core.object_path(artifact["sha256"])
    if kind not in record["media"]:
        raise ValueError("Unknown draft media")
    artifact = core.verify_artifact(record["media"][kind])
    expected = {"video": "preview", "poster": "poster", "frames": "producer-evidence", "recipe": "source"}
    if artifact["run_id"] != record["runId"] or artifact["role"] != expected[kind] or artifact["partial"]:
        raise ValueError("Draft media binding differs")
    return core.object_path(artifact["sha256"])


def _decision(core, proposal):
    return next((item for item in _records(core, DECISIONS) if item["proposal"] == proposal), {})


def _decide_draft(core, revision, expected, decision, draft_id):
    with core.transaction():
        previous = _decision(core, revision["id"])
        state = previous.get("decision", "pending")
        if state == "accepted" and decision == state and previous.get("draft") == draft_id:
            return {**previous, "revision": expected}
        if decision in ("accepted", "discarded") and state not in ("pending", "restored"):
            raise ValueError(f"Proposal is already {state}")
        if decision == "restored" and state != "accepted":
            raise ValueError("Only an accepted revision can be restored")
        references = {}
        if decision == "accepted":
            if draft_id is None:
                raise ValueError("Select the exact rendered proposal draft you reviewed")
            draft = core._read(DRAFTS, safe_id(draft_id))
            if (draft["revisionId"] != revision["id"] or draft.get("baseDraftId") != revision["baseDraftId"]
                    or draft["key"] != revision["key"]):
                raise ValueError("The selected draft does not render this proposal")
            for kind in ("video", "poster", "recipe"):
                media(core, draft_id, kind)
            references = {"draft": draft_id, "recipeSha256": draft["recipeSha256"]}
        record = core._record(DECISIONS, {"id": identifier(), "proposal": revision["id"],
                                          "decision": decision, **references})
    return {**record, "revision": expected}


def decide(core, proposal, expected, decision, *, draft=None):
    from configuration_layers import load
    from preview_review_apply import commit_locked, recover
    if decision not in ("accepted", "discarded", "restored"):
        raise ValueError("Unknown revision decision")
    core = recover(core)
    _expected(core, expected)
    revision = core._read(REVISIONS, proposal)
    if "baseDraftId" in revision:
        return _decide_draft(core, revision, expected, decision, draft)
    if draft is not None:
        raise ValueError("Create a proposal from the reviewed draft before accepting it in Studio")
    key = revision["key"]
    with core.transaction():
        variants = core._configuration_layers.project_config["previewStory"]["variants"]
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
            operation = commit_locked(core, {"id": identifier(), "proposal": proposal, "variant": key,
                                              "story": revision["story"], "beforeVariant": current,
                                              "afterVariant": replacement, "legacyDecision": decision})
            if operation["status"] == "conflict":
                raise ValueError(operation["reason"])
            record = core._read(DECISIONS, operation["id"])
        else:
            record = core._record(DECISIONS, {"id": identifier(), "proposal": proposal, "decision": decision})
    return {**record, "revision": load(core.paths.project, core.config_path).revision}
