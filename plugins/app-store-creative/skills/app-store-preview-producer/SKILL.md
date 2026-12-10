---
name: app-store-preview-producer
description: Produce App Store Preview videos from deterministic recordings of real app UI, with optional titles, transitions, audio treatment, and standards-compliant encoding. Use when a creative plan requires preview capture, editing, localization, transcoding, poster-frame review, or repair of timing, codec, dimension, or UI-authenticity defects.
metadata:
  feedback_target: https://github.com/RbBtSn0w/app-store-creative
---

# App Store Preview Producer

Resolve `<runtime-root>` as `<plugin-root>/skills/app-store-creative/runtime`.
All executable and template resources ship with the main orchestration skill.


Build previews around recordings of the real running app. Decorative titles and transitions may be designed; product interaction pixels may not be mocked or regenerated.

For a video made in only one language, set `previewVideo.locales` to that
nonempty subset of project locales. The ASC handoff uses this exact scope;
omitting it selects the declared project locales.

## Managed Lifecycle Binding

Read the [managed specialist contract](../app-store-creative/references/specialist-lifecycle.md) and apply it to new work. Use leased attempts and registered input/output artifacts; preserve partial failures and their reasons. A producer receipt or file does not grant approval, seal a delivery, or prove remote readiness. Standalone capture/encoding executors still require this explicit registration adapter.

## Managed Window Recording

Resolve the real bundle and window ID using the consuming project's instructions. Recording requires explicit context and existing screen-recording consent; do not launch, quit, or drive an app as part of this executor. Native recording-start signals are forwarded to stderr while the final managed JSON remains on stdout.

```sh
python3 <runtime-root>/scripts/app_store_creative.py preview record --repo <repo> --run-id <run-id> --bundle-id <approved-bundle-id> --window-id <window-id> --duration 30 --logical-path sources/take.mov --owner <agent> --confirm RECORD
```

The adapter registers the take and portable recording evidence, with partial failure preservation. Real window/permission/cross-process behavior still requires product-level evidence; adapter fixtures do not prove real UI capture.

## Managed Timeline Execution

For outcome-led cuts and reviewable revisions, follow the
[editable story workflow](references/story-workflow.md). Define the task and
its visible outcome, then run `preview capture-plan` before opening the recorder.
Prepare the product off-camera and run the task through **App Previews → Capture a shot**
in Studio or `preview record-shot` in the CLI. Drive the app with one live driver from
recorder readiness through the visible result. Verify the decoded result through `preview capture-take`
and bind the reviewed take to the story. Use
`preview plan`, `draft`, `review`, and `propose` to work with the same
contracts as Studio. Existing execution timelines continue through
`preview produce`.

Use short, focused cuts to remove cursor travel and waits. Set shot camera
keyframes from visible UI, then hold the framing for the action and result.
Review captions, highlights and every protected region in the muted player.

Use the managed adapter for timeline encoding after obtaining real source takes. It snapshots source files, registers the portable timeline and artifact dependencies, holds an attempt lease, and records partial failures. The selected preview carries portable encoding-receipt and acceptance-frame dependencies; unresolved absolute paths in receipt data are rejected. Receipt references use sealed-package paths under `recipe/inputs`; replay the portable timeline into a separate output directory, never over an immutable delivery. This does not record the app UI or select/approve a candidate automatically.

```sh
python3 <runtime-root>/scripts/app_store_creative.py preview produce --repo <repo> --run-id <run-id> --contract <timeline.json> --logical-path preview/app_preview.mp4 --owner <agent> --confirm EXECUTE
```

## Produce

1. Read the plan and [video-capture.md](references/video-capture.md), then start a managed preview attempt.
2. For macOS, use the packaged `record_app_window.py` executor described in [video-capture.md](references/video-capture.md); it never launches, quits, or drives the app. Record deterministic journeys with the platform-native path named by the plan: ScreenCaptureKit for macOS, `simctl` for Simulator, or another explicitly approved real-device method.
3. Keep cursor, taps, notifications, permission prompts, and sensitive data out unless the storyboard requires them.
4. Use `produce_app_preview.py` with segment `start` and `duration` to select intervals from real takes. It resolves paths relative to the contract and emits a receipt and contact sheet. Edit with `ffmpeg` or the repository-declared tool. Preserve action continuity and truthful feature behavior.
5. Encode to the plan's dimensions, orientation, frame rate, duration, codec, audio, and color constraints.
6. Export the final preview plus an acceptance snapshot containing representative frames and timing notes. Review complete playback and the selected poster; representative frames alone do not establish continuity or pacing.
7. Record source takes, commands, hashes, media probe output, and acceptance-snapshot path in a registered evidence artifact; terminate the attempt.

```sh
python3 <runtime-root>/scripts/produce_app_preview.py --contract <contract-file> --output <preview-file>
```

Run without `--execute` to inspect the derived media command. Add `--execute` only after reviewing the contract and command.

### Audio Engineering & 3-Tier Neural TTS

Preview voiceover commentary and background audio must comply with [audio-standards.md](references/audio-standards.md):
- **3-Tier Hierarchy**: Tier 1 Cloud Neural TTS (Azure/Edge-TTS) -> Tier 2 macOS Native Enhanced Voice (`macos_speech_synthesizer.swift`) -> Tier 3 Silent Fallback (requires explicit `allowSilentAudio: true`).
- **Speech Rate Ceiling**: Keep TTS speed at or below `+15%` (edge-tts `--rate=+15%`, `macos_speech_synthesizer.swift --rate 1.15`, which clamps higher values). Faster speech truncates short technical words; shorten the script instead.
- **Background Music Order**: On macOS, build the soundtrack from installed Apple Loops first with `app_store_creative.py bgm scan` → `bgm recommend` → `bgm compose --managed`. Use `synthesize_ambient_bgm.py` only when no usable loops exist. Without numpy it writes a basic sine-chord placeholder and warns on stderr; review that output by ear and do not ship it as release music by default.
- **Ducking Mix**: Background music must duck by `-12 dB` under narration with smooth 150ms/400ms envelopes.
- **Loudness Compliance**: Final preview audio tracks must target `-14 LUFS` to `-16 LUFS` integrated loudness and pass the anti-silence gate (`mean_volume >= -80 dB`).
- **Packaged Audio Utilities**:
  - `synthesize_ambient_bgm.py`: Fallback algorithmic ambient BGM generator when Apple Loops are unavailable (numpy for full synthesis, scipy for the 1.2kHz-3.5kHz speech notch filter):
    ```sh
    python3 <runtime-root>/scripts/synthesize_ambient_bgm.py --duration 24.0 --output .creative/.cache/bgm.wav
    ```
  - `audio_ducking_mixer.py`: Sidechain audio ducking mixer with smooth lookahead envelope and automatic loudness normalization:
    ```sh
    python3 <runtime-root>/scripts/audio_ducking_mixer.py --bgm bgm.wav --voice voice.wav -o master.wav --ducking-db -12.0 --target-lufs -16.0
    ```
- **Reference Blueprints**:
  - [swiftui-scene-compositor-template.swift](references/swiftui-scene-compositor-template.swift): 1920x1080 scene layout with glass subtitle HUD and presenter card.
  - [build-preview-pipeline.sh](references/build-preview-pipeline.sh): End-to-end assembly script connecting scene frames, audio, and FFmpeg muxing.

For changed story, interaction, pacing, or locale, use the [iteration contract](../app-store-creative/references/iteration-contract.md) to isolate affected real UI segments. Register current source takes, final intervals, output hashes, and producer evidence against a new managed attempt. Do not upload or request either approval from this skill.

### Registered timeline inputs

A timeline segment, overlay, or end card may declare `artifact_id` instead of
`path`. Use the capture artifact ID returned by managed recording to preserve
its recording receipt in the preview dependency closure. The artifact must be
a verified, non-partial capture from a succeeded attempt. Declaring both fields
is an error. Managed production snapshots the referenced bytes into leased
inputs and writes a portable path-based recipe for independent archive replay.

### Managed poster frame

Use `preview poster --run-id <run-id> --preview-id <preview-artifact-id>
--timestamp <seconds> --owner <owner> --confirm EXTRACT` to extract a PNG from
an already completed preview. The shared lifecycle verifies source bytes,
records the selected time and source hash, and retains partial output on failure.
Select the returned poster artifact alongside its preview in the release
candidate. Local extraction does not grant visual approval or confirm the
remote App Store poster frame; those remain separate gates.

Set `previewVideo.posterRequired` to `true` when the release matrix requires a
poster. Candidate validation then rejects an omitted poster, as well as a poster
bound to a different preview. The default is `false` when this optional requirement is not declared;
any selected poster still requires the exact preview dependency binding.

For a failed, cancelled, or interrupted poster attempt, use `--retry-of
<attempt-id>` when retrying within the same run. Studio's poster endpoint accepts
`retry_of` with the same rules. Successful or active attempts cannot be declared
as a retry source; previous partial artifacts remain immutable evidence.

### Official App Preview Dimensions by Target Family (Issue #76)

Use `previewVideo.targets.<target>` (emitting `{locale}/{target}/preview/app_preview.mp4`) when shipping multiple device families or orientations from one project. Verified live Apple `asc asset-library specs` dimensions (0–3 optional previews per placement group, `15–30s` required by Apple App Preview specs and `validator.py` — note `asc asset-library specs` reports a raw container range of `PT5S`–`PT30S`, which does not make <15s previews valid for submission — `23–30 fps`, Stereo AAC audio required, ≤500 MB):
- **iPhone 6.9" / 6.7" / 6.5" (`IPHONE_DYNAMIC_ISLAND_LARGE_PROFILE` etc.) & iPhone Duo (`IPHONE_DUO_PROFILE`)**: `886x1920` (portrait, `6:13`) or `1920x886` (landscape, `13:6`)
- **iPhone 5.5"**: `1080x1920` (portrait, `9:16`) or `1920x1080` (landscape, `16:9`)
- **iPad 13" / 12.9" / 11"**: `1200x1600` (portrait, `3:4`) or `1600x1200` (landscape, `4:3`)
- **macOS (`MAC_PROFILE`)**: `1920x1080` (landscape, `16:9`)

> **Apple App Review & Duo Video Best Practices**:
> - Keep App Previews to full-screen on-device app UI footage without letterboxing, black fade-dip holes between cuts, or non-UI corner stickers obscuring live app controls.
> - Because `IPHONE_DUO_PROFILE` shares the exact same `1920x886` / `886x1920` video spec as standard Face ID / Dynamic Island iPhones, do **not** letterbox a 5.4" outer screen recording (`1398x2034`) into `886x1920`. Reuse the full-bleed iPhone preview video for `IPHONE_DUO_PROFILE` in Asset Library or omit a separate Duo preview.
