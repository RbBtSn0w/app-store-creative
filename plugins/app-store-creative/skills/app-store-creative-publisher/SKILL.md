---
name: app-store-creative-publisher
description: Plan, execute, recover, and audit human-approved App Store screenshot and App Preview uploads through the official ASC plugin. Use only after local validation, immutable sealing, design approval, and a separate upload approval are present, or when reconciling a partial media upload with live App Store Connect state. Supports App Store featuring nominations. Reconcile authorized iOS In-App Event handoffs.
metadata:
  feedback_target: https://github.com/RbBtSn0w/app-store-creative
---

# App Store Creative Publisher

Resolve `<runtime-root>` as `<plugin-root>/skills/app-store-creative/runtime`.
All executable and template resources ship with the main orchestration skill.


Publish approved media only. Use the official ASC plugin for current authentication, ID resolution, screenshot, and video-preview operations; do not duplicate its connector or API implementation.

## Managed Publication Handoff

For a sealed editable story, the handoff obtains the poster time code from its
reviewed final frame. Draft edits and Studio notes are local production records.
Use the existing approved publication plan and verify remote transcoding,
playback and poster presentation independently.

Read [the lifecycle contract](../app-store-creative/references/lifecycle-contract.md). New work uses a sealed delivery, a publication plan with actual Git retrieval evidence, a separate exact-plan upload approval, and `publication export --confirm`. Do not use `.creative/asc-handoff.json` or a free-floating `publish` confirmation as approval evidence.

Resolve live ASC resource IDs and reconcile the exported plan with fresh ASC state before external mutation. Execute only the human-approved plan through the official ASC plugin. Normalize actual executor observations into the lifecycle contract and use `publication observe`/`publication status`; keep upload, processing, playable video, and decoded poster gates separate. `publication normalize-asc-preview` converts supported official preview-list responses using an exact executor scope. It does not execute uploads, establish app/version/localization relationships, prove playback, or decode a poster. Unsupported response shapes must be reported, never inferred. Never submit a version for review.

## Execution and Recovery

Read [asc-recovery.md](references/asc-recovery.md) before reconciling a partial upload. Refuse CI or unattended external execution. Resolve live app, version, localization, display type, and preview set IDs. Compare the approved publication plan with fresh remote state and use the official ASC plugin to execute only those authorized operations. Register bound observations through the managed publication commands and retain failures or missing evidence explicitly.

Never submit the app version for review, change release options, or delete an old remote set before verified replacements are available. Stop when live ambiguity could target the wrong version or localization. Media cannot be replaced while the review submission is `WAITING_FOR_REVIEW` or `IN_REVIEW` (HTTP 409); report the lock rather than cancelling the submission yourself. A delivered preview is not processed until `videoDeliveryState` is `COMPLETE`, `videoUrl` is non-empty, and any reported `assetDeliveryState` is also `COMPLETE`; see [asc-recovery.md](references/asc-recovery.md).

## Preview observation normalization

```sh
python3 <runtime-root>/scripts/app_store_creative.py publication normalize-asc-preview --repo <repo> --id <publication-id> --response <asc-preview-list.json> --scope <executor-scope.json>
```

The scope requires exactly `target`, `artifact_id`, `localization_id`, `remote_id`,
`observed_at`, and `evidence_reference`. The target must equal the publication
plan; the artifact must be its selected preview. The ASC executor must verify
the app/version/localization relationship before supplying scope. References
must be sanitized identities, and observation time must be timezone-aware.
Normalization returns a wrapper object (`{"remote_write": false, "observations": [...]}`), not a standalone observation record. Passing the wrapper directly to `publication observe --observation` fails with `Invalid observation fields`. Register all items via `publication observe-batch` (idempotent on retries, reporting per-item results and preserving original response bytes), or extract individual `.observations[]` items for `publication observe`:

```sh
python3 <runtime-root>/scripts/app_store_creative.py publication normalize-asc-preview --repo <repo> --id <publication-id> --response <asc-preview-list.json> --scope <executor-scope.json> > normalized.json
python3 <runtime-root>/scripts/app_store_creative.py publication observe-batch --repo <repo> --id <publication-id> --observations normalized.json --evidence <asc-preview-list.json>
# Or register one item manually:
python3 -c "import json, pathlib; data = json.loads(pathlib.Path('normalized.json').read_text()); [pathlib.Path(f'obs-{i}.json').write_text(json.dumps(item)) for i, item in enumerate(data['observations'])]"
python3 <runtime-root>/scripts/app_store_creative.py publication observe --repo <repo> --id <publication-id> --observation obs-0.json --evidence <asc-preview-list.json>
```

Both `publication normalize-asc-preview` and `publication normalize-asc-screenshots` accept single-localization payloads (`versionLocalizationId` + `sets`) as well as aggregate multi-locale responses (`localizations[]`) while always hashing the original unmodified response bytes into `evidence_sha256`. `publication export --confirm` also writes a sanitized `handoff-summary.json` summarizing upload approvals, `asc_guidance`, per-asset gates, and evidence references without exposing host paths.
Normalization hashes the original response bytes into `evidence_sha256`; retain
that exact file under the executor evidence reference. Missing or changed bytes
are refused at registration. The hash does not authenticate the executor or
guarantee permanent retrieval. Normalization alone does not update
publication readiness. A processing state of COMPLETE does not prove playback
or poster loading, and zero poster dimensions remain a separate failure. On newly
uploaded localizations, `previewFrameImage.image.width`/`height` may transiently
stay `0` right after `videoDeliveryState` reaches `COMPLETE`; poll with bounded,
spaced reads before concluding poster generation failed (see [asc-recovery.md](references/asc-recovery.md)).


## Original receipt custody

After registering an observation, use the returned observation ID to retain the exact receipt bytes. Do not substitute normalized JSON, a summary, a URL, or another response. Then persist the retained evidence using a host-local configured backend name and export the publication locator.

```sh
python3 <runtime-root>/scripts/app_store_creative.py publication retain-evidence --repo <repo> --observation-id <observation-id> --evidence <original-receipt> --actor <executor-id>
python3 <runtime-root>/scripts/app_store_creative.py publication persist-evidence --repo <repo> --evidence-id <returned-evidence-id> --backend <configured-backend-name>
python3 <runtime-root>/scripts/app_store_creative.py publication export --repo <repo> --id <publication-id> --confirm
```

Keep receipt bytes and backend access paths private. Exported evidence locators contain immutable version identities, hashes and observation scope; they do not contain original response bodies. Git actions require existing user authorization. Obtain a trusted locator hash from the reviewed exact Git commit, then verify independent retrieval in a clean directory:

```sh
python3 <runtime-root>/scripts/app_store_creative.py archive retrieve-evidence --path <committed-locator.json> --expected-sha256 <trusted-locator-sha256> --backend-root <private-backend-root> --destination <new-receipt-file>
```

This consumer does not require the production workspace or configuration. Hashing an untrusted locator does not establish trust. A successful readback proves byte consistency at that time, not backend permanence, executor authenticity, upload authorization or remote media acceptance. Missing versions and changed bytes must remain failures.

If a request result is unknown, inspect existing records before retrying. Never repeat ASC uploads to repair missing local evidence. An unfinished evidence producer cannot be persisted or exported. Use explicit expired-lease recovery, preserve original work, and create a new retention attempt; do not fabricate a successful outcome for interrupted work.


## Product Page Optimization (PPO) ASC Handoff Protocol

When an experiment is defined in `creative.config.json` and treatment deliveries have been approved and sealed:

1. **Pre-flight Platform Gate**: Check platform eligibility (`app_store_creative.py ppo --repo <repo> plan --experiment <id>`). On macOS, verify the target app is in `READY_FOR_DISTRIBUTION` status and that no `PREPARE_FOR_SUBMISSION` edit drafts exist before scheduling live store experiments.
2. **Compile Handoff Manifest**:
   ```sh
   python3 <runtime-root>/scripts/app_store_creative.py ppo --repo <repo> handoff --experiment <id> \
     --baseline-delivery <baseline_del_id> \
     --treatment-delivery <treatment_id>:<treatment_del_id> \
     --output .creative/ppo-handoff.json
   ```
3. **Audit Execution Plan**: Inspect `.creative/ppo-handoff.json` to review the generated command sequence (`asc product-pages experiments create`, `treatments create`, `localizations create`, and `screenshot-sets upload`) before executing external mutations.


## Publisher Safety & ASC Web UI Invariants (Issue #33)

### 1. `--replace` Pre-Deletion Transient State Warning
- Executing `asc screenshots upload` or `asc video-previews upload` with `--replace` initiates an immediate asynchronous purge of existing sets in App Store Connect before new uploads attach.
- During this 2–5 minute transient phase, inspecting the App Store Connect Web UI will display completely empty galleries. This is expected server-side behavior and does NOT indicate asset loss.
- **Authoritative Verification**: Never verify upload progress or completion via the ASC web dashboard mid-upload. Rely exclusively on authoritative ASC CLI listings:
  ```sh
  asc screenshots list --app <app_id> --version <version> --platform <platform>
  asc video-previews list --version-localization <resource-id> --output json
  ```
  Verify all expected screenshot and preview records are acknowledged by ASC before declaring completion.

### 2. Client Browser-Cache Troubleshooting
- Apple's App Store Connect Single Page Application (SPA) and client browsers can aggressively cache older screenshot and preview assets.
- If manually inspecting the ASC web dashboard post-upload, standard browser reloads may display stale or cached representations.
- **Troubleshooting Guideline**: Use Private/Incognito browsing or a hard browser refresh (`Cmd+Shift+R` / `Ctrl+F5`) for client-side cache troubleshooting. Note that client cache clearing does NOT purge intermediary edge CDN caches, so web dashboard inspection remains advisory only; authoritative verification rests entirely with `asc screenshots list` / `asc video-previews list` CLI queries.

### 3. Explicit Video Poster Frame Timecode
- App Preview video uploads must specify an explicit `previewFrameTimeCode` (e.g. `00:00:19:00`) matching the hero feature in the approved creative plan.
- Omitting `previewFrameTimeCode` causes ASC to default to a 5-second poster frame (`00:00:05:01`), which frequently results in black, transitional, or uninformative store thumbnails on non-primary locales.
- For multi-locale releases with `inheritDefault: true`, ensure each locale either receives its localized video with an explicit timecode or explicitly references the primary storefront's approved preview set.

### 4. `asc video-previews upload` Replacement Flags and Device Types (Issue #40)
- For an authorized non-interactive replacement, supply `--replace --confirm`. ASC purges existing previews before new uploads attach, so this operation is not atomic.
- For macOS desktop App Previews, specify `--device-type DESKTOP` (Apple API uses `DESKTOP`, not `APP_DESKTOP`).

### 5. Asset Library (`--asset-library`), iPhone Duo, & App Clip Header Cards (Issue #76)
- `publication plan` accepts `--upload-method asset-library` (or `publishing.uploadMethod` / `publishing.platforms.<PLATFORM>.uploadMethod`) and emits `asc_guidance` with exact `placement_group` flags verified against `asc asset-library specs`:
  - **iPhone Duo (`IPHONE_DUO`)**: All 4 Duo targets (`iphone_duo_outer`, `iphone_duo_outer_landscape`, `iphone_duo_inner`, `iphone_duo_inner_landscape`) default to Asset Library placement group `IPHONE_DUO_PROFILE` (`--asset-library --placement-group IPHONE_DUO_PROFILE`). Outer and inner Duo screenshots share the 10-screenshot `IPHONE_DUO` slot (and 3-video `IPHONE_DUO_PROFILE` preview limit) per localization. Note: Apple's `IPHONE_DUO_PROFILE` App Preview specs (`1920x886` / `886x1920`) match standard Dynamic Island / Face ID iPhones; reuse the full-bleed iPhone preview asset rather than shipping a letterboxed `1398x2034` outer recording.
  - **App Clip Header (`app_clip_header`)**: Upload 1800x1200 RGB header cards via `asc app-clips header-images create --localization-id <LOC_ID> --file <FILE>` (not `asc screenshots upload`).

### 6. iOS Header & Search Results (`CREATIVE_ASSETS`, `creative-assets.manifest.json`)
- When a sealed iOS delivery includes `ios_product_page_header`, `ios_search_results`, or `ios_header_search_universal`, `publication export --confirm` emits `creative-assets.manifest.json` (`schemaVersion: 1`) prioritizing produced `preview/app_preview.mp4` (5–30s, 30/60fps) over static PNG, and mapping `ios_header_search_universal` (`5244x2950`) once to both `PRODUCT_PAGE_HEADER_ASSET` and `APP_STORE_SEARCH_RESULTS_ASSET`.
- **Preflight & Versioned Apply**:
  ```sh
  asc asset-library manifest plan --app <APP_ID> --version-id <VERSION_ID> --manifest creative-assets.manifest.json --output json
  asc asset-library manifest apply --app <APP_ID> --version-id <VERSION_ID> --manifest creative-assets.manifest.json --journal creative-assets.receipt.json --confirm
  ```
- **Binary-Decoupled Ops Hot-Swap (after an approved app version exists)**:
  Upload new `CREATIVE_ASSETS` media (`asc asset-library images upload` / `videos upload`), swap the localization placement atomically (`asc localizations placements swap --localization-id <LOC_ID> (--image-id|--video-id) <ASSET_ID> --placement-type PRODUCT_PAGE_HEADER_ASSET|APP_STORE_SEARCH_RESULTS_ASSET --placement-id <OLD_PLACEMENT_ID> --confirm`), and submit the asset alone (`asc review items-add --submission <SUBMISSION_ID> --item-type appAssetLibraryImages|appAssetLibraryVideos --item-id <ASSET_ID>`).
- **CPP & PPO Placements**: Custom Product Pages and PPO treatments assign Header/Search assets via `asc product-pages custom-pages localizations placements create` and `asc product-pages experiments treatments localizations placements create` (`DEFAULT_PROFILE`). Read back placements with `asc localizations placements list --localization-id <LOC_ID> --include image,video --output json` and normalize via `publication normalize-asc-screenshots` / `normalize-asc-preview`.



## Custom product page handoff

Use [the CPP executor contract](../app-store-creative/references/custom-product-pages.md) for a campaign. Read the approved handoff's phase and operation scope. Verify the live app → page → page version → CPP localization → media set relationship before writing. A reconcileMedia scope is the target JSON for a sealed publication. Upload exactly the assets selected by that plan in their approved order. Record a fresh observation after each operation. Hand the specific CPP version to the operator for App Review.

## Featuring nominations

For a user-authorized featuring nomination use the [nomination workflow](../app-store-creative/references/featuring-nominations.md). Bind authorization to the reviewed nomination plan, its ASC profile and exact app IDs. Run nomination execute once; reconcile an interrupted operation by reading ASC. A verified draft may later be submitted through its own reviewed plan.

For authorized event operations, use the [In-App Events Publisher workflow](../app-store-creative/references/in-app-events.md). Reconcile event IDs, both localized media slots and the entire review submission before continuing a partial write.
