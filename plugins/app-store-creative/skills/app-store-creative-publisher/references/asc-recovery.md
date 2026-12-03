# App Store Connect Recovery

## Before writing

Use the official ASC plugin and resolve IDs from a fresh remote read. Confirm app, version, platform, localization, screenshot display type, and preview set. Compare the upload plan hash with the upload approval. Refuse CI or an expired/mismatched approval.

Use `publication status` to inspect the bound plan and approval, then `publication export --id <publication-id> --confirm` to prepare the managed handoff. These commands perform no ASC mutation. After verifying the exact upload approval and fresh remote target, execute only the approved plan through the official ASC plugin.

## Partial failure

1. Stop broad retries.
2. Read remote state again and identify exactly which locale and media items succeeded.
3. Preserve sealed delivery assets and hashes; do not regenerate them during recovery.
4. Repair the smallest failing boundary, such as one locale, ordering operation, or preview set.
5. Rebuild the plan if remote state changed; obtain a new upload approval when plan content changes.
6. Retry only unresolved operations, then run a fresh audit.

Do not delete the old remote set until verified replacements are locally available and the approved plan explicitly requires replacement. Never infer rollback from a client error: the server may have accepted part of the request.

When `--replace` is used, App Store Connect initiates an asynchronous pre-deletion phase that empties remote galleries before new uploads attach. Do not rely on web dashboard inspection during this transient state; verify completion using authoritative `asc screenshots list` / `asc video-previews list`. For manual web audits, use Incognito mode or hard refresh (`Cmd+Shift+R`) strictly for client-side browser cache troubleshooting, recognizing that client clearing does not purge intermediary edge CDN caches.

## In-review media lock

While the app version's review submission is `WAITING_FOR_REVIEW` or
`IN_REVIEW`, App Store Connect refuses to delete or replace its screenshots and
previews. `asc video-previews upload --replace` then fails with HTTP 409 (`Can't
Delete Preview while Waiting For Review`). Read the submission state before any
replacement. Cancelling the review submission is a separate human decision outside
the upload approval: stop and report the lock instead of cancelling, retrying, or
deleting media to work around it.

## Completion report

Report the approved local plan, attempted operations, successful writes, failed or skipped operations, and fresh remote state independently. Upload completion does not authorize submitting the app version for review or changing release settings.


## Preview delivery versus video processing

The deprecated `assetDeliveryState` field can report `COMPLETE` while Apple has
not yet generated a playable video. Treat this as successful
file delivery, not proof that preview processing is complete.

After delivery, inspect the current preview resource through official ASC:

- Bind `sourceFileChecksum` to the approved local file and verify the configured
  poster-frame timecode.
- Prefer `videoDeliveryState` and `previewFrameImage` when the installed ASC CLI
  exposes them. Apple deprecated `assetDeliveryState` and `previewImage` in API
  3.7. A missing modern field is unknown, not success or failure. An empty legacy
  `previewImage` must not be treated as evidence that processing is pending.
- Processing is two-phase. `assetDeliveryState` turns `COMPLETE` as soon as the
  upload lands, while `videoDeliveryState` stays `PROCESSING` with an empty
  `videoUrl`, typically for 1–3 minutes, until Apple finishes transcoding.
  `publication normalize-asc-preview` reports `processing_state: COMPLETE` only
  when `videoDeliveryState` is `COMPLETE`, `videoUrl` is non-empty, and any
  reported `assetDeliveryState` is also `COMPLETE`; a missing `videoDeliveryState`
  yields `UNKNOWN`, and either `FAILED` state yields `FAILED`. Apple's
  `AWAITING_UPLOAD` and `UPLOAD_COMPLETE` map to `UPLOADING` and `PROCESSING`.
  Poll the same `/v1/appPreviews/{id}` resource with bounded, spaced reads
  instead of re-uploading.
- Verify the returned `videoUrl` is playable, with expected duration and valid
  video/audio streams. Report poster-image readiness separately. On newly uploaded
  localizations, `previewFrameImage.image.width` / `height` may transiently stay
  `0` immediately after `videoDeliveryState` becomes `COMPLETE`: keep the same
  preview ID and perform bounded, spaced reads before treating zero dimensions as
  a permanent poster failure or re-uploading, while never marking poster readiness
  `PASS` while dimensions remain `0`. If modern image
  state is unavailable, retain that limitation; verify the acknowledged
  poster-frame timecode and inspect that interval in the approved video instead
  of indefinitely polling the deprecated image field.
- `asc video-previews download --id <preview-id> --output <new-local-path>` can
  verify that ASC exposes a playable URL when list output is incomplete. A
  `preview has no videoUrl` response means playback readiness remains unverified;
  do not retry the upload or regenerate the approved material for that reason.

Preserve the preview ID and poll that same asset with bounded, spaced reads.
Report delivery, video processing, and poster-image readiness separately. Inspecting
the approved video interval does not prove that the remote poster image loads. Do not
close the creative release while required playback or poster readiness remains unverified.
Apple notes that preview processing can take up to 24 hours:
https://developer.apple.com/help/app-store-connect/manage-app-information/upload-app-previews-and-screenshots


Apple's field migration reference:
https://developer.apple.com/documentation/appstoreconnectapi/app-store-connect-api-3-7-release-notes


## Decode evidence when validating remote playback

A media probe's duration and a decoder's zero exit code alone do not prove full
playback: FFmpeg can finish successfully with no output frames or read only the
first HLS segment. Require decoded-frame evidence consistent with the approved
frame rate and content duration, and verify any acceptance-image file actually
exists before recording success.

If HLS decoding is incomplete, inspect the variant playlist and normal CDN byte
range responses before attributing the problem to Apple's processing. The full
variant MP4 referenced by the playlist can provide independent decode evidence.
Preserve the original URLs, playlist, download response, probe, and decode logs.
Its timestamps may have a nonzero origin; use decoded frame count/rate for content
length and normalize PTS before extracting the selected poster interval. Report
this verification method and any HLS-reader limitation without claiming that a
particular App Store client was tested.
