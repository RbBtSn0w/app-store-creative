# Managed Lifecycle Contract

## Ownership and Evidence

The runtime lifecycle core owns records and storage. Producers execute capture, composition, and encoding; ASC executes external reads and writes. Keep platform authentication and API contracts in the official plugins.

Use `--help` on each nested command before execution. Record IDs returned by commands; do not infer IDs, success, or ownership from filenames. Source imports are managed artifacts. Attempts require current lease tokens for registration and termination; recover an expired attempt explicitly, preserving the original interruption. Register input dependencies and portable logical paths for all outputs. Standalone producer files are not automatically candidates or approved releases.

## Explicit Archive Choice

Exploration may omit `archivePolicy`. Before producing the run that will be sealed,
choose and declare one shared project policy. The runtime never infers a choice
from installed tools, existing pointer files, or host-local backend configuration.

```json
{"archivePolicy": {"schema_version": 1, "mediaMode": "lfs"}}
```

Allowed modes are `git`, `lfs`, and `external`. An external declaration additionally
requires a portable named `backend`, for example `team-media`; Git and LFS must
not declare a backend. Backend access locations remain in protected host-local
`mediaBackends`, not in the shared policy. The media budget remains in
`artifactPolicy.mediaBudgetBytes`, which requires integer `schema_version: 1`
(omitting `schema_version` fails with `Unsupported artifact policy schema or fields`):

```json
{"artifactPolicy": {"schema_version": 1, "mediaBudgetBytes": 1073741824}}
```

This field must be explicitly declared as a nonnegative integer before producing
the run that will be sealed. Omitting it remains valid for exploration, but formal
sealing and independent package verification refuse the undeclared budget. The
budget is advisory: exceeding it produces a warning, not automatic deletion or
a paid-service change.

The original run snapshot binds the declaration. Sealing refuses an undeclared
run even if the current configuration was later changed. Produce a new run after
choosing the policy. Delivery records, manifests, and portable recipes retain the
same choice; independent verification rejects disagreement. Externalization and
publication require the actual retrieved mode and backend to match that choice.
No historical policy is inferred or backfilled.

## Design Approval and Sealing

Validate the candidate, present the exact result to the human, and record a real authorization reference only after approval:

```sh
python3 <runtime-root>/scripts/app_store_creative.py approval record --repo <repo> --candidate-id <candidate-id> --validation-id <validation-id> --actor <human> --authorization-reference <human-message-reference> --confirm APPROVE
python3 <runtime-root>/scripts/app_store_creative.py delivery seal --repo <repo> --candidate-id <candidate-id> --validation-id <validation-id> --approval-id <approval-id>
```

Sealing creates an immutable revision; edits require a new candidate and approval. The returned local delivery path is not itself Git persistence evidence. Use actual full commits and independently verified archive retrieval. Git actions remain separately user-authorized.

Design approval snapshots the run's release target in addition to its candidate, validation, and configuration bindings. Sealing refuses a different target; portable archive verification requires the approved target to match the manifest, with nonempty platform and version. A changed run target makes the approval stale. Missing target bindings are not inferred or backfilled. ASC resource relationships still require independent resolution by the official executor.

## ASC Handoff

The target JSON declares `app_id`, `bundle_id`, `version_id`, and `platform`. Resolve actual resource identities with the official ASC plugin. `bundle_id` is required and must match `project.bundleId` in the sealed configuration (`Remote target requires explicit bundle_id`). A local file or intent never proves an upload.

```json
{"app_id": "123456789", "bundle_id": "com.example.app", "version_id": "<version-uuid>", "platform": "MAC_OS"}
```

Target fields must be nonblank strings and the remote platform must match the sealed delivery. The same check applies when creating Git/external plans and when consuming them for upload approval, handoff export, or external preparation. These local checks do not establish that an ASC version belongs to an app or corresponds to the release version; the official executor must resolve those live relationships.

Local and external delivery paths compare revision, project, target, and parent revision with the sealed manifest. External planning checks the independently hydrated package; later consumption reads the manifest from the bound Git commit, verifies its hash, then checks the same delivery identity. Changing the local delivery record cannot relabel an external archive as another project or target. These checks do not repair altered records.

```sh
python3 <runtime-root>/scripts/app_store_creative.py publication plan --repo <repo> --delivery-id <delivery-id> --archive-commit <full-sha> [--archive-remote <remote-name>] --target <target.json>
python3 <runtime-root>/scripts/app_store_creative.py approval record-upload --repo <repo> --publication-id <publication-id> --actor <human> --authorization-reference <human-message-reference> --confirm APPROVE
python3 <runtime-root>/scripts/app_store_creative.py publication export --repo <repo> --id <publication-id> --confirm
python3 <runtime-root>/scripts/app_store_creative.py publication observe-batch --repo <repo> --id <publication-id> --observations <normalized.json> --evidence <executor-evidence-file>
python3 <runtime-root>/scripts/app_store_creative.py publication observe --repo <repo> --id <publication-id> --observation <bound-observation.json> --evidence <executor-evidence-file>
python3 <runtime-root>/scripts/app_store_creative.py publication status --repo <repo> --id <publication-id>
```

For `git`-mode archives on a locally committed, not-yet-pushed branch, omit `--archive-remote`: `publication plan` verifies the commit via an independent `--no-local` clone of the local repository (`source_scope: "local-repository"`). Supply `--archive-remote <remote-name>` only after pushing the commit to that remote (required for `lfs`-mode archives and for remote-availability proof); passing `--archive-remote` for an unpushed commit fails independent retrieval.

The normalized observation must bind plan hash, target, artifact and remote resource identities, gate, source, time, evidence reference, and facts. Do not fabricate observations from upload logs or infer poster readiness from a selected time code. The current runtime consumes normalized evidence; ASC response normalization is not yet a complete automatic adapter. Report that integration gap when it matters.

Use `publication status` or `publication inspect --path <committed-publication-dir>` in a clean checkout to inspect committed releases and handoffs anchored on `manifest_sha256`, even when pre-squash archive commit SHAs are absent from single-branch history.

## Consolidated `.creative/` Control Plane & External State

Projects can consolidate tracked control-plane files under `.creative/` (`/.creative/config.json`, `/.creative/releases/`, `/.creative/publications/`) instead of root-level `creative.config.json`, `creative-releases/`, and `creative-publications/`. Configuration discovery resolves `.creative/config.json` first and falls back to `creative.config.json`, failing explicitly if both exist without `--config`.

When `.creative/config.json` is active and no explicit `storage.workspaceRoot` is configured, ephemeral runtime state (`objects/`, `records/`, `work/`, `.cache/`) defaults outside the repository under `CREATIVE_STATE_DIR/<repo-hash>` (or the OS cache directory `~/Library/Caches/app-store-creative/<repo-hash>` on macOS), keyed by resolved worktree path so concurrent worktrees stay isolated and `rm -rf` of external caches never deletes tracked control-plane files.

`publication inspect` resolves committed archives only from the `archive_path` recorded in `plan.json`, not by searching for `manifest_sha256`. Keep existing committed releases and publications at their recorded paths; apply `.creative/` only to new deliveries unless relocating an existing archive with a newly planned and approved publication.

## Retention and Recovery

Inspect inventory and plan maintenance before mutation. Unknown files remain report-only; candidate/approval/delivery/publication, incident, and lease dependencies protect objects. Quarantine, restore, and purge are distinct operations. Do not delete custom roots, Git history, or remote media caches.

After interrupted relocation, explicitly identify the original workspace for `resume-relocate` or `rollback-relocate`. A switched target needs reverse relocation; interrupted rollback does not undo an activated destination. Independent LFS retrieval is verified against temporary file remotes. Independent external media retrieval is implemented and tested with temporary versioned filesystem backends and exact Git metadata commits. Hosted remote authentication, production backend durability, and the complete real-product source invalidation matrix still require acceptance; temporary backend tests do not prove those gates.


## Record Version Boundary

Lifecycle records must be JSON objects with an integer `schema_version` equal to `1`. Boolean, floating-point, string, missing, and unknown versions are refused when reading. Writers may omit the version and receive the current version; an explicitly supplied unsupported version is refused before creating a record. This version boundary does not replace each entity's required field and provenance validation.

Runs snapshot `workflow` at creation with exactly `name`, `version`, and `implementation`: name `app-store-creative`, integer contract version `1`, and a validated `source-payload-sha256-v1` implementation identity. This snapshot identifies the implementation that started the run; a later runtime does not rewrite it or require its source fingerprint to equal the current runtime. Missing or unsupported workflow snapshots refuse run consumption. There is no compatibility reader or backfill.

Record reads also require the content `id` to match the requested identity. A symbolic link in the record path, including a parent directory alias inside the workspace, is refused. These checks detect mismatched identities and existing aliases; they do not prove protection against every concurrent filesystem replacement race.

Run status uses the same checked reader for attempt start and outcome records. A dangling outcome link is an invalid record location, not evidence that an attempt is still running.

Archive verification requires an object manifest with integer version `1` and list-valued `files`, `assets`, and `recipe_inputs`. File sizes are nonnegative integers and hashes are lowercase SHA-256 values. Media and recipe input bindings must match both the path and hash of the file manifest; an existing path alone is insufficient.

Media bindings belong under `media/` and recipe inputs under `recipe/inputs/`. Bindings must completely cover the files in their namespace, with unique artifact identities; distinct source identities may share one path only when bound to the same file hash. Only `screenshot`, `preview`, and `poster` are deliverable media roles; evidence is not uploadable media.

Rendered evidence is sealed under `evidence/render/`. The derived input alias index is checked against all registered imported source paths and hashes; it is recipe metadata, not a source artifact.

Portable verification cross-checks candidate, passing `media-v1` validation, and design approval evidence, including candidate hash, selected asset order, run/validation identities, configuration hash, and nonempty human authorization reference. This establishes internal consistency; a reference string alone does not authenticate human consent. Keep the trusted manifest hash and authorization provenance supplied by the owning workflow.

Sealed archives contain `evidence/provenance.json`, preserving the selected roots and their complete dependency closure with producer terminal states. Verification rejects cycles, missing or unrelated nodes, failed or partial outputs, and file/binding mismatches. Lease tokens are not exported. The graph proves internal provenance consistency, not the authenticity of a real product capture or human consent.

Design and upload approval creation share one authorization metadata validator. Both actor and authorization reference must be nonblank strings; invalid values are refused before writing an approval. This input check does not authenticate the human source of the referenced authorization.

Approval consumption rechecks authorization metadata and scope. Publication status, handoff, and sanitized approval export share the same upload predicate, including exact target and plan hash. Invalid approval metadata remains pending. Sealing rechecks design authorization and configuration binding before producing a package.

Run history and sealing share the same design approval check. Invalid authorization metadata or candidate/validation/configuration bindings produce `STALE` with reasons in status, and sealing refuses them.

Local approval and sealing require a `media-v1` validation bound to the candidate's run, with `PASS` and an explicit empty error list. Unknown policies or inconsistent PASS records cannot authorize delivery.

Retention protects dependencies through the same iterative closure traversal as production and archive verification. A cycle or missing node in the protected reference graph refuses the cleanup plan; object integrity and quarantine checks remain maintenance-specific.

Use `delivery --repo <repo> status --id <delivery-id>` to recheck sealed package, recipe, provenance, and delivery identity bindings without writing records. It reports local PASS/FAIL with reasons; remote status remains UNKNOWN. Local archive integrity does not prove upload completion.

Studio exposes `GET /api/deliveries/<delivery-id>` using the same delivery status verifier. A known corrupt package returns a local FAIL result with reasons; an unknown identity returns 404. The endpoint does not write records or imply remote completion.

Find historical deliveries with `delivery --repo <repo> list --limit 20 [--cursor <id>]` or `GET /api/deliveries?limit=20&cursor=<id>`. Records are sorted by creation time and identity; new deliveries do not shift an existing cursor. Summary metadata is not current verification evidence: use delivery status for each package.

## Repository Operations Runbook

The source repository documents the operator procedure in `docs/artifact-operations.md`, including production, sealing, Git retrieval, ASC handoff, maintenance, and recovery boundaries. Packaged agents use this lifecycle contract and specialist skills as their executable guidance; do not assume repository-only documentation is bundled.

## Reverse Relocation

A switched destination returns through `storage plan-reverse-relocate`, `verify-reverse-relocate`, `prepare-reverse-relocate`, and `switch-reverse-relocate`. Preserve the workspace path active before the reverse operation. Use `resume-reverse-relocate --source-workspace <that-path>` after interruption; the configured workspace may already point elsewhere. Preparation does not switch roots. Review and apply actual staging ignore rules before copying.

Reverse execution persists intent, fences source writes, exchanges occupied original roots or publishes missing roots, checks bytes, updates configuration and binding evidence, syncs directories, and activates the target. Original copies remain at `preserved_backups`; no deletion is implied. Sync failure after an exchange must resume by recorded directory identities, never blindly exchange again. Completed recovery rechecks receipts without modifying current data. Verified activated forward or reverse operations can be reversed again. Repeated roots use journaled location projections: pin exact predecessor bytes and prior switch receipts, retain immutable history, then publish the new view. Interrupted rollback restores prior views and only removes a newly introduced view whose exact bytes and journal match. Temporary-workspace tests cover full-root and shared-workspace cycles, resume, rollback and evidence tampering; backup retention, complete filesystem races, process-interruption validation and real-product end-to-end acceptance remain incomplete.

Interrupted reverse switches may use `rollback-reverse-relocate --source-workspace <workspace-before-reverse> --confirm ROLLBACK`, with actor and reason. It verifies source data, backup bytes, directory identities and configuration, persists rollback intent, restores root positions and source configuration, retires owned pending controls without losing evidence, then releases the source fence after sync. New staging remains preserved. Once rollback starts, continue rollback; forward resume is refused. An activated target refuses interrupted rollback. Do not use forward relocation recovery commands for reverse plans.


## Relocation Backup Inventory

`inventory` and Studio `GET /api/inventory` share the same core read. `relocation_backups` verifies activated forward source copies and reverse backups against plan, preparation, intent, receipt, recorded directory identity and full file hashes. Forward plans pin source-root identities; the pre-switch source-tree manifest hash is bound to the receipt and rechecked by recovery. Only exact, authority-matching controls added by that switch are exempt from extra-file reporting; unknown files remain visible. It reports VERIFIED, CHANGED, MISSING, IDENTITY_CONFLICT, UNSAFE or ACTIVE_CONFLICT; invalid operation evidence and directory-read failures remain unverified. Unknown files are preserved. Unobserved bytes remain null, and capacity exposes unobserved-copy and unverified-operation counts. This is not cleanup approval. Operation-bound staging and pending roots are reported separately with phase and content status. PREPARED receipts pin canonical creation-proof hashes in staging_root_proof_sha256. Preparation, switch, forward resume, reverse recovery/rollback and inventory verify those bindings before using directory identities; missing identity evidence or a changed ownership marker stays UNVERIFIED_OWNERSHIP. Partial contents, unknown files, published pending targets and reverse pending backups remain visible. Backup retention and reclamation remain incomplete. The HTTP endpoint accepts no arbitrary path query.


Relocation-copy retention planning uses `cleanup plan-relocation-retention --retention-days <days>` with an explicit nonnegative policy. Only registered CAS objects at their recorded physical positions in verified completed copies may be eligible. Each candidate pins a verified independent active object, hash, size and file identity. Work files, metadata and recovery controls remain protected. Pending or unverified operations, configured source paths, unexpired retention, corrupt or missing recovery media and same-inode hardlinks prevent eligibility. This is a durable plan, not execution authorization; copy preparation, quarantine commit, restore and purge use the dedicated commands below and revalidate at execution time. Existing object cleanup commands do not accept these plans.


`cleanup verify-relocation-retention --id <plan-id>` revalidates the same retention state under the lifecycle transaction. Plans bind retained-file identities, independent recovery identities, live configuration and all non-maintenance lifecycle record contents. Same-byte file replacement, new runs, changed references or recovery media make the old plan stale. Additional maintenance plans do not invalidate the reference snapshot. Verification returns READY and eligible counts without creating a new record or modifying media. It accepts only relocation retention plans. A later execution must run this gate within its transaction and provide interruption recovery; an earlier READY result is not authorization for later filesystem mutation.


Relocation quarantine preparation uses `cleanup prepare-relocation-quarantine --id <retention-plan-id>` and `cleanup resume-relocation-quarantine-preparation --id <operation-id>`, each requiring actor, reason and `--confirm PREPARE`. Preparation revalidates the plan, persists operation/directory identity and per-file creation evidence, exclusively creates payloads relative to a verified directory FD and copies eligible objects, verifies hashes and identities, syncs files and ancestors, then revalidates references before writing PREPARED. The prepared receipt binds operation hash and copy identities with source_removal_executed=false. Source removal is not implemented by these commands. Complete payloads can resume after sync interruption; partial or corrupt payloads, replacement identities, aliases and unknown files are preserved and refused. First preparation-failure evidence is immutable. Managed preparation media lives under workspaceRoot/maintenance/relocation-quarantine; inventory, removal commit, restore and purge are provided by the dedicated use cases below; preparation alone does not execute them.


Shared inventory adds quarantine_preparations for CLI and Studio /api/inventory. Preparation phase and observed content status are independent. Operation/plan hashes, configuration authority, derived paths, directory identity, creation records and prepared receipt bindings are checked before scanning. Replacement files, changed bytes, extra files and links are reported; unsafe or missing roots remain unobserved, and unreadable trees or invalid evidence remain unverified. Capacity exposes observed logical bytes, inode-deduplicated local block estimates and unobserved/unverified counts. This is read-only preparation inventory, not source-removal approval. The read-only inventory UI, removal commit, restore and purge are implemented as separate use cases; full maintenance action views and real-product acceptance remain incomplete.


Relocation quarantine commit and restore use dedicated cleanup commands with QUARANTINE/RESTORE confirmation, actor and reason. Commit validates the preparation and retention snapshot, syncs a commit intent, then exclusively displaces each original file within its parent using a verified directory FD. Original inode and complete bytes remain in the reserved source-side location; independently prepared media also remains. This removes the original path, not media bytes. Interrupted commit revalidates logical pre-displacement state using only intent-bound exact identities and hashes; new references prevent further moves. Restore preflights all locations, validates bound receipts and identities, never overwrites a conflicting original path and can resume after receipt interruption. It permits new references because it restores bytes. Inventory exposes COMMIT_STARTED, QUARANTINED, RESTORING and RESTORED, with unknown removal completion for partial execution. Retained-root inventory recognizes verified source dispositions as QUARANTINED, listing operation-bound relative and retained paths, hashes and sizes without changing original manifests. Unknown files, corrupt bytes and invalid evidence remain visible; disposition_errors prevent new cleanup selection. Restored roots return to VERIFIED; reverse relocation requires restoration first. Purge and maintenance/relocation coordination use the dedicated gates below; full retained-source projections, broader races and process-interruption verification remain incomplete.


Relocation quarantine purge planning uses `cleanup plan-relocation-purge --id <quarantine-operation-id>` (default quarantine retention seven days) and `cleanup verify-relocation-purge --id <purge-plan-id>`. Plans list only source-side retained media and prepared copies, pin file/parent identities, hashes and sizes, and bind independently verified current registered objects. Restore or purge intent, pending/unverified relocation evidence, configured source paths, incident dependencies, non-independent or corrupt recovery objects and abnormal retained roots refuse planning. Revalidation binds live configuration, all non-maintenance lifecycle records, inventory and immutable operation receipts. Changed references, identities or edited paths make plans stale. This is a distinct relocation-purge-plan; ordinary trial-object purge must not execute it. Actual deletion uses the dedicated executor below; no bytes are removed by planning or verification.


`cleanup purge-relocation --id <relocation-purge-plan-id>` requires actor, reason and `--confirm PURGE`. It revalidates the plan, syncs purge intent, then records each file checkpoint before exclusively capturing the exact inode relative to a verified parent FD and deleting the captured file. Every step rechecks immutable plan/intent, references, independent recovery and complete protected-root file sets. Only checkpoint-bound missing media is accepted on original-plan retry. Other plans cannot take over, restore stops at purge intent, and reappearing files are preserved. Completion retries verify receipts, checkpoints and remaining guard files. Inventory exposes PURGING/PURGED and source purged_files with PURGED/PARTIALLY_PURGED without changing original manifests. Logical bytes removed do not establish physical space savings. Metadata, unknown files and active objects are retained. Maintenance/relocation coordination is implemented through the gates below; full historical retained-source projections, broader races, explicit reconstruction after purge and real process-interruption acceptance remain incomplete.

## Maintenance and relocation coordination

Forward and reverse relocation planning, revalidation, and preparation reject unfinished maintenance. An uncommitted relocation quarantine preparation can be cancelled with `cleanup cancel-relocation-quarantine-preparation --id <operation-id> --actor <owner> --reason <reason> --confirm CANCEL`. Cancellation records an immutable terminal receipt and preserves every file; it forbids further preparation or commit and does not reclaim space. Commit or purge intent prevents cancellation. Verified cancellation, restoration, or purge terminal metadata permits new relocation plans, including historical bindings resolved through verified switches. Completed relocations bind quarantine directory and file identities in the prepared receipt. Inventory resolves current copies through verified activation and switch evidence, including reverse returns to the same paths, without rewriting maintenance records. Cancelled/restored copies retain their terminal phase and report actual content; relocated purged copies retain checkpoint-bound removal evidence and observe current empty roots. Interrupted forward resume and reverse resume/rollback revalidate quarantine identities at journal-resolved locations before further mutations. Reverse switch receipts also bind quarantine trees in preserved destinations; recovery checks both copied data and preserved backups. Full retained-source projections, parent-path races, and real process-interruption acceptance remain incomplete; these observations do not authorize cleanup.


## Studio inventory presentation

The read-only Asset inventory panel calls the same `GET /api/inventory` use case as the CLI. It displays local category sizes, media exceptions, unverified operations, retained relocation copies, staging, and isolation preparations. Terminal phases and actual content status remain independent. Unknown sizes are not zero; incomplete responses cannot become empty healthy inventory. A check clears prior observations, retains an actionable error on failure, and can be retried; its completion timestamp is not ongoing verification. Unsaved project edits are outside the saved configuration being observed. Complete maintenance action views and product end-to-end acceptance remain incomplete.

## Observation completeness

A confirmed absent directory is distinct from an unreadable tree. Directory-walk or file-lstat failure sets that area's counts and sizes to null and adds a scoped observation_errors entry with area, path and reason. Unreadable objects expose registered identities in unobserved_registered rather than reporting them missing. Empty quarantine/purge arrays in an unobserved object tree do not prove zero presence. Other readable areas remain observable. An unreadable or unsafe authoritative record tree fails the inventory request instead of returning partial references. Retention planning and execution require complete records and object observation; relocation snapshots require complete relevant storage observations and strict file enumeration. An earlier inventory response does not bypass execution-time checks. Injected read-failure acceptance does not establish real OS-permission, parent-path race or process-interruption safety.


## Draft storage preview

`storage preview --draft <complete-config.json>` and Studio `POST /api/storage/preview` with a config draft use the same read-only resolver. They return absolute bindings, explicit/default/derived root sources, changed-root and managed-relocation flags, and managed project-identity conflicts. They neither create directories nor save configuration. Unsafe or conflicting ownership evidence and invalid path boundaries fail rather than imply save eligibility. A preview does not check every execution lease, relocation fence or target write permission and cannot authorize mutation; actual saves and relocations revalidate independently. Studio root-editing and save-time preview use the shared resolver. Protected host-local overrides and forward/reverse owning-layer relocation are integrated; exhaustive relocation acceptance remains incomplete.


## Studio directory settings

Output directories edits four project-level roots and removes an override when its field is cleared. Explicit preview displays server-resolved absolute paths and project/default/derived provenance; edits clear old observations. Requests are generation-bound so older completions cannot replace newer drafts, and incomplete responses, failures and timeouts cannot become valid previews. Every shared save flow rechecks the exact save snapshot through the preview endpoint, rejects managed migration and identity conflicts, then uses conditional configuration save for independent revalidation. Preview and UI fields do not move media or authorize migration. Protected host-local overrides participate in previews and shared conditional saves. These fields edit shared project settings; they do not edit the private local document.


## Configuration layers and authority

The read-only configuration_layers module composes built-in defaults, shared project storage, then host-local per-root overrides. The selected creative.config.json maps to adjacent creative.config.local.json; custom names derive the same .local suffix. A local document requires schema_version=1, matching project_id and storage; optional mediaBackends holds named filesystem access locations. It cannot override recipes, approvals or publishing. Git worktrees require real ignored and untracked evidence, including negated rules; reading does not modify rules or the index. Both document hashes and local absence bind the revision, with regular-file identity checks, duplicate-key refusal and re-observation before return. Callers must still revalidate before mutations. This resolver binds relocation planning, configuration write evidence and the internal Lifecycle.from_configuration runtime factory. Managed CLI and Studio readers, shared conditional saves, capture import, poster extraction and screenshot production use protected host-local overrides. Forward owning-layer relocation supports local targets; reverse local relocation is integrated; exhaustive acceptance remains incomplete. There is no standalone compatibility integration requirement. Runtime adoption must preserve portable recipe identity, strip local paths from archival/exported evidence and update the appropriate layer during relocation.


The layer foundation also provides read-only plan_storage_change and verify_storage_change. A change pins both source document bytes/hashes, file identities/modes and local absence, plus recipe identity and exact target bytes/path/revision. With no local file it targets the shared storage section; with a local file it targets only that file and materializes a complete root set so omitted values cannot fall back to old shared locations. Verification reloads the caller-supplied project authority, rechecks actual Git protection and regenerates the whole plan; edited paths/payloads, changes to either document, same-byte inode replacement, permission changes and local creation/deletion invalidate it. Source bytes are private operational recovery evidence and must not enter exported recipes or publication records. These functions do not write, authorize a save or implement relocation/recovery. Production adoption must journal the owning-layer update and bind both source/target document states before activating the new storage.


Existing forward relocation plans now bind configuration_change evidence from the layer foundation when a shared authority file exists. Revalidation, preparation and pre-fence switching regenerate this evidence, including host-local absence and shared file identity. Newly appearing local configuration, same-byte source replacement, or edited target proposals make the plan unusable before staging/intent writes. A plan without a shared file explicitly records no change authority and becomes stale if that file appears; switching still requires a regular authority file. A local-only configuration without shared recipe authority is refused. Forward local-layer switching and interrupted recovery use the owning document contract; reverse local relocation is integrated; exhaustive acceptance remains incomplete.


Reverse planning and pre-exchange verification also bind configuration_change for the current active source and exact original-root target. Same-byte source identity replacement, local appearance and edited layer proposals refuse preparation or exchange. Shared-owner forward resume/rollback and reverse intent validation recheck host-local absence before further writes, swaps or configuration overwrite. Newly introduced local files remain preserved and block recovery; recovery does not delete them. After explicitly restoring the reviewed layer state, the original operation can continue. Shared configuration is still validated against journal-allowed source/target bytes across atomic commits; its original inode is not incorrectly required after an intentional configuration replacement. Reverse local-layer switching is integrated; true process-interruption safety and all parent-path races remain incomplete.

The internal configuration_preparation module stages a verified owning-layer update beside its target using exclusive creation and private permissions. Its workspace journal binds the complete plan, actor, reason, parent identity and staged file identity. Actual Git rules must protect both payload and journal before writes. PREPARED means the payload was synchronized and revalidated; storage_activated remains false and both source documents remain unchanged. Complete payloads can resume preparation after sync interruption; partial, substituted, stale or unowned files are preserved and refused. This foundation has no public command and does not yet commit configurations, activate storage, retire staging or enable host-local runtime overrides.

Prepared configuration returns use verify_prepared_storage_change to reobserve the complete plan, intent, creation proof and prepared receipt. The verifier checks owning target bytes, file and parent identities, source layers, storage binding and actual Git protection, and performs no writes. Every private journal path is checked before any preparation write, including an absent file that is still force-tracked in the Git index. A complete payload without its prepared receipt is not committed evidence. Switch executors must use this verifier before replacement; forward and reverse switching and resume are integrated; forward and reverse rollback share the restoration identity contract.

Forward relocation switching now prepares and verifies its owning configuration payload under the existing source lock. Its preparation records are stored as configuration-* suffixes within the relocation journal, excluded from the media snapshot and transferred with the operation evidence. After publishing target roots, switching revalidates the source layers and staged payload before copying those exact bytes into the mode-preserving atomic replacement file. Source identity substitution or staged payload modification leaves the operation interrupted and the source configuration intact. Relocation Git policy includes exact private configuration staging and journal suggestions. Reverse switching and interrupted switch resume share these proofs; host-local target switching uses the same owning-layer authority described below.

Forward resume now verifies the exact switch-intent preparation reference and, while source configuration bytes remain installed, revalidates both source layers and staged evidence before any recovery mutation and again before replacement. Same-byte source or staged identity substitution is refused without creating resume intent. Recovery after target replacement now uses the pre-rename installation proof described below; reverse switching and resume share the installation proof; forward rollback uses the restoration proof described below.

Forward configuration installation records the replacement inode before rename, including device, inode, mode, size and mtime, bound to the plan and preparation hashes. ctime is excluded because rename changes it; target bytes remain independently verified. Both pre-rename and post-rename recovery require this proof, preserving substituted or unowned files and refusing same-byte replacement inodes. Existing proofs are revalidated and their directories resynchronized before retrying replacement. Late installation evidence is transferred to target operation records. Exact Git suggestions cover installation staging and proof. Unjournaled orphan temporary files are preserved and refused; their retirement, complete parent/rename race protection and real process-interruption validation remain pending.

Forward rollback revalidates original source-layer identity or the installed target inode before creating rollback intent. Restoration uses the same journaled replacement contract, bound additionally to rollback intent and exact original bytes. Interrupted restoration can continue only at its own recorded restored inode; same-byte external replacements at source, installed or restored paths and substituted restoration temporary files are preserved and refused. Configuration identity is rechecked after media validation before completion. Git suggestions include restoration staging and proof. Host-local writes use the owning-layer authority. Staging retirement, full path races and real process-interruption validation remain pending.

Reverse switching prepares its configuration under the existing source lock and binds the exact preparation receipt in switch intent. Execution and resume verify source-layer and staged identity before exchanges and again before replacement; after replacement they require the recorded installation inode. Late installation proof is transferred to the returned workspace. Reverse Git suggestions cover configuration staging and journals. Retained forward source inventory treats installation proof as an owned late control only after checking its plan and preparation bindings; unknown files remain extra files. Host-local target writes use the owning-layer authority; staging retirement acceptance remains pending.

Reverse rollback now checks original source-layer, installed or restored inode evidence before mutations and again before directory reverts and configuration replacement. Its rollback intent binds source_config_sha256 as well as switch_intent_sha256. Restoration uses the shared pre-rename inode journal, bound to that immutable intent and exact original bytes. A sync interruption after restoration can continue only at the recorded restored inode; same-byte external replacements and source changes during root reverts preserve files and refuse completion. Actual Git protections cover restoration staging and proof. Shared-workspace control retirement and preserved backup verification remain part of the existing rollback path. Host-local owning-layer relocation is integrated. Orphan/staging retirement, full path races and process-interruption acceptance remain incomplete.

Lifecycle.from_configuration is the canonical disk-backed layered runtime factory. It binds the effective configuration, storage roots and private observation of both document revisions, identities and local absence. Layered instances revalidate before transactions, under the workspace lock and before new run recording; changed authorities require a new instance. Runs retain effective config plus configuration_layers provenance and a separate project_config_snapshot. The authoritative shared snapshot is freshly loaded after revalidation rather than taken from a mutable cache. This provenance is private workspace data, not portable archive metadata. Managed CLI and Studio workflows use this factory. Forward/reverse owning-layer relocation is integrated. Old standalone write workflows are removed. Explicit in-memory draft and historical-binding construction remains distinct.

Layered runs can seal and independently restore a portable archive without exporting the host workspace root, configuration path or layer observation. Sealing removes runtime storage from the recipe. Both sealing and independent archive verification reject storage, configuration_layers and project_config_snapshot in portable recipes, even when an archive manifest has matching recomputed file hashes. This verifies the managed sealing path and known private recipe fields; broader producer logs and source-evidence privacy still require acceptance. Owning-layer relocation is integrated; complete staging and retained-copy maintenance acceptance remains incomplete.

The public lifecycle CLI dispatcher uses Lifecycle.from_configuration for ordinary lifecycle actions, including storage inspection and new runs. Protected host-local storage overrides therefore affect those operations, and runs preserve the shared recipe snapshot and private layer provenance. Archive actions remain independent, and explicit relocation recovery uses its recorded source authority. Host-local owning-layer relocation is integrated. No compatibility loader is part of the new contract.

CLI and Studio draft storage previews use preview_configuration to combine a shared draft with the currently protected local document. They compare effective bindings, report local/project/default/derived root sources and perform no writes. Studio accepts and labels local sources. Shared conditional saves independently revalidate both layers; preview success is not authorization to bypass save or relocation checks.

Studio shared-draft reads and conditional saves now bind project and protected local document revisions. The editor receives the shared recipe, not merged host settings. Saving compares effective bindings, backs up exact shared bytes in the current layered workspace and reobserves both layers before atomic shared replacement. Local files are preserved; genuine effective root changes require relocation. Managed Studio capture, poster and screenshot production also use layered authority; owning-layer relocation is integrated and has separate recovery verification. The final external-writer race between reobservation and replacement also remains an acceptance gap.

Studio managed inventory, run and delivery lists/details, candidate media retrieval and managed input serving now use the layered runtime factory. Capture import uses the same effective workspace, preserving project and local document bytes. A local-root HTTP import can therefore be retrieved and observed through those same managed views. Managed screenshot production status and poster revision/loading use layered authority. Rendering and validation use the managed contract; no compatibility write path is retained.

Studio poster extraction now creates a layered runtime and checks the same combined document revision returned by the shared editor. Changed host-local authority rejects stale requests before extraction. Poster outputs are registered in the effective workspace; shared and local configuration bytes are preserved. HTTP adapter tests use a simulated extractor and do not establish native video production acceptance. Managed screenshot production and status integration use layered authority; real rendering acceptance remains pending.

Managed screenshot production and latest-candidate lookup now load layered configuration. Reviewed revisions bind both documents; production reobserves their identities and contents after rendering before candidate promotion. Studio export and production status use that same revision and effective configuration. Adapter tests establish local-root candidate and status consistency with a test renderer; real-browser/native product acceptance remains pending. Managed export/validation authority and owning-layer relocation are integrated.

owning_document reconstructs a recorded storage-change plan from exact project/local source bytes and caller-authorized configuration paths. It verifies complete plan consistency and identifies owning source/target bytes, mode and effective target recipe. Configuration installation and restoration use this contract in addition to live preparation and inode evidence; restoration must match exact owning source bytes. This helper is not a live authorization check. Forward switching and recovery use the owning target; reverse local execution is integrated; exhaustive acceptance remains incomplete.

Internal installation_paths derives the actual owning target from verified recorded layer authority. Installation/restoration stage adjacent to that document and verify its inode, exact bytes and original mode; local targets also require current Git ignored/untracked protection before staging and proof verification. Unit journals establish local install/restore behavior, not public relocation acceptance. Public forward local switching and recovery use that owning target; reverse execution is integrated; exhaustive acceptance remains incomplete.

Relocation recovery_source reconstructs effective historical source configuration from recorded project/local layers when configuration_change evidence is present. The backed-up owning bytes must match that evidence before recipe hash, storage binding, owner and configuration authority checks. Recovery requires the new configuration_change authority; single-document legacy fallback is removed. Reading recovery authority performs no writes and is not permission to adopt current host overrides; executors still need live identity and Git checks. Public forward local switching and recovery are integrated; reverse local execution is integrated; exhaustive acceptance remains incomplete.

Recovery source metadata use bounded regular-file reads and duplicate-key-refusing object parsing; missing layered authority is refused. Ambiguous authority records are preserved and refused. Matching recomputed backup hashes do not permit a backup that differs from the recorded owning-layer source. These checks are read-only and do not complete local relocation execution.

Forward relocation planning and read-only verification accept effective layered runtimes and bind source_config_file_sha256 to the actual owning document. A local target plan can be READY as a verified proposal; that status does not authorize execution. Forward local prepare and switch use verified owning-layer targets and exact bytes. Reverse local planning uses the same owning-layer authority.

Relocation Git policy validates the recorded owning-layer plan and reports configuration_target and configuration_layer. Exact suggestions include the private local document itself and its adjacent installation/restoration staging; shared recipe documents remain trackable. Policy generation does not change files, Git rules or the index and does not authorize local relocation execution.

Forward local relocation now supports preparation, switching, interrupted resume and rollback. Effective target recipe hashes remain separate from local document bytes; source backup hashes bind the local owner. Shared recipe bytes and identity are rechecked during local installation/recovery, local Git protection is required, and source-copy evidence verifies the effective historical recipe. Tests include a real Git workspace and public CLI switch, post-install interruption resume/rollback and refusal after shared-recipe change. Local reverse migration and repeated round trips are verified; full path races and real process-interruption acceptance remain pending.

The redesign has no historical compatibility requirement. New owning-layer records are the sole recovery and retained-source authority; missing configuration_change evidence is refused instead of falling back to a legacy recipe. Existing files are preserved, not silently migrated or deleted. Retired standalone write paths are not a compatibility commitment.

Public local reverse planning, preparation, switching, resume and rollback use the same owning document authority as forward migration. Original effective recipe reconstruction is separate from local backup bytes; reverse installation/restoration target the actual local document while shared project bytes and identity remain protected. Tests verify A→B→A→B→A, real Git public reverse CLI switches, and post-install interruption resume/rollback. All-operation process-interruption, parent-path race and cross-filesystem acceptance are still required; passing these scenarios does not close the entire storage capability.

Standalone verify/publish commands, the legacy task engine, and its project/release templates are removed. Media probes return facts without writing release locks; candidate validation owns immutable validation records and publication export owns handoff records. The installed shell launcher delegates to the same managed CLI. Existing unmanaged files are preserved and do not become lifecycle authority.

## Production commit history

Business record commits first persist an immutable event under records/events. The event pins the record path, SHA-256, timestamp, known actor, client execution ID, and Python runtime version. The event is a commit intent, not a success flag. `history verify` derives COMMITTED, INCOMPLETE, or CHANGED from actual recorded bytes; missing event coverage and duplicate references fail the gate. Events never include lease tokens or host paths. Client IDs label executions and do not authenticate human approval.

History verification uses the existing workspace shared lock and strict regular-file reads without repairing or backfilling events. Failed event persistence prevents record publication; failed record publication retains incomplete intent. This covers production, candidate, validation, approval, delivery, publication, observation, and incident records. Maintenance, relocation, and storage fences retain their dedicated operation journals and are not yet covered by this query. Complete producer tool identity, unified operation-journal queries, and real process-interruption acceptance remain required. Record-commit evidence is not media authenticity, design consent, or remote readiness.

Business records require a kernel-assigned _commit_event_id bound to the exact event ID and record bytes. Missing or malformed bindings are refused on read; no legacy backfill is performed. An outcome intent whose write failed can later be distinguished from a different verified takeover commit as NOT_COMMITTED, preserving both facts. Duplicate claims for the same location and expected bytes fail. Artifact and terminal-outcome publication rechecks the lease after intent persistence. Studio GET /api/history and CLI history verify return the same read-only evidence; the HTTP endpoint accepts no workspace query override.


## Review Recovery and Studio

`candidate review --id <candidate-id>` and Studio `GET /api/candidates/<candidate-id>/review` read the same persisted review chain. The read checks current candidate eligibility, exact passing validation and approval bindings, and the local sealed archive when present. It does not create an approval or interpret old records. Studio loads this state before enabling review actions. After an uncertain action response, check saved review before retrying.

Studio exposes explicit candidate validation, design approval and archive sealing actions. Approval requires a human review decision, actor and authorization reference, and an unchecked-by-default confirmation. Agents may exercise this form on isolated test fixtures; such test records are not human authorization for real product materials. Upload approval remains separate. `publication list` and the Studio publication panel show local plans and separately derived upload, processing, media/playback and poster gates. Reading saved evidence does not issue a fresh ASC request.

## Official ASC Preview Response Adapter

Run `publication normalize-asc-preview --id <publication-id> --response <response.json> --scope <scope.json>` to prepare observations without writes. Obtain the response through the official ASC executor's `asc video-previews list --version-localization <resource-id> --output json`. The executor must first confirm that localization's app, version and locale; a preview-list response alone does not establish that relationship.

The scope contains exactly `target`, `artifact_id`, `localization_id`, `remote_id`, `observed_at`, and `evidence_reference`. Target must match the plan, the artifact must be a planned Preview, and references must be sanitized executor identities. The output contains separate observation objects for the existing `publication observe` command. Zero poster dimensions remain failure evidence. Positive dimensions, an image template or a video URL do not prove loading or playback, and never produce a success observation for those gates.


## Control Journal Query

`history operations`, Studio `GET /api/history/operations`, and the journal panel read relocation, maintenance and storage-fence records without adding events or changing operation snapshots. The result is OBSERVED with execution_verified=false. Recorded states and hashes are observations, not proof that side effects completed; use the operation-specific verification and human authorization before recovery or deletion.


## Explicit Missing-Commit Abandonment

`history abandon --event-id <id> --actor <operator> --reason <reason> --confirm ABANDON` records an immutable hash-bound decision only for a currently absent target with no business references. It preserves the original intent and deletes nothing. ABANDONED resolves the bookkeeping decision; it does not assert that the record never existed or that production succeeded. Investigate unexpected record loss and prefer verified backup recovery. Do not use abandonment to conceal missing dependencies or bypass candidate and remote gates.

An abandoned category/identity/suffix is permanently closed. The writer refuses reuse before recording another commit intent. Start a new run or attempt identity for subsequent work; retry does not revive an abandoned target.


## Named External Filesystem Objects

`archive persist-media` saves a registered artifact to an explicitly named filesystem backend and independently retrieves and verifies bytes before recording a stable reference. `archive restore-media` verifies that exact version and restores missing managed CAS bytes without changing artifact metadata. Require a backend name, host-local access configuration or an explicit absolute root, and PERSIST/RESTORE confirmation. References contain provider, backend name, content-addressed object ID/version, SHA-256 and size; local paths and credentials stay outside references. Backend roots must not overlap managed roots. Missing versions never fall back to ASC or original producer paths, and restoration never overwrites existing bytes. Object persistence/recovery also supports the external delivery metadata flow below; publication archive gates are integrated; production backend acceptance remains incomplete.


## External Delivery Metadata

`archive verify-external-git --commit <full-commit> --path <repository-relative-bundle> --expected-sha256 <trusted-descriptor-sha256> --backend <name> --backend-root <absolute-root> [--remote <configured-remote>]` independently checks out the exact commit and retrieves every external object version before validating the original package, recipe and provenance. The proof distinguishes configured-remote from local-repository retrieval and contains no backend access root. This command does not authorize upload; publication-plan, approval and local ASC file preparation are integrated; actual remote ASC execution remains unverified.

`archive externalize --delivery-id <id> --backend <name> --backend-root <absolute-root> --confirm EXTERNALIZE` creates an immutable metadata bundle under publicationRoot from a verified sealed delivery. Media and recipe inputs use stable versioned references; original manifest, configuration and other evidence remain embedded. The original delivery stays unchanged. The bundle is independently hydrated and verified before publication. Commit metadata only after Git authorization; exclude backend objects and machine access paths.

`archive restore-external --path <bundle> --destination <new-directory> --expected-sha256 <trusted-descriptor-sha256> --backend <name> --backend-root <absolute-root> --confirm RESTORE` restores without project configuration or the original workspace. All bytes and original provenance/recipe checks must pass before atomic publication. Use a trusted descriptor hash from a verified delivery/commit, not a hash generated from untrusted input. Temporary clean Git clone retrieval is tested; external publication-plan commit/remote binding is integrated; production backend acceptance remains incomplete.

`publication plan-external` binds a registered external archive ID, trusted descriptor hash, exact Git commit/path, target and independent retrieval proof. Asset paths are relative to `hydrated-package`, never to nonexistent media inside the metadata bundle. Upload approval and publication status verify the same external archive identity and committed descriptor. Remote observations remain separate gates.

After approval, `publication prepare-external --id <id> --backend-root <absolute-root> --destination <new-directory> --confirm PREPARE` retrieves the exact committed metadata and object versions again and returns verified actual file paths for the official ASC executor. Existing destinations are refused. Its local result includes machine paths and must not be committed as the portable plan. Preparation performs no ASC writes and does not prove upload or remote readiness. Production backend and real ASC acceptance remain incomplete.

External plan, approval, export and status checks do not depend on the original delivery directory, working metadata copy or local media cache. Lifecycle records and the exact committed Git repository remain required. Preparation retrieves bytes again from the selected commit and exact external versions. Temporary configured-remote and public CLI tests verify this separation; production backend and real ASC acceptance remain outstanding.

## Protected Named Backend Access

The protected host-local configuration may contain `mediaBackends` mapping stable names to exactly `{ "provider": "filesystem", "root": "/absolute/location" }`. It retains schema_version, project_id and storage. Actual Git ignore/untracked checks apply to the entire file. Access locations stay outside the effective recipe and portable publication plans. Managed object, external archive and publication operations may omit `--backend-root` and resolve the selected backend through these configuration layers. Explicit roots select access for that operation; missing configuration never triggers guessed paths. Standalone consumer restoration/retrieval still requires an explicit root. Storage relocation preserves backend access configuration and binds the full owning document revision.

External preparation saves an immutable `publication-preparations` business record, including its exact plan hash, retrieval proof and local asset paths, with a bound commit event. `publication preparation-status --id <preparation-id>` performs read-locked checks of the binding, complete package and asset list after restart. Missing or changed files fail without rewriting evidence. PASS proves current local preparation only; upload and remote gates remain independent. Local preparation records are not portable Git plans.

Candidate approval, review and sealing compare both the runtime recipe identity and the current owning configuration. A retained runtime cannot approve or seal after the live recipe changes. Changed declared source hashes also block new sealing. Existing immutable approvals and sealed bytes remain historical evidence; independent delivery verification does not require the original mutable source to remain unchanged.

## Producer Implementation Identity

Each kernel initialization observes a portable fingerprint of the runtime's Python and Swift source files. Attempt-start records, business commit events and each sealed provenance node carry the same validated `implementation` identity for that producer: scheme, SHA-256 and file count. Event and archive readers require this contract; missing identities are refused without historical backfill. The fingerprint contains no installation path and distinguishes different source payloads under the same advertised release version.

Its scope is source payload observed at initialization. It is not an authenticated actor, proof of already loaded interpreter code, native binary identity, external tool version or reproducible execution environment. External producer tool versions and credentials remain separate evidence; do not report those requirements completed merely because the source fingerprint exists.

Managed timeline Preview production and poster extraction resolve ffmpeg/ffprobe once, execute their pinned absolute locations, and record portable tool name, reported version token and executable SHA-256. The binaries are rechecked before output publication. Missing tools, invalid version responses or changed executable bytes fail. Portable receipts keep tool evidence without access paths. This proves the observed executables, not their dynamic libraries, operating system, code signing or complete rendering environment. Screenshot rendering and recording executor evidence remain separate requirements.

Native screenshot rendering reads `Browser.getVersion` from the owned live DevTools connection before capturing the page. Each output and registered render-evidence entry retain OBSERVED product, protocol and JavaScript engine versions; response fields such as user agent and revision are excluded. Command-line render paths without live engine evidence report UNKNOWN. Engine evidence does not grant visual approval, prove executable signing, or identify fonts and operating-system libraries.

Native window recording pins the selected Swift driver entrypoint, explicitly selects the macOS SDK and macOS 15 deployment target, and checks compiler/source bytes around compilation. Receipts record compiler version/hash, SDK version, target, compiled recorder hash, ffprobe version/hash and portable OS/version/architecture. Managed recording requires and validates this execution identity before registering success, preserving it in the portable producer evidence. No missing-field compatibility fallback is provided. Compilation evidence does not prove screen capture permission, successful recording or visual approval.

## Studio storage operations

Storage maintenance exposes separate retention planning, quarantine, restoration and permanent deletion planning/execution. Object review displays complete hashes and logical sizes. Actor, reason and explicit unchecked authorization are required for writes; permanent deletion additionally requires typing PURGE. The lifecycle core rechecks references, retention, configuration and object integrity at execution. History is paginated and reports recorded outcomes, not independently verified execution. Failed requests disable further writes until saved records are read; no automatic write retry is performed.

Relocation actions expose forward and reverse planning, verification, preparation and switching using the same lifecycle operations as CLI. Reverse plans require an activated operation ID. Complete source/target bindings and every file/hash/size are reviewed; malformed scope, duplicate files and inconsistent totals are refused by the editor. PREPARE and SWITCH have separate typed confirmations. Requesting a switch disables the shared project save/export path before dispatch; reload after inspecting the outcome to obtain the current configuration.

Interrupted recovery requires the original source workspace, exact operation ID, forward/reverse direction, actor, reason and explicit RESUME/ROLLBACK confirmation. HTTP uses recovery_source to verify original authority before writes. A completed switch uses a separate reverse plan, never interrupted rollback. Recovery requests disable stale project saving/exporting and further recovery writes until inspection and reload. Status independently displays recorded phase, binding writability, target activation and recovery workflow; it does not claim media integrity verification.

Temporary browser fixtures have verified forward/reverse normal switching and forward interrupted resume/rollback. These fixtures do not prove real product publication, cross-filesystem recovery or all concurrent failure scenarios. Relocation retained-copy maintenance is exposed in Studio through /api/relocation-maintenance. Planning displays every protected or eligible source identity. Preparation, resume, cancel, quarantine commit and restoration require the exact saved operation ID, actor, reason and renewed explicit review. Inventory supplies complete original file identities; unknown observations block writes. Permanent deletion has a separate retention-bound plan with the complete deletion and independent recovery lists. After a purge intent is persisted, inventory returns the same hash-bound purge_plan in PURGING/PURGED observations. Studio can explicitly load and review that original plan to resume PURGING; it cannot create a replacement plan or automatically retry deletion. Terminal PURGED observations retain the original list for audit and offer no resume action. The core rechecks plan, references, recovery bytes and deletion checkpoints on every execution. HTTP interruption/restart and real process-death recovery are verified with disposable fixtures; browser final permanent-deletion execution remains unverified.

Studio HTTP publication coordination exposes POST /api/publications/approve-upload with publication_id, actor, authorization_reference and confirm=UPLOAD, and POST /api/publications/export with publication_id and confirm=EXPORT. Exact fields and no query overrides are accepted. Both use the same layered lifecycle kernel as CLI and independently reverify archive/retrieval bindings. Approval binds the immutable plan hash and target. Export writes the immutable ASC handoff locally; it reports uploaded=false and remote_write=false and preserves pending approval when none exists. Export is not permission to upload. The official ASC executor remains responsible for remote planning, approved writes and fresh verification.

The Studio publication panel loads GET /api/publication-handoff/<id> to review the exact target, plan hash and complete assets after archive revalidation. It requires an explicit approving person, human authorization reference and unchecked review confirmation for upload approval. Local export has separate reviewed confirmation. Changing the selected plan resets the form; completion or failure clears the old preview and requires reloading saved evidence before another write. UI approval is a recorded authorization claim, not authentication of the named person or remote execution proof.

Ordinary object purge intents bind the complete plan and quarantine operation hashes; terminal receipts bind the intent hash and exact removed byte count. Resume refuses changed authority. Reading a completed purge rechecks receipt bindings and absence of every planned quarantine object. Reappeared files are preserved and reported as a failure, never silently deleted by an idempotent retry. Missing binding fields are refused without compatibility backfill. These scoped checks do not turn general operation-journal observations into global execution verification.

`history inspect-maintenance --id <operation-id>` and GET `/api/history/maintenance/<operation-id>` expose the same read-locked, scoped effect inspection. Ordinary quarantine verifies the bound cleanup plan, full recovery bytes and absent active objects; restoration verifies active bytes; purge verifies exact terminal bindings and absent planned copies. Relocation quarantine uses identity/content/location observations. Results distinguish PASS, FAIL, INCOMPLETE, NOT_EXECUTED and UNKNOWN; only PASS sets execution_verified=true. The Studio history list explicitly loads these results and clears them on selection or writes. Inspection preserves all records, grants no authorization and does not trigger recovery. General control-journal observations and complete relocation/fence execution verification remain separate.

Ordinary purge saves a per-file checkpoint before unlink, binding the exact plan hash, complete object identity, quarantine path and device/inode. A missing file without its checkpoint cannot be treated as an executed deletion. Replaced files, even with identical bytes, block resume and remain intact. Terminal verification requires every checkpoint. Real process-death fixtures cover persisted overall intent, persisted file checkpoint before unlink and termination before terminal receipt; public CLI resumes the original plan and read-only inspection verifies the terminal effects.

`storage inspect-relocated-objects --id <plan-id>` and GET `/api/storage/relocated-objects?id=<plan-id>` independently inspect the exact object files copied by that plan. Studio presents this scoped check separately from target activation. Plan/intent digest, target activation and target plan identity are rechecked; under the target read lock, paths, sizes and hashes must match. Missing target lock returns UNKNOWN without creating one; unswitched operations return INCOMPLETE, changed bytes FAIL and empty scope never PASS. Later intentional object maintenance can invalidate this current-copy observation without rewriting historical relocation receipts. This check does not verify all current media, archives or historical execution.

Project `artifactPolicy` requires schema_version=1 and rejects unknown fields or invalid nonnegative integer settings. Current defaults are trialRetentionDays=30, diagnosticRetentionDays=14, quarantineDays=7 and unconfigured media budget. `storage artifact-policy` and GET `/api/storage/artifact-policy` observe one resolved policy and digest without writes. Ordinary and relocation maintenance defaults use the project settings; explicit days remain in their plans. Ordinary plans retain the resolved policy and reject changed policy on execution. Studio explicitly loads project settings and resets old review state, or accepts explicitly entered operation days. Registered artifacts with role=diagnostic use diagnosticRetentionDays from completed attempt time. Live references, dependency closure and shared-byte aliases remain protected. Other roles use trial retention. Plan time stays fixed through revalidation and purge; unregistered logs are never automatically classified or removed. `storage media-budget` and GET `/api/storage/media-budget` provide a read-only advisory, also exposed in Studio. Verified retained local revisions count materialized artifact payload copies, excluding metadata. Optional candidate_id estimates one additional revision. Unverified archives keep current and forecast totals UNKNOWN; observed bytes are only a lower bound. Git history and remote storage remain unknown. The report never performs cleanup and does not prove complete remote capacity acceptance.

Approval reads additionally require the exact approval bytes, record location, project identity and record-commit-intent kind to match their persisted event. Missing events or changed actors/authorization references are refused before approval consumption. This applies to design and upload approvals through the canonical reader. It verifies local commit integrity, not the external identity or authenticity of a human authorization reference. Read-only run status exposes damaged current-schema design records as STALE with binding errors; publication status and dry handoff inspection report approval_errors and never count damaged or unreadable records as authorization. Diagnostic bytes do not become lifecycle authority. Sealing, materialized handoff export and external preparation continue to use strict approval reads; diagnosis does not repair or rewrite records.

## Unified Video Export

General CLI/Studio exports with video use the same evidenced Preview executor as managed Preview production. Video artifacts depend on registered source/recipe artifacts and a portable producer receipt, which also references the registered acceptance frame sheet. When `previewVideo.posterRequired` is true, a valid `posterFrameTimeCode` in `HH:MM:SS:FF` is required before starting a run; frames are interpreted using the configured fps. After the video attempt succeeds, the existing managed poster producer creates its own attempt and the resulting poster joins the candidate. A failed poster does not produce a candidate. The acceptance frame sheet is not a poster or human approval.

## Observation Evidence Binding

Every observation requires `evidence_sha256`, a lowercase SHA-256 of nonempty actual evidence bytes. `publication observe --evidence` reads the executor evidence file and verifies those bytes before recording; missing or changed evidence is refused. `normalize-asc-preview` hashes the original response file bytes, preserving whitespace in the hash rather than reserializing JSON. The executor retains the original evidence under the sanitized `evidence_reference`; raw responses and their private paths are not embedded in lifecycle records. Export preserves the digest. This proves byte binding at registration, not executor authenticity, permanent evidence availability, remote facts, playback, or human consent. There is no hash backfill for historical observations.

Observation consumption also verifies the immutable record bytes against their original record-commit event, including entity identity and project binding. Changed facts, evidence hashes, references, or scope cannot be consumed as remote success or exported as verified observations. A missing commit event refuses consumption. This detects a changed record against the retained event; it does not authenticate an executor or provide a signature against coordinated alteration of the event and record.


## Managed observation receipts

`publication retain-evidence` verifies exact original bytes against a committed observation and uses an independent attempt to register a private evidence artifact and immutable association. Success requires the association to be committed and the producer to finish successfully. Association reads verify their commit-event hash and scope; unfinished or altered records cannot be persisted or exported.

`publication persist-evidence` uses the existing versioned external store and verifies independent readback. Host-local named backend configuration remains private. `publication export` emits strict portable evidence locators without raw responses or host paths. `archive retrieve-evidence` consumes a locator bound to a trusted hash and retrieves the exact version to a new destination without workspace or configuration state. These facts do not authenticate the executor or prove remote acceptance; upload, processing, playback and poster gates remain independent.

Archives require `evidence/reviewed-config.json`, containing the approved configuration without host-local storage placement. Its configuration identity must match design approval and validation. The shared source-reference transformation must reproduce `recipe/config.json` exactly. Missing evidence or altered reviewed/portable configuration fails verification; legacy archives are not backfilled.

## Archive repository access

Production may run in an isolated project while approved deliveries are archived in a consuming product repository. Configure `archiveRepositories` only in the protected host-local configuration, mapping a stable name to exactly `{ "root": "/absolute/worktree/root" }`. The root must be an actual Git worktree and must not traverse symlinks. Never put machine locations in the shared recipe or publication plan.

Use `publication plan --archive-repository <name> --archive-path <repository-relative-package>` together. The kernel verifies every committed manifest file or LFS pointer against the immutable approved package and independently retrieves the exact commit from the configured archive remote. The portable plan records the name and relative path; later approval and handoff resolve that name again and recheck committed bytes. Missing access, changed configuration, wrong commits and path traversal fail closed. This neither rewrites the original delivery record nor grants upload approval.

## Derived App Preview posters

A selected poster PNG is an approved visual reference in the sealed delivery, not an independently uploaded ASC resource. Its publication requirement is a browser, media-probe, or human-review media observation of the remote poster against that reference. The preview itself still requires separate upload, processing, playback, and poster gates; the poster gate checks the approved time code, positive dimensions, and actual visual acceptance. API dimensions alone do not prove image loading, and no poster-file upload checksum may be fabricated.

## Configuration Location Transfer

After storage relocation, copying configuration files to another project directory
alone does not transfer authority. Use `storage relocate-configuration --destination
<absolute-directory> --actor <human> --reason <reason> --confirm RELOCATE` from the
current owning configuration. The command publishes exact shared/private bytes,
requires unchanged effective storage roots, then commits a byte-bound transfer
receipt and event in the active workspace. Historical relocation records stay
unchanged. Destination access verifies that receipt, current project identity,
configuration hashes and root binding. The old configuration is fenced for writes;
repeated execution verifies the same destination without overwriting differences.
Interrupted publication before the receipt retains the old authority; rerun from
that source with the same destination. No file or prior recovery copy is deleted.
The transfer follows subsequent committed storage switch evidence to verify the
resulting configuration bytes. New forward and reverse plans issued from the
activated destination remain usable. Plans prepared before configuration transfer
retain their original authority and are not rewritten; finish or cancel pending
operations before transfer, then issue fresh plans from the destination.
