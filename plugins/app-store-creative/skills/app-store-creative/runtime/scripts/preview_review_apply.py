"""Apply one reviewed App Preview recipe and recover interrupted configuration writes."""
from copy import deepcopy
import hashlib
import json

import configuration_layers
from configuration_layers import load
from record_primitives import canonical, digest, identifier, safe_id
from safe_staging import staged_file

APPLICATIONS = "preview-applications"


def _digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _read_optional(core, identity, stage):
    try:
        return core._read(APPLICATIONS, identity, stage)
    except FileNotFoundError:
        return None


def _intents(core):
    root = core.paths.workspace / "records" / APPLICATIONS
    if root.resolve() != root:
        raise ValueError("Unsafe preview application records")
    for path in sorted(root.glob("*/intent.json")):
        yield core._read(APPLICATIONS, path.parent.name, "intent")


def _replacement(config, change):
    project = deepcopy(config)
    story = project.get("previewStory")
    key = change["variant"]
    if (not story or story["id"] != change["story"]
            or story["variants"].get(key) != change["beforeVariant"]):
        raise ValueError("The selected variant has changed. Review its current recipe before applying.")
    for identity, edit in change.get("takes", {}).items():
        if story["takes"].get(identity) != edit["before"]:
            raise ValueError(f"Take {identity} changed since the reviewed application")
        if edit["after"] is None:
            del story["takes"][identity]
        else:
            story["takes"][identity] = deepcopy(edit["after"])
    if change["afterVariant"] is None:
        story["variants"].pop(key, None)
    else:
        story["variants"][key] = deepcopy(change["afterVariant"])
    return project


def _config_bytes(project):
    encoded = (json.dumps(project, indent=2, ensure_ascii=False) + "\n").encode()
    if len(encoded) <= configuration_layers.MAX_CONFIG_BYTES:
        return encoded
    compact = json.dumps(project, ensure_ascii=False, separators=(",", ":")).encode()
    if len(compact) > configuration_layers.MAX_CONFIG_BYTES:
        raise ValueError("The preview recipe would exceed the project configuration limit of 30 MB")
    return compact


def _validate_sources(core, project, change):
    if change["afterVariant"] is None:
        return
    from preview_review import _plan
    from preview_take import project_file, source_hashes

    _, compiled = _plan({**core.config, "previewStory": project["previewStory"]}, change["variant"])
    source_hashes(core.paths.project, compiled)
    reviewed_audio = change.get("reviewedAudio")
    if reviewed_audio and digest(project_file(core.paths.project, reviewed_audio["path"])) != reviewed_audio["sha256"]:
        raise ValueError("Reviewed audio bytes changed. Render and review the revision again.")


def _complete(core, intent, status, reason=None):
    if status != "conflict" and intent.get("legacyDecision"):
        from preview_review import DECISIONS

        try:
            decision = core._read(DECISIONS, intent["id"])
        except FileNotFoundError:
            core._record(DECISIONS, {"id": intent["id"], "proposal": intent["proposal"],
                                     "decision": intent["legacyDecision"]})
        else:
            if (decision["proposal"], decision["decision"]) != (intent["proposal"], intent["legacyDecision"]):
                raise ValueError("Recovered decision differs from the configuration operation")
    return core._record(APPLICATIONS, {"id": intent["id"], "proposal": intent["proposal"],
                                      "variant": intent["variant"], "status": status,
                                      "restoreOf": intent.get("restoreOf"), "previewDigest": intent.get("previewDigest"),
                                      **({"reason": reason} if reason else {})}, "outcome")


def _resume(core, intent):
    layers = core._configuration_layers
    status = "restored" if intent.get("restoreOf") or intent.get("legacyDecision") == "restored" else "applied"
    if _digest(layers.project_config) == intent["afterConfigSha256"]:
        return _complete(core, intent, status)
    if layers.local_sha256 != intent["localSha256"]:
        return _complete(core, intent, "conflict", "Host-local configuration changed during the pending operation")
    if layers.revision != intent["beforeRevision"]:
        return _complete(core, intent, "conflict", "Project configuration changed during the pending operation")
    try:
        project = _replacement(layers.project_config, intent)
        _validate_sources(core, project, intent)
        encoded = _config_bytes(project)
    except (ValueError, OSError) as error:
        return _complete(core, intent, "conflict", str(error))
    if _digest(project) != intent["afterConfigSha256"]:
        raise ValueError("Application intent no longer reproduces the confirmed project recipe")
    with staged_file(core.config_path.parent) as staged:
        staged.stream.write(encoded)
        core._live_configuration()
        staged.replace(core.config_path)
    return _complete(core, intent, status)


def recover(core):
    if not any(_read_optional(core, intent["id"], "outcome") is None for intent in _intents(core)):
        return core
    with core.transaction():
        pending = [intent for intent in _intents(core) if _read_optional(core, intent["id"], "outcome") is None]
        if len(pending) > 1:
            raise ValueError("Multiple preview configuration operations require recovery")
        if pending:
            _resume(core, pending[0])
    return type(core).from_configuration(core.paths.project, core.config_path)


def outcomes(core):
    records = [_read_optional(core, intent["id"], "outcome") for intent in _intents(core)]
    return sorted((item for item in records if item), key=lambda item: item["created_at"], reverse=True)


def require_idle(core):
    if any(_read_optional(core, item["id"], "outcome") is None for item in _intents(core)):
        raise ValueError("Recover the pending preview configuration operation before applying another change")


def commit_locked(core, change):
    """Persist a confirmed delta while the caller holds the workspace write lease."""
    require_idle(core)
    layers = core._configuration_layers
    project = _replacement(layers.project_config, change)
    _validate_sources(core, project, change)
    _config_bytes(project)
    intent = core._record(APPLICATIONS, {**change, "beforeRevision": layers.revision,
                                        "localSha256": layers.local_sha256,
                                        "afterConfigSha256": _digest(project)}, "intent")
    return _resume(core, intent)


def _new_delta(core, revision, decision):
    from asc_display_types import target_platform
    from preview_review import _draft_snapshot, _plan
    from preview_take import project_file
    from video_engine import resolve_preview_entries

    draft, recipe = _draft_snapshot(core, decision["draft"], decision["recipeSha256"])
    key = draft["key"]
    story = core._configuration_layers.project_config.get("previewStory")
    source = recipe["previewStory"]
    if (not story or story["id"] != source["id"]
            or [item["id"] for item in story["shots"]] != [item["id"] for item in source["shots"]]):
        raise ValueError("Shared shot IDs or order differ. Review the impact on other variants before migrating the story.")
    entry = next((item for item in resolve_preview_entries(core.config) if item["key"] == key), None)
    if entry is None or not entry.get("target") or not entry.get("locale"):
        raise ValueError("Enable the reviewed locale and target before applying its recipe")
    after = deepcopy(source["variants"][key])
    for name, fallback in (("duration", 20), ("fps", 30)):
        if draft["plan"][name] != entry["config"].get(name, fallback):
            after[name] = draft["plan"][name]
    take_changes = {}
    for shot in after["shots"]:
        identity = shot["take"]
        take = source["takes"][identity]
        existing = story["takes"].get(identity)
        if existing is None:
            take_changes[identity] = {"before": None, "after": take}
        elif existing != take:
            raise ValueError(f"Take {identity} already names different recording evidence")
    change = {"proposal": revision["id"], "draft": draft["id"], "recipeSha256": draft["recipeSha256"],
              "story": story["id"], "variant": key, "scope": {"platform": target_platform(entry["target"]),
              "locale": entry["locale"], "target": entry["target"]}, "takes": take_changes,
              "beforeVariant": story["variants"].get(key), "afterVariant": after}
    proposed = _replacement(core._configuration_layers.project_config, change)
    _, compiled = _plan({**core.config, "previewStory": proposed["previewStory"]}, key)
    if _edit_timeline(compiled) != _edit_timeline(draft["plan"]) or _audio(entry) != _audio(recipe["entry"]):
        raise ValueError("The current project's timing, geometry or audio changes the reviewed output. Render a new draft.")
    audio = _audio(entry)
    if audio:
        reviewed_hash = core._run(draft["runId"])["source_hashes"].get(audio)
        if digest(project_file(core.paths.project, audio)) != reviewed_hash:
            raise ValueError("Reviewed audio bytes changed. Render and review the revision again.")
        change["reviewedAudio"] = {"path": audio, "sha256": reviewed_hash}
    return change


def _audio(entry):
    return entry["config"].get("audioSource") or entry["config"].get("audio_source")


def _edit_timeline(plan):
    labels = {"scene", "purpose", "startState", "action", "result"}
    return {**{k: v for k, v in plan.items() if k not in {"benefit", "shots"}},
            "shots": [{k: v for k, v in shot.items() if k not in labels} for shot in plan["shots"]]}


def _restore_delta(core, proposal, identity):
    original = core._read(APPLICATIONS, safe_id(identity), "intent")
    result = core._read(APPLICATIONS, identity, "outcome")
    if (original["proposal"] != proposal or result["status"] != "applied" or original.get("legacyDecision")
            or any(row["restoreOf"] == identity and row["status"] == "restored" for row in outcomes(core))):
        raise ValueError("Select an active application of this reviewed proposal to restore")
    story = core._configuration_layers.project_config.get("previewStory")
    if not story or story["id"] != original["story"]:
        raise ValueError("The applied story is no longer in the project configuration")
    referenced = {shot["take"] for key, variant in story["variants"].items() if key != original["variant"]
                  for shot in variant["shots"]}
    return {**{field: original[field] for field in ("proposal", "draft", "recipeSha256", "story", "variant", "scope")},
            "beforeVariant": original["afterVariant"], "afterVariant": original["beforeVariant"], "restoreOf": identity,
            "takes": {key: {"before": edit["after"], "after": edit["before"]}
                      for key, edit in original["takes"].items() if key not in referenced}}


def plan(core, proposal, expected, restore_of=None, *, operation_id=None):
    from preview_review import REVISIONS, _decision, _expected

    _expected(core, expected)
    revision = core._read(REVISIONS, safe_id(proposal))
    if restore_of is None:
        accepted = _decision(core, proposal)
        if accepted.get("decision") != "accepted" or not accepted.get("draft"):
            raise ValueError("Accept the reviewed draft before applying its recipe")
        change = _new_delta(core, revision, accepted)
    else:
        change = _restore_delta(core, proposal, restore_of)
    _replacement(core._configuration_layers.project_config, change)
    change.update(id=safe_id(operation_id) if operation_id is not None else identifier(), revision=expected)
    return {**change, "previewDigest": _digest(change)}


def commit(core, proposal, expected, operation_id, preview_digest, restore_of=None):
    core = recover(core)
    with core.transaction():
        recorded = _read_optional(core, safe_id(operation_id), "outcome")
        if recorded:
            if (recorded["proposal"], recorded["previewDigest"], recorded["restoreOf"]) != (
                    proposal, preview_digest, restore_of):
                raise ValueError("Application operation ID belongs to another reviewed change")
            outcome = recorded
        else:
            confirmed = plan(core, proposal, expected, restore_of, operation_id=operation_id)
            if confirmed["previewDigest"] != preview_digest:
                raise ValueError("Preview the exact scoped change before confirming it")
            outcome = commit_locked(core, confirmed)
    return {**outcome, "revision": load(core.paths.project, core.config_path).revision}
