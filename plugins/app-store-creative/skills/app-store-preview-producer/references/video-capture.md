# Video Capture and Preview Contract

## Record real UI

Use ScreenCaptureKit for macOS, `xcrun simctl io <device> recordVideo` for Simulator, or a plan-approved real-device capture path. Record the actual app journey with deterministic data and geometry. Never substitute an animation or generated replica for product interaction.

Capture clean handles around each action. Avoid sensitive data, unrelated system chrome, notifications, permission prompts, cursor/tap indicators, and nondeterministic loading unless explicitly part of the storyboard.

Use the [story capture plan](story-workflow.md#record-a-planned-task) to resolve existing evidence before opening a recorder. Prepare the exact fixture externally. The native shot executor checks consent, window ownership, aspect ratio and a short test recording before handing the task to the driver. Capture and foreground input are serialized on the host across projects. The driver runs the planned task in the same fixture and the recorder holds its verified result before finalization.

## Edit and encode

Treat the reviewed project configuration and immutable run snapshot as the authority for orientation, dimensions, duration, frame rate, codec, container, audio, and localization variants. Use `ffmpeg` or the declared editor reproducibly. Decorative titles and transitions must not imply behavior the app does not provide.

Inspect the final with:

```sh
ffprobe -v error -show_streams -show_format -of json <preview-file>
```

## Acceptance snapshot

Create a contact sheet or equivalent snapshot with the first frame, each major interaction, every title card, transition boundaries, and the final frame. Include timestamps and a short continuity note. This is required because media metadata alone cannot prove visual authenticity or editorial quality.

Review complete playback and the selected poster before design approval; a contact sheet cannot prove full transition continuity or pacing. Record source-take hashes, edit/encode commands, final hash, `ffprobe` output, duration, and acceptance-snapshot path in the receipt.


## Packaged macOS recorder

Requires macOS 15+, Xcode Command Line Tools, and ffprobe. A dry run never compiles,
queries windows, requests permission, or records. `--execute` is the explicit local
capture action. Screen Recording permission must already be enabled for the host;
the recorder reports missing access without triggering a system prompt.

List windows belonging to the app, then choose an explicit window ID:

```sh
python3 <runtime-root>/scripts/record_app_window.py --bundle-id com.example.app --list-windows --execute
python3 <runtime-root>/scripts/record_app_window.py --bundle-id com.example.app --window-id 42 --output takes/workflow.mov --duration 30
python3 <runtime-root>/scripts/record_app_window.py --bundle-id com.example.app --window-id 42 --output takes/workflow.mov --duration 30 --execute
```

The default is 1920×1080, 30 fps, H.264 MOV without cursor or captured audio.
Specify `--width`, `--height`, and `--fps` as needed. Variable source frame timing
is normalized during preview production. The recorder prints `RECORDING_STARTED`;
the caller then performs the app-specific journey using its approved UI tools.
It rechecks window ownership and never falls back to the desktop or another app.
It never launches or quits an application. Existing outputs and receipts are
preserved. On failure no success receipt is written; retain partial takes for
diagnosis and retry with a new filename. The receipt binds
window selection, recorder source hash, media probe, and output hash.

### Concurrency and Non-Interactive Drivers

- **Do not run `screencapture` while ScreenCaptureKit recording is active**: macOS renders a purple ScreenCaptureKit indicator pill in the menu bar and active window chrome while recording, which gets baked into concurrent static screenshots. Execute static screenshot capture and video recording sequentially.
- **Pass `-nostdin` to `ffmpeg` in non-interactive drivers**: when invoking `ffmpeg` from Swift capture drivers, UI-test runners, or background commands attached to a tty, pass `-nostdin` (or bind stdin to `/dev/null`) so `ffmpeg` does not suspend on tty input (`SIGTTIN`).

## Source timeline and production receipt

Example contract (paths are relative to this JSON file):

```json
{
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "duration": 15,
  "segments": [
    {"path": "takes/workflow.mov", "start": 3, "duration": 5, "has_audio": false},
    {"path": "takes/workflow.mov", "start": 18, "duration": 10, "has_audio": false}
  ]
}
```

```sh
python3 <runtime-root>/scripts/produce_app_preview.py --contract timeline.json --output preview.mp4
python3 <runtime-root>/scripts/produce_app_preview.py --contract timeline.json --output preview.mp4 --execute
```

Omitted `start` retains the existing zero-start behavior. Segment durations must
sum to the declared duration (including any end card). Execution probes sources,
rejects intervals beyond source duration and unavailable audio streams, and checks
for `drawtext` support before encoding text overlays. Image overlays remain an
alternative when that filter is unavailable. Files are never overwritten.

Execution creates `preview.receipt.json` and `preview.acceptance.png` alongside
the video; `--receipt` and `--snapshot` override their paths. The receipt binds
source and decorative-image hashes, timeline, encode command, output hash and
probe, and contact-sheet hash. Source changes during encoding prevent successful
publication. The six-frame contact sheet assists review; inspect action boundaries
and the final frame separately when the storyboard needs finer coverage.

For managed export, set `previewVideo.source` to this produced video and keep
its production receipt with the project evidence. `export --with-video` then
performs the existing store-format export. App-specific actions, demonstration
data, copy, and locale selection remain in the consuming project. Creating an ASC
version, uploading, and remote auditing remain the official ASC plugin's work.
After upload, Apple transcodes in a second phase: `videoUrl` stays empty and
`videoDeliveryState` stays `PROCESSING` even though `assetDeliveryState` already
reports `COMPLETE`. This typically lasts 1–3 minutes, but Apple documents that
processing can take up to 24 hours, so a longer delay is not a failed upload.
Poll `/v1/appPreviews/{id}` with bounded, spaced reads rather than re-uploading
or regenerating the video.

### Native take and normalized recording

The recorder preserves `<output-stem>.native.mov` as the unmodified
ScreenCaptureKit take. ScreenCaptureKit's minimum frame interval is a cadence
limit, not a constant-frame-rate guarantee. The executor validates native scope,
codec, dimensions, bounded duration and positive cadence before using identified
FFmpeg to produce the requested constant-frame-rate output. It never pads a
truncated acquisition to simulate success.

The receipt binds both file hashes, native and normalized probes, normalization
command and tool identities. Managed recording registers the native take as a
capture dependency of the portable recording receipt; the normalized capture
retains that receipt. Failed native or normalization output remains a partial
artifact. Existing native files, normalized outputs and receipts are never
replaced. Allocate a new attempt for retry.

Native acquisition may retain up to ten seconds beyond the requested interval;
this bounded tail is preserved in the native take and removed during
normalization. A take shorter than the requested duration beyond the existing
rounding tolerance is rejected. The normalized output retains the strict
requested-duration and frame-rate gates. Native timing tolerance is not a
successful-output tolerance and does not imply the app interaction was reviewed.
