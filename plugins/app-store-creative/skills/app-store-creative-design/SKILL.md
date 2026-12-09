---
name: app-store-creative-design
description: Compose and localize App Store screenshot frames in Figma using real captured product UI, release copy, and repository-defined dimensions and scene order. Use when creating or updating editable screenshot layouts, themes, safe areas, localized typography, product framing, or design-review exports for an App Store creative run.
metadata:
  feedback_target: https://github.com/RbBtSn0w/app-store-creative
---

# App Store Creative Design

Resolve `<runtime-root>` as `<plugin-root>/skills/app-store-creative/runtime`.
All executable and template resources ship with the main orchestration skill.


When the task uses Figma, use the official Figma plugin as the editable design system. Before any Figma operation, load its mandatory `figma-use` skill; load its generation skill when creating or materially restructuring designs. Never copy Figma connector code or authentication into this plugin.

## Managed Lifecycle Binding

Read the [managed specialist contract](../app-store-creative/references/specialist-lifecycle.md) and apply it to new work. Use leased attempts and registered input/output artifacts; preserve partial failures and their reasons. A producer receipt or file does not grant approval, seal a delivery, or prove remote readiness. Standalone capture/encoding executors still require this explicit registration adapter.

## Configuration-Driven Design Workflow

Review App Preview framing against the actual video frame, the marked result
region and small muted playback. Use the
[editable story workflow](../app-store-preview-producer/references/story-workflow.md)
to propose scoped copy and framing changes before rendering or approving a release.

Screenshot creative composition is declared directly in `creative.config.json` and previewed live in Localhost Studio (`localhost:3100`).

### 1. The 5-Slide Role Arc

Screenshots are advertisements, not documentation. Each slide must sell one clear user outcome:

1. **Slide 1 (Hero)**: The primary emotional hook or core transformation ("Build Habits That Actually Stick").
2. **Slide 2 (Mechanism / Core Feature)**: The primary daily workflow or delight moment ("Track Daily Progress in One Tap").
3. **Slide 3 (Depth / Proof / Analytics)**: Visual evidence of long-term value ("Insights at a Glance").
4. **Slide 4 (Ecosystem / Integration)**: Platform superpowers ("Right on Your Lock Screen", Widgets, Mac/Watch sync).
5. **Slide 5 (Call to Action / Trust)**: Social proof, privacy commitment, or frictionless onboarding.

Connected backgrounds share a full-deck gradient and decoration coordinate space.
Each export is a slice of that background. Headlines and product captures remain
inside their own card; cross-card product or text placement is not supported.
A card with `customBackground` uses its own independent background.
Solid presets remain solid without ambient colored glows.

For Mac captures, select `mac_native_hero` for a centered window under the
headline, or `mac_native_left` / `mac_native_right` for copy on the left/right.
These layouts preserve the captured window's proportions without adding an
artificial display bezel. Use side layouts for narrow floating panels and
alternate composition across the deck. Other layouts keep their existing frames.

### 1a. Mobile, Tablet, Duo, & App Clip Framing Integrity
- For iOS, iPadOS, and iPhone Duo captures, preserve full screenshot integrity: place captures with `object-contain` inside a two-layer bezel (outer metallic chassis + opaque black inner display bezel) so light-mode screens stay sharply separated from titanium/light frames and system status bars remain completely legible.
- Never render synthetic Dynamic Island, notch, status-bar, or home-indicator overlays on top of real simulator or device screenshots.
- For `app_clip_header` (`1800x1200`), render at an exact `3:2` aspect ratio with zero cropping and no device bezel.

### 1b. iOS Header (`21:9`) & Search Results (`3:2`) Safe-Area Composition
- **Product Page Header (`ios_product_page_header`, `3840x1646`)**: Wide brand billboard above app name and screenshots. Use `header_billboard` layout and keep all key copy, faces/characters, and UI focal points strictly inside the central Art Safe Area (`x:1097–2743, y:493–1154`, `1646x661 px`) so nothing clips across portrait, landscape, or iPad viewports.
- **Search Results (`ios_search_results`, `3840x2560`, 3:2)**: Thumb-stopper card in App Store search feeds. Use `search_showcase` layout and keep core proposition and primary UI inside `x:836–3004, y:765–1795` (`2168x1030 px`), assuming muted looping playback when video is enabled.
- **Universal (`ios_header_search_universal`, `5244x2950`, 16:9 PNG only)**: Keep all focal content inside the tight central `1402x962 px` box (`x:1921–3323, y:660–1622`) with rich atmospheric background extending to the edges.
- Render creative showcase captures borderless with `object-contain` and zero alpha channel; avoid prices, discounts, URLs, or competitor logos.

### 2. 3D Perspective, Spatial Dynamics, and Layout Rhythms

Never output flat, zero-offset default cards when generating or recommending creative
configurations. Screen advertisements require deliberate physical depth, focal hierarchy,
and spatial dynamic tension.

Use `deviceOffset` alongside `layout` to establish cohesive 3D perspective across the deck:

| Parameter | Recommended Range | Purpose & Visual Role |
| :--- | :--- | :--- |
| `scale` | `1.0` ~ `1.08` | Focal scale (`1.0` grounded baseline up to `1.08` hero punch). |
| `rotate` | `-3` ~ `+3` | Dynamic tilt in degrees: breaks rigid orthogonal grid, introduces kinetic feel. |
| `rotateX` | `4` ~ `12` | Pitch angle in degrees: gives desktop/tabletop display perspective. |
| `rotateY` | `-8` ~ `+8` | Yaw angle in degrees: directs viewer gaze towards or away from marketing copy. |
| `x` / `y` | `-30` ~ `+50` | Center-of-mass balancing: accommodates long headlines or bleed. |

#### Recommended 5-Slide 3D Spatial Arc (Production Standard):
1. **Slide 1 (Hero)**: `mac_native_hero` + `scale: 1.01`, `rotateX: 4`, `y: 14` (Bold, centered, eye-level anchor with safe copy clearance).
2. **Slide 2 (Core Action)**: `mac_native_left` + `scale: 1.02`, `rotate: -2`, `rotateY: 8` (Inward yaw towards copy).
3. **Slide 3 (Depth / Proof)**: `mac_native_right` + `scale: 1.02`, `rotate: 2`, `rotateY: -8` (Counter-angle balance).
4. **Slide 4 (Superpower / Grid)**: `mac_native_hero` + `scale: 1.01`, `y: 12` (Balanced feature showcase with headline clearance).
5. **Slide 5 (Trust / Base)**: `mac_native_hero` + `scale: 1.0`, `rotateX: 6`, `y: 15` (Solid, grounded foundation).

> **macOS Hero Overlap Guard:** With standard two-line headlines/subheadlines on `mac_native_hero`, `scale >= 1.04` or negative `y` offsets (such as `y: -10`) frequently collide with the copy region and trigger Chromium's overlap check (`Copy overlaps the device; shorten the copy or select another layout`). Keep `mac_native_hero` around `scale: 1.00`–`1.02` with `y: 10`–`16`, or switch to `mac_native_left` / `mac_native_right`.

#### Background Flow & Ambient Lighting:
- Configure `theme.background.angle` (`145°` ~ `160°`) with `connectedTrack: true` so the gradient light sweeps continuously from the top-left of Slide 1 to the bottom-right of Slide 5.
- Use `theme.shadow: "dramatic"` to cast high-elevation ambient occlusion drop shadows whenever 3D tilt is applied.

When presenting creative proposals or conducting `/grill-me`, always present distinct
spatial rhythm choices (e.g. Kinetic 3D Perspective vs. Clean Minimal Editorial) with explicit
scale, tilt, and layout definitions rather than bare preset names.

Localized product captures can be declared with
`localizations[locale][cardId].screenshot`, alongside headline and subheadline.
The locale-specific path takes precedence over `cards[].screenshot` in both
Studio and headless export. Use real captures in that language; translating only
the surrounding marketing copy does not localize the product UI.

### 3. Weak vs. Better Headline Conversion

| Weak (Documents Technical UI) | Better (Sells Outcome / Feeling) |
| :--- | :--- |
| "Daily Habit Tracking App" | "Build Habits That Last" |
| "Interactive Graphs and Charts" | "Insights at a Glance" |
| "Budget Category Selector" | "Master Your Money" |
| "Supports Widgets and StandBy" | "Right on Your Lock Screen" |
| "Workout Log and Timer" | "Crush Every Workout" |
| "AI Chatbot Assistant" | "Supercharge Your Workflow" |

### 4. 18 Curated Visual Style Presets

Apply any of the 18 pre-configured visual style presets under `theme.stylePreset`:

- `liquid_glass`: Aurora glass mesh, titanium natural bezels (AI, utilities, iOS-native)
- `swiss_grid`: Monochrome high-contrast minimalism, flat bezels (Finance, B2B, Dev tools)
- `midnight_glow`: Deep obsidian, neon blue accents, dramatic shadow (Dark mode, power tools)
- `quiet_japandi`: Warm stone neutrals, soft shadows, refined typography (Reading, notes, wellness)
- `bento_keynote`: Slate structure, keynote grid cards, titanium black (Productivity)
- `candy_pop`: Vibrant pastel gradients, high saturation (Social, Gen-Z)
- `neon_athletic`: High-contrast dark, laser green/orange highlights (Fitness, sports)
- `magazine_editorial`: Warm cream editorial styling (Food, coffee, travel)
- *Additional presets: `soft_clay`, `pastel_dream`, `vintage_travel`, `cyber_matrix`, `clean_light`, `dark_contrast`, `ocean_gradient`, `sunset_warmth`, `forest_minimal`, `monochrome_bold`.*

---

## Managed Figma Production

1. Read the run snapshot, recipe, copy source, raw-capture evidence, and [figma-design-contract.md](references/figma-design-contract.md).
2. Start a leased design attempt.
3. Update deterministic source-asset nodes with raw captures.
4. Compose every required locale, scene, device class, and release theme without editing pixels inside the captured UI region.
5. Keep text editable. Enforce safe areas, contrast, line limits, locale fit, and consistent product geometry.
6. Export review artifacts at the recipe's exact size and color requirements.
7. Record the Figma file/key, page and frame identifiers, input hashes, export mapping, and visual-review notes in a registered evidence artifact; terminate the attempt.


Do not promote exports yourself. The orchestrator may request design approval only after validation succeeds; that approval is not upload approval. Record approval only through the managed approval contract with the actual human authorization reference.

For copy or framing changes, update the affected Figma frames and retain authentic captures. When product inputs change, reproduce every dependent frame using its registered input bindings. Record the new output and producer evidence in a new attempt; see the [iteration contract](../app-store-creative/references/iteration-contract.md).
