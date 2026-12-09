---
name: app-store-creative
description: Orchestrate an evidence-gated App Store screenshot and App Preview release from planning through real-UI capture, Figma composition, video production, validation, two explicit approvals, immutable sealing, ASC handoff, and remote audit. Use for campaign-specific custom product pages (CPP), a complete creative release, resuming a run, coordinating specialist agents, or determining whether App Store media is ready to upload. Supports App Store featuring nominations. Plan and measure iOS In-App Events.
metadata:
  feedback_target: https://github.com/RbBtSn0w/app-store-creative
---

# App Store Creative

Coordinate specialists through the repository plan. Keep product pixels real, artifacts traceable, and App Store Connect writes human-approved.

## Preflight

Resolve `<runtime-root>` as `<plugin-root>/skills/app-store-creative/runtime` from this skill's installed path. Runtime resources live inside the declared main skill payload so ADG installs them. Use Python 3.11 or newer (prefer the Homebrew interpreter on macOS). Before relying on a command, inspect its current interface:

```sh
python3 <runtime-root>/scripts/app_store_creative.py --help
python3 <runtime-root>/scripts/app_store_creative.py storage inspect --repo <repo>
```

Inspect the consuming project through the installed managed CLI before starting. Validate the complete package, including scripts, schemas, templates, and Studio files. Missing payloads indicate an incomplete distribution; report the installation defect. Do not infer readiness from skills alone.

Require the official Figma and ASC plugins for their respective external systems. Do not recreate their connectors, authentication, or API schemas locally.

## Managed Artifact Workflow

Read [lifecycle-contract.md](references/lifecycle-contract.md) before producing or resuming materials. CLI, Studio, and agents use the same immutable run, attempt, artifact, candidate, approval, delivery, publication, and observation records.

1. Declare `creative.config.json`, including the stable project identity and storage roots. Inspect `storage inspect` and `storage git-policy`; do not silently edit Git rules or use arbitrary output directories.
2. Import real UI sources with `input import`, or register producer inputs and outputs against an active leased attempt. Keep app-specific journeys in the consuming project. Use the packaged [Preview Producer](../app-store-preview-producer/SKILL.md) for capture and timeline execution; register its media and evidence through the lifecycle core.
3. Use Studio or `export --repo <repo>` (`--with-video` when required; the CLI refuses to export without it while `previewVideo` is enabled for the selected locales). Managed export records independent attempts, provenance, candidates, and validation. Retain failure reasons and partial artifacts; never reuse an earlier successful result as proof of the current attempt.
4. Validate the exact candidate. Obtain explicit human design approval, record its authorization reference, and seal an immutable delivery. An agent may not invent approval evidence.
5. Review the proposed Git rules and archive changes. Stage, commit, push, or create a PR only with user authorization. Verify retrieval from the intended commit and configured remote when remote availability is required.
6. Create a publication plan for explicit ASC app/version/platform IDs. Obtain a separate upload approval bound to this exact plan. Export the managed handoff for the official ASC plugin.
7. Use `publication normalize-asc-preview` for official ASC Preview list responses with an independently resolved executor scope. Record bound executor observations and inspect `publication status`. Upload, processing, playback, and poster readiness are separate gates; missing, stale, or contradictory evidence must not become success.
8. Read `storage artifact-policy` before maintenance and `storage media-budget` for retained payload estimates (optionally `--candidate-id`). Unknown archives or remote usage must remain unknown. Use `inventory`, retirement, and planned maintenance for retention. Moving configured roots requires `storage plan-relocate`, preparation, and explicit switching; never reinterpret old records or delete a whole custom directory.

```sh
python3 <runtime-root>/scripts/app_store_creative.py storage inspect --repo <repo>
python3 <runtime-root>/scripts/app_store_creative.py export --repo <repo>
python3 <runtime-root>/scripts/app_store_creative.py candidate validate --repo <repo> --id <candidate-id>
python3 <runtime-root>/scripts/app_store_creative.py inventory --repo <repo>
python3 <runtime-root>/scripts/app_store_creative.py history verify --repo <repo>
python3 <runtime-root>/scripts/app_store_creative.py candidate review --repo <repo> --id <candidate-id>
python3 <runtime-root>/scripts/app_store_creative.py publication list --repo <repo>
```

Use candidate/delivery/publication commands as the only validation and publication workflow. Standalone `verify`/`publish` and legacy task commands are removed. Existing unmanaged files are preserved but are not accepted as lifecycle authority.

Never upload from CI or submit a version for review. The official ASC plugin performs external execution and fresh remote reads; Creative prepares, binds, and evaluates evidence. Report completed gates and remaining gaps separately.


## Release input review

For video, define the visible result of each task and share one story across
language and device bindings. Check the capture plan for reusable takes, route
static results to screenshots, and prepare the actual app state before opening a
recorder. The [story workflow](../app-store-preview-producer/references/story-workflow.md)
covers task-led acquisition, decoded frame evidence, and local draft review.

Before producing a release candidate for approval, enable `studio.requireExportEvidence` in the reviewed project configuration. Use the strict input and rendering evidence checks for every target and locale. A permissive exploratory export does not establish that localized capture assignments or rendering evidence have been reviewed.

For nondefault locales, assign real localized captures or record an explicit reviewed `inheritDefault` decision. Do not mark UI localization complete from translated headlines. Never reuse already composed store images as raw captures. If required inputs are unavailable, report the exact blocked locale/scene and retain exploratory attempts separately from approved delivery revisions.


## Product Page Optimization (PPO) & A/B Experiment Workflow

For a measured iOS screenshot test, follow the [App Analytics snapshot and reproduction workflow](references/ppo-assessment.md). It covers policy, card order, binding, assessment and scoped production.

App Store Creative supports native Product Page Optimization (PPO) experiments defined declaratively inside `creative.config.json` under `experiments`:

```json
{
  "experiments": {
    "visual_style_cro": {
      "name": "3D Visual Style CRO",
      "trafficProportion": 50,
      "hypothesis": "Titanium cold gray drives higher enterprise conversion than Aurora purple.",
      "platform": "MAC_OS",
      "treatments": {
        "quartz_titanium": {
          "name": "Treatment-Quartz-Titanium",
          "theme": { "background": { "colors": ["#0B0E14", "#1B202B", "#2F3747"], "angle": 160 } },
          "cardOverrides": { "01-history": { "deviceOffset": { "rotateX": 4 } } }
        }
      }
    }
  }
}
```

### CLI Subcommands
```sh
# 1. List defined experiments
python3 <runtime-root>/scripts/app_store_creative.py ppo --repo <repo> list

# 2. Plan and inspect derived treatment configurations & platform readiness
python3 <runtime-root>/scripts/app_store_creative.py ppo --repo <repo> plan --experiment <id>

# 3. Compile ppo-handoff.json with exact asc execution sequence
python3 <runtime-root>/scripts/app_store_creative.py ppo --repo <repo> handoff --experiment <id> \
  --baseline-delivery <baseline_del_id> \
  --treatment-delivery <treatment_id>:<treatment_del_id> \
  --output .creative/ppo-handoff.json
```

### Platform Availability Constraints
- **macOS**: Apple App Store Connect API v1 (`POST /v1/appStoreVersionExperiments`) is unsupported on macOS (`App Store Version Platform is not supported`). Only v2 standalone experiments (`POST /v2/appStoreVersionExperiments`) on live `READY_FOR_DISTRIBUTION` apps are supported, requiring no active in-flight edit drafts in `PREPARE_FOR_SUBMISSION`.
- **iOS**: Both v1 (version-bound in `PREPARE_FOR_SUBMISSION`) and v2 (standalone live) are supported.


## Zero-Server Companion & Review Lifecycle (Issue #30)

For agent-driven critique and headless visual verification, avoid launching long-running `studio_server` daemons that risk process orphaning and port conflicts. Instead, use the air-gapped Zero-Server Companion:

```sh
# Generate self-contained, offline HTML companion
python3 <runtime-root>/scripts/app_store_creative.py companion --repo <repo> \
  --output .creative/companion/index.html \
  --target mac_16_10 --locale en-US
```

### Variant Delta Isolation & Copy Fallback Chain
- **Delta Isolation**: Target-scoped pose directives in `apply-critique` only store modified keys in variant `deviceOffset`, preserving card-level baselines for unmentioned coordinates (e.g. applying `rotateX: 4` does not zero out baseline `x`, `y`, or `scale`).
- **Three-Tier Fallback Chain**: Studio and Companion data resolution (`resolveCard`) evaluates copy in strict priority: `localized ?? variant ?? card`. Setting a variant headline for the default locale will not be shadowed by the base card headline.


## 3D Spatial Canvas & High-DPI Export Invariants (Issue #32)

Headless Chromium exports render multi-layer 3D CSS compositions (`perspective`, `rotateX`, `rotateY`) at physical native resolutions. The rendering engine and CLI enforce two architectural invariants:

### 1. Process-Level Device Scale Factor
- Headless Chromium must be launched with `--force-device-scale-factor=<scale>` matching the exact target entry registered in `TARGET_BASE_SCALING` / `TARGET_SPECS` (e.g., 3.0x for iPhones, Google Play phones, and 7" tablets; 4.0x for iPads, Macs, and 10" tablets; 2.0x for Apple Watch and Feature Graphics).
- CDP `Emulation.setDeviceMetricsOverride` only scales the DOM viewport and 2D vector elements; Chromium's hardware compositor (`cc::PictureLayerImpl`) downsamples 3D transformed CSS layers to 1.0x raster tiles unless `--force-device-scale-factor` is passed at the process level.

### 2. Metal Hardware Acceleration on macOS
- Never pass `--disable-gpu` on macOS. Preserving Metal hardware acceleration completes card exports in ~1.8s, whereas SwiftShader CPU software rasterization takes >6s per card and triggers export timeouts.
- Mathematical dimension exactness: $\text{round}(\text{base\_w} \times \text{scale}) == \text{phys\_w}$ and $\text{round}(\text{base\_h} \times \text{scale}) == \text{phys\_h}$. Never use fractional base dimensions that cause 1-pixel rounding drift.


## Custom product pages

When the user wants an App Store page for a specific audience, tutorial, search intent or ad, follow [the CPP workflow and input contracts](references/custom-product-pages.md). Compare the default page and existing CPPs, trace each claim to released behavior, and show the proposed page before preparing a Publisher handoff. Route randomized default-page experiments to PPO.

## Featuring nominations

When asked to pitch an app launch, update, or new content for editorial featuring, use the [nomination workflow](references/featuring-nominations.md). Start with a reviewable local brief. Show the exact Apple fields, missing information, and supporting material before handing a specific save or submit request to Publisher.

For a timed iOS experience use the [In-App Events workflow](references/in-app-events.md) to plan the candidate, validate its assets and destinations, hand off the reviewed package, then assess product participation.

## Multi-Platform, Landscape iOS/iPad, iPhone Duo, & App Clip Support (Issue #76)

- **Multi-platform single config (`publishing.platforms`)**: Declare `publishing.platforms.IOS` and `publishing.platforms.MAC_OS` (each with `version`, `versionId`, `uploadMethod`, and optional `targets` subset) in one `creative.config.json`. Scope runs and companions with `--platform IOS` or `--platform MAC_OS`:
  ```sh
  python3 <runtime-root>/scripts/app_store_creative.py export --repo <repo> --platform IOS --with-video
  python3 <runtime-root>/scripts/app_store_creative.py export --repo <repo> --platform MAC_OS --with-video
  ```
- **Landscape iPhone/iPad & App Clip targets**: Supported targets include `iphone_6_9_landscape` (2868x1320 @ 3x), `iphone_6_7_landscape` (2796x1290 @ 3x), `iphone_6_5_landscape` (2688x1242 @ 3x), `iphone_5_5_landscape` (2208x1242 @ 3x), `ipad_13_landscape` (2752x2064 @ 4x), `ipad_12_9_landscape` (2732x2048 @ 4x), and `app_clip_header` (1800x1200, 3:2, RGB without alpha) with `landscape_hero`, `landscape_left`, `landscape_right`, and `app_clip_banner` layouts.
- **iPhone Duo (mandatory from April 2027 for iOS 27.1+ SDK builds)**: All 4 official `APP_IPHONE_DUO` sizes are supported at exact 3.0x scaling: `iphone_duo_outer` (1398x2034), `iphone_duo_outer_landscape` (2034x1398), `iphone_duo_inner` (2007x2853), and `iphone_duo_inner_landscape` (2853x2007). Outer and inner targets share the `IPHONE_DUO` slot (max 10 screenshots per locale).
- **Per-target App Preview matrix**: Configure `previewVideo.targets.<target>` (or `localizations.<locale>.previewVideo.targets.<target>`) to emit `{locale}/{target}/preview/app_preview.mp4` using official Apple preview dimensions per device family.

## iOS Header & Search Results Creative Assets (iOS-Only)

App Store Connect supports dedicated `CREATIVE_ASSETS` placements (`PRODUCT_PAGE_HEADER_ASSET` and `APP_STORE_SEARCH_RESULTS_ASSET`) exclusively for iOS (`DEFAULT_PROFILE`, `maxCount=1` per placement per localization):

- **Targets**:
  - `ios_product_page_header`: `3840x1646` (21:9, `1920x823 @ 2x`), Art Safe Area `(x:1097, y:493, w:1646, h:661)`. Supports opaque PNG or 5–30s 30/60fps muted/optional-audio H.264 MP4.
  - `ios_search_results`: `3840x2560` default (3:2, `960x640 @ 4x`; validator accepts `1920x1280`–`3840x2560`), Art Safe Area `(x:836, y:765, w:2168, h:1030)`. Supports opaque PNG/JPG or 5–30s 30/60fps permanently-muted H.264 MP4.
  - `ios_header_search_universal`: `5244x2950` (16:9, `2622x1475 @ 2x`), Art Safe Area `(x:1921, y:660, w:1402, h:962)`. Static opaque PNG only (populates both placements; cannot be combined with dedicated header/search targets).
- **Explicit Single-Card Binding**: Cards targeting Header/Search placements MUST declare `card.targets` explicitly (`maxCount=1` per target); unscoped screenshot deck cards never spill over into Header/Search targets.
- **Compliance Pre-Check**: Header and Search copy is automatically linted in Studio and `validator.py` against prohibited pricing/discounts, external URLs, competing platform names, and unverified store ranking claims (4+ age suitability).
