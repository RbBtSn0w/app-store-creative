"""CLI entry points for the shared story and review workflow."""
import json
from pathlib import Path


def add_commands(preview):
    inventory = preview.add_parser("find-takes", help="Discover existing recordings in project media directories")
    inventory.add_argument("--directory", action="append", help="Project-relative directory to search")
    inspect = preview.add_parser("inspect-take", help="Probe a local recording and optional Capture decisions")
    inspect.add_argument("--source", required=True)
    inspect.add_argument("--locale")
    inspect.add_argument("--target")
    inspect.add_argument("--revision")
    inspect.add_argument("--provenance", choices=("import", "native", "capture", "simulator", "fixture"), default="import")
    inspect.add_argument("--test-clip", action="store_true")
    inspect.add_argument("--screenplay", help="Project-relative Capture screenplay file")
    inspect.add_argument("--journal", help="Project-relative normalized input journal")
    preflight = preview.add_parser("windows", help="List available macOS windows for the exact bundle ID")
    preflight.add_argument("--bundle-id", required=True)
    result = preview.add_parser("check-result", help="Sample a marked result region in the decoded take")
    result.add_argument("--source", required=True)
    result.add_argument("--before-ms", required=True, type=int)
    result.add_argument("--start-ms", required=True, type=int)
    result.add_argument("--end-ms", required=True, type=int)
    result.add_argument("--region", required=True, nargs=4, type=int, metavar=("X", "Y", "WIDTH", "HEIGHT"))
    result.add_argument("--expect", help="Exact positive OCR text (macOS Vision)")
    result.add_argument("--language", default="en-US")
    cue = preview.add_parser("frame-cue", help="Build a live checkpoint cue from two reviewed frames")
    cue.add_argument("--source", required=True)
    cue.add_argument("--before-ms", required=True, type=int)
    cue.add_argument("--after-ms", required=True, type=int)
    cue.add_argument("--region", required=True, nargs=4, type=int, metavar=("X", "Y", "WIDTH", "HEIGHT"))
    capture_plan = preview.add_parser("capture-plan", help="Resolve capture tasks and reusable footage in story order")
    capture_plan.add_argument("--spec", required=True, help="Project-relative capture specification")
    capture = preview.add_parser("record-shot", help="Record a prepared window until the planned result has held")
    capture.add_argument("--spec", required=True)
    capture.add_argument("--shot", required=True)
    capture.add_argument("--window-id", required=True, type=int)
    capture.add_argument("--ready", required=True, help="Observed starting checkpoint ID")
    capture.add_argument("--owner", required=True)
    capture.add_argument("--retry-of")
    capture.add_argument("--retake", action="store_true")
    capture.add_argument("--confirm", required=True, choices=("RECORD",))
    binding = preview.add_parser("capture-take", help="Inspect or bind footage reviewed against a capture task")
    binding.add_argument("--spec", required=True)
    binding.add_argument("--shot", required=True)
    take_origin = binding.add_mutually_exclusive_group(required=True)
    take_origin.add_argument("--artifact", help="Successful managed recording artifact")
    take_origin.add_argument("--source", help="Project-relative recording from a consumer or Capture")
    binding.add_argument("--provenance", choices=("import", "capture", "simulator"), default="import")
    binding.add_argument("--marks", help="Project-relative action and result frame marks")
    movie = preview.add_parser("capture-draft", help="Assemble and render a Studio draft from a verified task take")
    movie.add_argument("--spec", required=True)
    movie.add_argument("--shot", required=True)
    movie.add_argument("--artifact", required=True, help="Successful managed recording artifact")
    movie.add_argument("--captions", help="Project-relative JSON mapping step IDs to localized captions")
    movie.add_argument("--action-marks", help="Project-relative reviewed source intervals bound to a recording hash")
    movie.add_argument("--duration", type=float, help="App Preview duration from 15 to 30 seconds, fixed by editPlan when present")
    preview.add_parser("plan", help="Resolve story variants, clip geometry and source dependencies")
    preview.add_parser("review", help="List drafts, proposals and time-coded reviewer notes")
    draft = preview.add_parser("draft", help="Render a local story or proposed revision")
    draft.add_argument("--variant", required=True)
    draft.add_argument("--proposal")
    proposed = preview.add_parser("propose", help="Plan a scoped structured edit from Agent or reviewer feedback")
    proposed.add_argument("--variant", required=True)
    proposed.add_argument("--edit", required=True, help="Project-relative JSON edit")
    proposed.add_argument("--reason", required=True)
    proposed.add_argument("--draft", help="Exact draft reviewed for this proposal")
    proposed.add_argument("--recipe-sha256", help="Recipe hash from the reviewed draft")
    note = preview.add_parser("note", help="Save a note bound to a draft, shot and time")
    note.add_argument("--draft", required=True)
    note_position = note.add_mutually_exclusive_group(required=True)
    note_position.add_argument("--at-ms", type=int)
    note_position.add_argument("--at-frame", type=int)
    note.add_argument("--text", required=True)
    for name, decision in (("accept", "accepted"), ("discard", "discarded"), ("restore", "restored")):
        action = preview.add_parser(name, help=f"Mark the proposal as {decision}")
        action.add_argument("--proposal", required=True)
        action.add_argument("--reviewed-revision", required=True)
        if name == "accept":
            action.add_argument("--draft", help="Exact rendered proposal draft to accept")
        action.set_defaults(preview_decision=decision)
    apply_plan = preview.add_parser("apply-plan", help="Preview the saved recipe changes for an accepted draft")
    apply_plan.add_argument("--proposal", required=True)
    apply_plan.add_argument("--restore-of", help="Preview restoration of a completed application")
    apply = preview.add_parser("apply", help="Confirm a reviewed application or restoration of one project variant")
    apply.add_argument("--proposal", required=True)
    apply.add_argument("--restore-of")
    apply.add_argument("--reviewed-revision", required=True)
    apply.add_argument("--operation-id", required=True)
    apply.add_argument("--preview-digest", required=True)
    show = preview.add_parser("media", help="Resolve verified local draft media")
    show.add_argument("--draft", required=True)
    show.add_argument("--kind", default="video", choices=("video", "poster", "frames"))
    replay = preview.add_parser("replay", help="Replay a verified sealed story recipe in a separate directory")
    replay.add_argument("--archive", required=True, type=Path)
    replay.add_argument("--variant", required=True)
    replay.add_argument("--output", required=True, type=Path)


def execute(root, args):
    import preview_take
    action = args.action

    def read(name):
        from configuration_layers import _read_regular
        return json.loads(_read_regular(preview_take.project_file(root, name)))

    if action == "inspect-take":
        result = preview_take.describe(root, args.source, args.locale, args.target, args.provenance,
                                       args.revision, args.test_clip)
        if args.screenplay:
            result["capture"] = preview_take.capture_decisions(read(args.screenplay), result["take"])
        if args.journal:
            journal = read(args.journal)
            result["alignment"] = preview_take.event_mapping(journal.get("events", []), result["take"],
                                                            journal.get("anchors"))
        return result
    if action == "find-takes":
        return preview_take.discover(root, args.directory or ["takes", "recordings", "inputs/video", ".creative/inputs/video"])
    if action == "windows":
        from preview_capture import windows
        return windows(args.bundle_id)
    if action == "check-result":
        from preview_result import sample
        return sample(root, args.source, args.region, args.before_ms, args.start_ms, args.end_ms,
                      args.expect, args.language)
    if action == "frame-cue":
        from capture_frame_cues import prepare
        return prepare(root, args.source, args.region, args.before_ms, args.after_ms)
    if action == "replay":
        from preview_story_media import replay
        package = args.archive if args.archive.is_absolute() else root / args.archive
        output = args.output if args.output.is_absolute() else root / args.output
        return replay(package, args.variant, output)
    from artifact_lifecycle import Lifecycle
    import preview_review
    cfg = args.config if args.config is None or args.config.is_absolute() else root / args.config
    core = Lifecycle.from_configuration(root, cfg)
    revision = core._configuration_layers.revision
    if action == "capture-draft":
        captions = read(args.captions) if args.captions else None
        marks = read(args.action_marks) if args.action_marks else None
        return preview_review.capture_draft(core, args.spec, args.shot, args.artifact, revision, captions, args.duration,
                                            action_marks=marks)
    if action in ("capture-plan", "record-shot", "capture-take"):
        import preview_capture
        entry, plan = preview_capture.resolve(core, preview_capture.specification(root, args.spec))
        if action == "capture-plan":
            return plan
        task = preview_capture.task_for(plan, args.shot)
        if action == "record-shot":
            return preview_capture.record_shot(core, plan, task, args.window_id, args.ready, args.owner,
                                               args.retry_of, args.retake)
        if args.artifact:
            acquired = preview_capture.materialize_with_evidence(core, plan, task, args.artifact)
            source, captured_revision = acquired["source"], acquired["capturedRevision"]
            provenance = "native"
        else:
            source, provenance = args.source, args.provenance
            captured_revision = plan["sourceRevision"]
        if args.marks:
            return preview_capture.binding(root, entry, plan, task, source, read(args.marks), provenance,
                                           captured_revision=captured_revision)
        return preview_take.describe(root, source, entry["locale"], entry["target"], provenance,
                                     captured_revision, test_clip=True)
    if action in ("plan", "review"):
        return preview_review.status(core, verify_sources=action == "plan")
    if action == "draft":
        return preview_review.render(core, args.variant, revision, args.proposal)
    if action == "propose":
        return preview_review.propose(core, args.variant, revision, read(args.edit), args.reason,
                                      draft=args.draft, recipe_sha256=args.recipe_sha256)
    if action in ("apply-plan", "apply"):
        import preview_review_apply
        if action == "apply-plan":
            core = preview_review_apply.recover(core)
            return preview_review_apply.plan(core, args.proposal, core._configuration_layers.revision, args.restore_of)
        return preview_review_apply.commit(core, args.proposal, args.reviewed_revision, args.operation_id,
                                           args.preview_digest, args.restore_of)
    if action == "note":
        position = {"outputFrame": args.at_frame} if args.at_frame is not None else {"outputMs": args.at_ms}
        return preview_review.note(core, {"draft": args.draft, **position, "text": args.text})
    if action == "media":
        return {"path": str(preview_review.media(core, args.draft, args.kind))}
    return preview_review.decide(core, args.proposal, args.reviewed_revision, args.preview_decision,
                                 draft=getattr(args, "draft", None))
