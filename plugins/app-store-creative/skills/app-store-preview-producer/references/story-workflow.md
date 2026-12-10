# Editable App Preview workflow

Start with a product brief, an audience and a single observable viewer benefit. Read the product README, implementation, release changes, store metadata and prior assets. Choose a task whose motion shows value. Recommend a screenshot if a static state communicates the benefit equally well. For each shot, record its starting state, interaction, visible outcome and minimum reading time. Carry stable scene and shot IDs across locales and releases.

## Record or import

~~~sh
creative preview find-takes --repo "$PROJECT"
creative preview inspect-take --repo "$PROJECT" --source takes/question.webm \
  --locale zh-Hans --target mac_16_10 --revision "$SOURCE_SHA"
creative preview check-result --repo "$PROJECT" --source takes/question.webm \
  --before-ms 28600 --start-ms 29000 --end-ms 31400 \
  --region 2395 694 102 35 --expect '已复制' --language zh-Hans
~~~

Use real app footage with authorized sample data. On macOS, list windows with `preview windows --bundle-id` and use the managed `preview record` flow after checking capture consent. Record a short trial, inspect it with `preview inspect-take --test-clip` and watch for the correct window, geometry, black frames and disclosure of private content. For mobile, record the consuming project's journey on the specified device or Simulator. The consuming project owns launch, test data and interaction scripts.

### Record a planned task

Define the visible evidence first. Route a static outcome to the screenshot workflow when motion adds no information. Give each video shot one prepared state, the interaction that changes it, and the result the viewer needs time to read. Resolve setup and data loading before capture. Include a wait or discovery step when it is part of the product experience being demonstrated.

Write a [capture specification](../../app-store-creative/runtime/assets/templates/preview-capture.example.json) for the active variant. Use the decoded pixel geometry of the intended window, a verified build identifier, and stable checkpoint IDs. List tasks in story order. Use `after` when a change to an earlier task also changes the starting state or meaning of this task. List all relevant project-relative `sourceInputs` when independently unchanged shots can carry forward across builds. With no explicit inputs, Creative uses the build identifier to decide reuse. Changes to subtitle copy and camera poses leave acquisition identity intact. A matching take still needs enough footage to satisfy the current result hold.

Use `covers` when one continuous capture serves several adjacent shared shots. Set `shot` to the first shot and give each covered ID its own ordered step. The last shot supplies the final hold. Define the shared beats before capture to make its draft eligible for a scoped Apply. Use separate tasks when a scene needs independent recapture.

For a timed draft from one continuous task, write its optional `editPlan` before recording. First reserve each required result hold. Budget the remaining running time for real, visible task actions and the context a viewer needs. Describe each cut's required footage in `coverage` and set the minimum time needed before its result in `leadMs`. Optional `contextRegions` use source-pixel rectangles to protect the controls and context through the lead into the verified result. After the checkpoint, the camera can move closer while preserving the protected result. Prepare the start state before the recorder opens. Rehearse the interaction when the timing or visibility of a control is uncertain.

```json
"editPlan": {
  "durationMs": 15000,
  "shots": [
    {"step": "range", "durationMs": 6200, "leadMs": 4200, "coverage": "Show the saved collection, then narrow the scope to it."},
    {"step": "preview", "durationMs": 6600, "leadMs": 4000, "coverage": "Choose the question and review the dates and limitations."},
    {"step": "copy", "durationMs": 2200, "leadMs": 650, "coverage": "Copy the reviewed question and keep the confirmation visible."}
  ]
}
```

Studio displays the plan before recording. `creative preview capture-plan` checks the 15–30 second budget, step order, frame grid and per-step holds. A plan uses one cut per step and needs frame cues for every step. Editorial budget changes preserve acquisition identity. Try a matching saved recording when available, then record the planned actions again if the source cannot cover the budget. During recording, keep the required result visible for its planned hold before moving on.

Set `editPlan.continuous` to `true` when the user's actions form one continuous take. The planner finds a single original source interval that can satisfy every cut's lead and result hold. It keeps the individual review beats and reports a coverage conflict when one interval cannot satisfy them all.

For a directed camera move, add `editPlan.camera` with ordered `{"atMs": 0, "center": [1280, 800], "zoom": 1}` poses. The time is in output milliseconds across the entire draft. Centers use decoded source pixels. Repeat a pose to hold the view while the user acts or reads. Start any necessary move early enough to reach the control before the action. Keep one view across neighboring beats when their controls and result fit. Creative uses the same camera clock for review and export, including a move that crosses a shot boundary. Proof regions and the planned approach regions still have to fit. Use `shots[].captionWindow` with `startMs` and `endMs` relative to its cut to place localized copy at the frame where the viewer needs it.

To let Creative direct the footage, set `editPlan` to `{"durationMs": 15000, "strategy": "evidence", "brief": "Show the saved scope, the question's limits, and its copied confirmation."}`. The Agent translates the brief into ordered task steps and identifies the real frame cues for the requested results. The plan requires those cues and the original holds. Creative chooses a continuous source window, camera timing, scale and annotations from verified action and result intervals. Use aligned input or reviewed source marks as action evidence. Local UI transitions can guide framing. Paired before and after frames and a continuous hold establish the visible result. A broad scene change needs a nearby local transition to identify its subject.

Use the same **Create review draft** button or `creative preview capture-draft` command. In Studio, expand **Frame evidence and direction** on each shot to see the movements and their footage evidence. Download the editable recipe for the source windows, checked frame intervals and annotation regions. If the requested duration would remove an observed opening action, prepare a shorter take or choose a longer cut. A wide camera remains available when a move would cut a required result.

For a task with several actions, declare ordered `steps` with an action, a visible result, a checkpoint ID, and an intermediate `holdMs`. The last step uses the task's `outcome` checkpoint and sets `holdMs` to zero. The story's hold governs how long the recorder keeps the final result. Resolve selectors, fixture state and route off-camera. In one continuous driver run, observe each result before advancing, keep the planned intermediate holds, and report the observations together at the end. Leave unrelated account data and clipboard content out of the receipt.

#### Check visible results during capture

For a stable macOS window, add `frameCues` to a step using reviewed before and after frames from the same language, window geometry and appearance. Mark a small region for each fact the viewer must see. For example, verify a selected range at the selector, check a completed preview at its date and restriction lines, and confirm a copy result at the feedback label. A step may use up to four regions, all of which must agree on the same frame.

~~~sh
creative preview frame-cue --repo "$PROJECT" --source takes/reviewed.mov \
  --region 400 120 190 60 --before-ms 260 --after-ms 920
~~~

Put the returned object in the step's `frameCues` array. Each cue records the reference hash, reference timestamps, region and two compact luminance signatures. Review the referenced frames before creating cues. Keep cues local if they represent private material. The recorder requires a matching before state and a subsequent positive match in step order. It reports the captured frame's display time and the observer's return time and publishes **Seen in recording** in Studio. CLI drivers receive a `frame-check` event. Resolve the next input target during the current hold and drive the next step after the checked frame and its planned hold. A missing cue prevents successful completion of the configured take. Review the scope and reference images or use explicit driver observations for steps with variable appearance.

Set `finishOnFrameCue: true` when every step has a visible frame cue. Send the initial action signal and wait for its acknowledgement before driving the planned interactions. The recorder starts the final hold on the last confirmed checkpoint and verifies its continuity in the normalized take before accepting it. A task that uses explicit confirmation submits the final observation after seeing the outcome.

On the same driver, report dispatches with `{"event":"step-action","session":"<session>","step":"copy","dispatchedUptimeMs":123456}` on CLI stdin. Studio accepts `action: "step-action"` with the current Studio session, `step` and `dispatchedUptimeMs` at `/api/preview-capture`. Use integer monotonic uptime from the host for the instant the driver sends the input. Keep typed or clipboard values in the consuming app. Capture reports dispatch-to-visible time and frame observation separately. Record accessibility read spans in the driver if measuring them.

Use accessibility to locate or prepare controls before the recorder starts. Use recorded frame checks to confirm predictable visual changes while the take is running. A check covers the marked pixels. A task that also changes data may require independent verification of that operation. For latency measurements, compare display timestamps with action and driver acknowledgement timestamps on a shared local clock. Keep them separate from the normalized video clock. [ScreenCaptureKit frame metadata](https://developer.apple.com/documentation/screencapturekit/scstreamframeinfo)

#### Studio and Agent drivers

Run `creative studio --repo "$PROJECT"` and open **App Previews → Capture a shot**. Load the specification, select the intended shot and find the windows of the declared application. Choose the prepared window and confirm the starting state to start the recorder. Select **Begin task**, then wait until Studio says to drive the app. If the task uses explicit confirmation, confirm the visible result and submit ordered observations for declared checkpoints. Studio links the captured take and keeps the current attempt visible across page refresh. Cancel before finalization when the prepared state or a required outcome cannot be confirmed. Restore the starting state before retrying.

An Agent with loopback HTTP access can drive the same Studio entry without a relay. Use the local server started by `creative studio`.

| Request | Payload or response |
| --- | --- |
| GET `/api/preview-capture/plan?spec=capture.json` | Compiled plan and `planId` for the saved configuration and acquisition inputs |
| POST `/api/preview-capture` | `{"action":"windows","spec":"capture.json","planId":"…"}` |
| POST `/api/preview-capture` | `{"action":"start","spec":"capture.json","planId":"…","shot":"copy","windowId":42,"ready":"selection-ready","confirm":"RECORD"}`. Optional `retake` and `retryOf`. |
| GET `/api/preview-capture` | Current `capture` or null. Wait for `phase: "ready"` and retain its `id`. |
| POST `/api/preview-capture` | `{"action":"action","session":"…"}` Wait for phase `driving` before performing the first UI action. |
| POST `/api/preview-capture` | `{"action":"result","session":"…","checkpoint":"copied-confirmation-visible","observations":[…]}` after seeing the final outcome when `finishOnFrameCue` is false. |
| POST `/api/preview-capture` | `{"action":"cancel","session":"…"}` to stop an active take before finalization. |

Use `Content-Type: application/json` for writes. Reload the plan on a conflict if configuration, footage or acquisition inputs changed. Poll through `succeeded`, `failed` or `cancelled`. Successful status returns the managed capture and evidence artifact IDs. The current session is transient and its attempt, media and receipt are retained by the project lifecycle. Consumer-specific launch, fixture reset, interaction and result checks run in the Agent's own driver. The macOS adapter acquires ownership of the target window and the shared foreground driver across projects, checks window identity and aspect ratio, then verifies a short clip before sending readiness. An unsuccessful trial ends the attempt before task actions start.

#### CLI driver

~~~sh
creative preview capture-plan --repo "$PROJECT" --spec capture.json
creative preview windows --bundle-id "$BUNDLE"
creative preview record-shot --repo "$PROJECT" --spec capture.json --shot copy \
  --window-id "$WINDOW_ID" --ready selection-ready --owner agent --confirm RECORD
~~~

Use the plan's `reuse`, `review-existing`, and `capture` decisions to choose the work. Review compatible legacy footage against the task before scheduling a new recording. Locate the control, prepare the action, and verify the exact starting checkpoint on the real UI before invoking `record-shot`. Queue deterministic consumer actions for the ready signal where available. The consumer can reset to the checkpoint to retake a later shot independently.

Run `record-shot` with an open stdin pipe. It writes progress records prefixed with `CAPTURE_EVENT ` to stderr and the final JSON to stdout. Wait for the `ready` record and use its session value in the following input messages. Send the action message and wait for the recorder's `action` progress record before driving the product. When `finishOnFrameCue` is true, wait for the recorder to confirm and hold the final visible checkpoint. Otherwise, send the result message once the expected state is visible.

~~~json
{"event":"action","session":"<ready session>"}
{"event":"result","session":"<ready session>","checkpoint":"copied-confirmation-visible","observations":[{"step":"open-preview","checkpoint":"selection-preview-visible","actionMs":0,"resultMs":420},{"step":"copy-question","checkpoint":"copied-confirmation-visible","actionMs":1120,"resultMs":1500}]}
~~~

For explicit confirmation, both entry points accept the same `observations` array for a stepped task. Timestamps are elapsed monotonic milliseconds measured by the driver from the first action. The runtime checks order, checkpoints, intermediate holds and the live time budget. Tasks without `steps` retain the single action/result message and omit `observations`. Driver observations describe runtime checks and must be reviewed against decoded media before binding.

The native recorder captures the setup and keeps recording for the configured readable hold after the result. An unexpected or missing result ends the attempt and preserves the available footage as partial evidence. The initial `attempt` progress record supplies the ID for `--retry-of`. Retry the same task after restoring its starting state. Use `--retake` when replacing otherwise reusable footage.

Use the managed recording ID to obtain a project-relative take. Review its actual decoded frames and submit an action mark plus positive result interval and region. Result timing is authored in the decoded media clock. The live session receipt records driver observations on its monotonic clock for diagnostics.

~~~sh
creative preview capture-take --repo "$PROJECT" --spec capture.json --shot copy --artifact "$CAPTURE_ID"
creative preview capture-take --repo "$PROJECT" --spec capture.json --shot copy \
  --artifact "$CAPTURE_ID" --marks copy-marks.json
~~~

~~~json
{"actionMs":500,"result":{"startMs":780,"endMs":2700,"region":[1830,630,170,53],"method":"frame-review"}}
~~~

Bind the returned `takeId` and `take` under story `takes` and the returned `shot` in the selected variant. Use `--source` and `--provenance capture` or `simulator` for footage supplied by another recorder. The same frame marks, task identity and take validation apply. Check the resulting plan before rendering a draft.

Mark the action, first visible outcome, end of the outcome and protected UI in decoded source pixels. The optional Vision check compares exact positive text in the marked region before and during the result. Review the complete interval in playback. Repeated or negated text, icon-only results and low confidence require a manual frame mark or clearer footage. Mark sensitive regions and their complete exposure intervals. Use a clean fixture when redacting the region obscures the result.

## Create a review draft from a task recording

In **App Previews → Capture a shot**, choose **Create review draft** after a take with frame cues succeeds. **Use a saved recording** accepts an earlier managed capture ID for the same specification and shot. The Agent can supply localized captions keyed by step ID using the same producer.

A take from an earlier release keeps its captured revision. The current release can reuse it when its managed acquisition fingerprint and explicit `sourceInputs` still match. Supply `--action-marks` when the take lacks reliable aligned input. Use a project-relative JSON document with `schemaVersion: 1`, `sourceSha256` and `steps`. Each step entry supplies `sourceStartMs`, `sourceEndMs` and an optional verified `region` in source pixels. In Studio, select that file under **Reviewed action marks** before creating the draft. Agents can pass the document as `actionMarks` in the `capture-draft` request. Result evidence still comes from verified frames.

~~~sh
creative preview capture-draft --repo "$PROJECT" --spec capture.json \
  --shot copy --artifact "$CAPTURE_ID" --captions captions.json --duration 15
~~~

Creative checks the capture receipt and scans the normalized recording for each ordered before/after checkpoint. It creates an editable shot for each result, holds the verified pixels for the planned minimum, then places camera keyframes and highlights around the result regions. Nearby verified controls remain in view when they provide context for the next action. With `editPlan`, ordered source trims cover the exact budget at recorded speed. Assembly reports short footage or a cut that lacks its required action context and hold. Review the described coverage in playback to confirm the footage shows the intended actions. Specs without a plan can extend the final verified source frame of a cut for additional reading time. The cut uses visible transitions as editorial anchors. Recorded input coordinates require separately aligned events.

Studio opens the draft with an App Preview player, poster, decoded timeline and timed notes. **Download editable recipe** saves the generated story, compiled plan and capture evidence IDs. The draft is scoped to the selected variant. To adopt it as a production timeline, review the recipe, then apply its story and target duration to the intended project configuration. If any required result is missing, recheck the cue regions or record sufficient footage before assembly.

## Plan and revise

Use the [story template](../../app-store-creative/runtime/assets/templates/preview-story.example.json) under `previewStory` in the saved project configuration. Replace the illustrative hashes and marks with observed values. Enable device entries in `previewVideo.targets` and bind each `<locale>/<target>`. Use the established `publishing.platforms` scope when a project covers several platforms.

~~~sh
creative preview plan --repo "$PROJECT"
creative preview draft --repo "$PROJECT" --variant zh-Hans/mac_16_10
creative preview media --repo "$PROJECT" --draft "$DRAFT_ID"
creative studio --repo "$PROJECT"
~~~

The plan maps source intervals to output intervals, detects clipping and covered controls, and chooses a final-video poster frame. Prefer pad when a centered crop removes marked UI. A timing or geometry block names the affected shot and calls for a different trim, caption position, smaller story or retake.

### Direct the viewer's attention

Watch the take at playback speed and mark each moment that changes what the viewer knows. Cut mouse travel, waits and repeated scrolling between those moments. Preserve the starting state, interaction and readable result. Use explicit trims and speed on individual shots so a long wait can be shortened without speeding through the result.

A shot's optional `camera` uses elapsed output milliseconds from the start of that shot and centers in decoded source pixels. Set the first pose at zero. Repeat a pose to hold it and add the next pose when the move should finish. Camera motion eases between poses and holds the last one. Set zoom between 1 and 2.5. The selected fit provides the base frame. Review the movement and the surrounding context at the smallest intended playback size.

~~~json
{"kind":"camera","shot":"copy","keyframes":[
  {"atMs":0,"center":[1280,800],"zoom":1},
  {"atMs":180,"center":[1280,800],"zoom":1},
  {"atMs":620,"center":[780,1370],"zoom":1.8}
]}
~~~

Fill in the keyframes from the resolved take and the visible controls. Check each protected region's time span and use a short move followed by a stable reading interval. With a camera, masks and highlights use source pixels and follow the composed picture. Select `"style":"success"` for a thin green outline around a verified result. Captions can use `"style":"compact"` and `"align":"left"` or `"align":"right"` to sit beside protected UI. Caption reading time and overlap checks also apply during moves.

### Review the edit

In Studio, open **App Previews**, select a variant and render the draft. Navigate by keyboard through the timeline, shot list, representative frames and notes. Try the small muted player. A comparison can align another draft to the same setup or result beat. Use **Choose this poster** to propose a frame. Notes persist with draft, variant, shot, source time and output time.

The Agent reads `preview review`. Convert a natural-language request into a scoped edit, state the expected impact and identify whether the existing take can support it. Examples of independent edit files follow.

~~~json
{"kind":"caption","shot":"copy","caption":"benefit","text":"预览并复制问题。","position":"top","style":"compact","align":"left"}
~~~

~~~json
{"kind":"hold","shot":"copy","holdMs":2600}
~~~

~~~json
{"kind":"poster","outputFrame":525}
~~~

Use `{"kind":"variant","value":{...}}` to replace the selected variant with explicit trims, speed, alternate takes or different overlays. Change one locale and device per proposal. If a result disappears too soon, consider a slower verified interval, a smaller story or a retake. Preserve unrelated variants.

~~~sh
creative preview propose --repo "$PROJECT" --variant zh-Hans/mac_16_10 \
  --draft "$BASE_DRAFT_ID" --recipe-sha256 "$BASE_RECIPE_SHA" \
  --edit edit.json --reason "Clarify the copied confirmation"
creative preview draft --repo "$PROJECT" --variant zh-Hans/mac_16_10 --proposal "$PROPOSAL_ID"
creative preview review --repo "$PROJECT"
creative preview accept --repo "$PROJECT" --proposal "$PROPOSAL_ID" \
  --draft "$REVIEWED_REVISION_DRAFT_ID" --reviewed-revision "$CONFIG_REVISION"
creative preview apply-plan --repo "$PROJECT" --proposal "$PROPOSAL_ID"
creative preview apply --repo "$PROJECT" --proposal "$PROPOSAL_ID" \
  --reviewed-revision "$CONFIG_REVISION" --operation-id "$APPLY_ID" --preview-digest "$APPLY_DIGEST"
~~~

Compare the proposal with its exact base draft. **Accept reviewed draft** selects the rendered revision for Studio playback. Ordinary export still reads the saved project recipe. Choose **Review application**, inspect the selected platform, locale, target and recipe changes, and confirm **Apply to project**. Shared shot additions or reordering require an explicit migration review. A compatible application changes one variant and retains a durable operation ID. Use **Review restoration** or pass `--restore-of` on both CLI application commands to restore that operation. The CLI retains the saved-story proposal behavior for existing scripts. Candidate design approval remains a separate operation.

## Produce and replay

~~~sh
creative export --repo "$PROJECT" --platform MAC_OS --with-video
creative archive verify --path "$SEALED_ARCHIVE"
creative preview replay --archive "$SEALED_ARCHIVE" --variant zh-Hans/mac_16_10 \
  --output "$LOCAL_REVIEW_DIR/replayed.mp4"
~~~

The existing lifecycle owns validation, design approval, sealing and upload authorization. ASC processing, playback and poster verification remain separate observations. The poster frame in the handoff is derived from the reviewed final time base.

Replay uses the archived FFmpeg contract and the exact raster caption layers. It reports output and poster hashes and whether they match the archive. Use the producer receipt to compare tool identities across environments.

Video reuse depends on source content, scoped layout and times, caption pixels, rasterizer, font and FFmpeg/ffprobe identities. Poster reuse depends on final video bytes and its selected frame and time. Missing or damaged derivatives in the regenerable cache are rebuilt. Retained object or archive integrity failures are surfaced by the lifecycle. Inspect a failed attempt and use `attempt recover` if its lease permits, then rerun the exact scope. A cache hit does not grant approval.

## Capture interoperability

| Capture capability | Creative implementation |
| --- | --- |
| Plan a short walk and decide if a still suffices | The Agent stores benefit, scene intent, action, setup and confirmed result. |
| Window identity, consent, trial, raw inspect | Resolve prepared tasks from the story, verify the scoped window and record through the observed result hold. Probe Capture or consumer footage against the same task. |
| Input journal, clock and pixel alignment | Normalize two verified anchors and decoded coordinates. Reject drift, uncertain timing and protected input. Preserve a manual marking path. |
| Capture screenplay metadata | `inspect-take --screenplay` reads intervals, speeds, reported events, caption intervals and cover time from a local screenplay. Supply the corresponding recording path explicitly and review reported unsupported fields. |
| Zoom, callouts, captions and redaction | Author eased camera keyframes per shot, timed source-anchored outlines, fitted caption images and opaque masks. Review imported motion and aspect ratio before translating poses into Creative shot time. |
| Cover, playback and sharing | Extract the poster from final video bytes. Keep playback and review local until the independently authorized ASC operation. |
| Workflow measurements | Use draft, attempt and derivative receipts. Pair the same brief, take, target, machine and review criterion. Record hands-on time, failures and cache reuse separately. |

Capture interchange uses local files supplied by the project. Creative records and renders through its own production workflow.

## Apple requirements

App Store Connect specifies 15–30 seconds, a maximum of 30 fps and 500 MB, plus accepted per-device dimensions and formats. Mac video is landscape 1920×1080. iPhone Duo uses the standard iPhone video frame of 886×1920 or 1920×886, so its native inner-screen ratio can require padding. Apple requires genuine app UI and accurate depiction of functionality, and recommends native-resolution UI and copy viewers can read with the audio muted. [Specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/app-preview-specifications/) · [Review Guidelines §2.3.4](https://developer.apple.com/app-store/review/guidelines/#accurate-metadata) · [Creative guidance](https://developer.apple.com/app-store/app-previews/)
