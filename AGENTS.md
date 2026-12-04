# App Store Creative Engine Development Guidelines

This document outlines the architectural rules, CI invariants, testing standards, and development workflows for the `app-store-creative` plugin and its integrated Studio.

---

## 1. Testing & Continuous Integration (CI) Invariants

### Python Testing Standards
- **Standard Library Only**: All Python test suites in `tests/` MUST strictly inherit from `unittest.TestCase` (`import unittest`).
- **No Third-Party Test Frameworks**: Do NOT introduce `import pytest` or pytest-specific fixtures (such as `tmp_path`). The CI runner executes in a lean Python environment without `pytest` installed.
- **Filesystem Isolation**: Use `tempfile.TemporaryDirectory()` for filesystem isolation in tests instead of pytest fixtures:
  ```python
  with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_path = Path(tmp_dir)
      ...
  ```
- **Exception Assertions**: Use `self.assertRaises(...)` or `self.assertRaisesRegex(...)` for exception assertions.
- **Tiered CI Topology**:
  - **Tier 1 (`--tier fast`)**: Pure-Python contract, schema, and adapter unit tests (no `ffmpeg`, `swiftc`, `LocalServerContext`, `Lifecycle`/storage commits, or Darwin-specific syscalls; transitive imports of integration/media test helpers are promoted out of `fast`). Runs on `ubuntu-24.04` in CI and is the recommended fast local feedback loop (`python3 .github/run_sharded_tests.py --tier fast`).
  - **Tier 2 (`--tier integration`)**: macOS storage, relocation, HTTP server, Git, and `SIGKILL` recovery tests across 2 LPT-balanced `macos-15` shards without installing `ffmpeg`.
  - **Tier 3 (`--tier media`)**: `ffmpeg`/`ffprobe`/`swiftc`/native audio & App Preview capture tests on `macos-15` (plus `validate-crossfs` for real APFS volume relocation on `macos-15`). Do not move Darwin/media jobs to Linux.
- **Authoritative CI Test Command**: In CI, the 3 tiers run across parallel runners using LPT-weighted file balancing:
  ```bash
  python3 .github/run_sharded_tests.py --tier fast --shard 1 --total 1 --report-shard 1 --report test-reports/shard-1.json
  python3 .github/run_sharded_tests.py --tier integration --shard ${{ matrix.shard }} --total 2 --report-shard <N> --report test-reports/shard-<N>.json
  python3 .github/run_sharded_tests.py --tier media --shard 1 --total 1 --report-shard 4 --report test-reports/shard-4.json
  ```
  Each job runs with buffered test output, a 300s per-test hang watchdog (`--test-timeout`), and `::error` annotations for failures. The `Test report` job merges the JSON shard reports through `.github/ci_test_report.py` into a single run summary; keep that summary verdict-first and readable top-down.
  Local test verification can execute the fast tier in seconds (`python3 .github/run_sharded_tests.py --tier fast`) or run the full suite across all tiers (`python3 -m unittest discover -s tests -p 'test_*.py'`, or `--tier integration` / `--tier media`).

---

## 2. Frontend (Studio) Validation Triad

When modifying Studio components (`plugins/app-store-creative/studio/`):
- **Mandatory Triad Gate**: Before staging or committing frontend changes, run all three validation steps:
  ```bash
  cd plugins/app-store-creative/studio
  npm test          # 1. Vitest unit tests
  npx tsc --noEmit  # 2. Strict TypeScript type check (catches TS6133 unused locals)
  npm run build     # 3. Production build and sync to runtime/studio/dist/
  ```
- **No Unused Locals**: `tsconfig.json` enforces `"noUnusedLocals": true`. Vitest alone will not catch unused destructuring variables; `npx tsc --noEmit` is required to guarantee clean CI builds.
- **Synchronized Dist Bundle**: The built assets in `plugins/app-store-creative/skills/app-store-creative/runtime/studio/dist/` are tracked in version control and must remain in sync with the source code.
- **Post-Commit Dist & Plugin Check**: `python3 .github/check_studio_dist.py` compares the working-tree Studio dist against `Git HEAD`. Return to the repository root first, then run `python3 .github/check_studio_dist.py && python3 .github/validate_plugin.py` after committing (before pushing).

---

## 3. CLI Architecture & Argparse Conventions

### Shared Subparser Flags
- When subparsers (`ppo list`, `ppo plan`, `ppo handoff`) share arguments defined on a parent parser (e.g. `--repo`), the subparser argument MUST use `default=argparse.SUPPRESS`:
  ```python
  ppo_list.add_argument("--repo", type=Path, default=argparse.SUPPRESS)
  ```
- **Rationale**: Python's `argparse` applies subparser defaults after parsing parent arguments. Without `argparse.SUPPRESS`, subparser defaults silently overwrite values passed before the subcommand (e.g. `ppo --repo /custom list`).

### Defensive Path Resolution
- Resolve paths against the repository root using `project_path()` to ensure commands behave identically regardless of invocation working directory.

---

## 4. Schema Validation & Defensive Type Checking

### Python Boolean Inheritance Pitfall
- In Python, `bool` is a subclass of `int` (`isinstance(True, int) == True`). When enforcing strict integer inputs (e.g., `trafficProportion`), always explicitly reject booleans:
  ```python
  if isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 100):
      raise ValueError(...)
  ```

### Canonical String Normalization
- Enums and platform identifiers (`MAC_OS`, `IOS`, `TV_OS`, `VISION_OS`) must be normalized to canonical uppercase immediately upon ingestion to prevent delivery path resolution mismatches.

---

## 5. 3D Spatial Canvas & Export Scaling Invariants

### Mathematical Dimension Exactness (`TARGET_BASE_SCALING`)
- All target devices defined in `TARGET_DIMENSIONS` must have exact integer scale factors registered in `TARGET_BASE_SCALING` (Studio) and `TARGET_SPECS` (Python export engine):
  - Phones: $3.0\times$
  - Tablets and Mac: $4.0\times$
  - Feature Graphics / Watch: $2.0\times$
- Scale factors and base dimensions must satisfy:
  $$\text{round}(\text{base\_w} \times \text{scale}) == \text{phys\_w} \quad \text{and} \quad \text{round}(\text{base\_h} \times \text{scale}) == \text{phys\_h}$$
- Never use heuristic fractional base dimensions that cause 1-pixel rounding drift (e.g., $2048 \times 2731$ instead of $2048 \times 2732$).

### Headless Chromium High-DPI Rendering
- Chromium headless exports must launch with `--force-device-scale-factor` matching the target device scale factor to ensure 3D CSS hardware compositor layers (`cc::PictureLayerImpl`) rasterize at native Retina resolution without downsampling artifacts.

---

## 6. Multi-Platform Governance, Media Safety & Studio Framing Invariants

### Multi-Platform & Partial-Locale Boundaries
- Multi-platform configs (`publishing.platforms`) must reject ambiguous cross-platform `--target` calls when `--platform` is omitted.
- Studio server endpoints (`GET /api/status` and `POST /api/export`) must propagate the active `platform` parameter and preserve platform identity across multi-platform exports.
- Partial-locale runs may pass scoped local validation via `run_target["locales"]`, but `delivery_lifecycle.seal()` must unconditionally reject sealing partial-locale candidates.

### Media Path Confinement & Portable Archive Parity
- Every media path field (e.g., `source`, `audioSource`, `audio_source`) must be resolved strictly inside the repository root — reject absolute paths, `..` traversal, and symlinks — and be tracked identically in both `delivery_lifecycle.portable_recipe()` and `verify_archive()`.

### DeviceFrame Authenticity
- Framed device captures in `DeviceFrame.tsx` must render a two-layer bezel (outer chassis + opaque black inner display bezel) using `object-contain`, with zero synthetic status-bar, Dynamic Island, notch, or home-indicator overlays stacked over real captures.
- Non-device surfaces such as `app_clip_header`, `ios_product_page_header`, `ios_search_results`, and `ios_header_search_universal` must render at their exact physical aspect ratio (zero crop) without phone bezels, and every registered target family (including `watch_ultra`) must map to an explicit chassis rather than falling through to a phone bezel.

### iOS Header & Search Results (`CREATIVE_ASSETS`) Invariants
- **Single-Slot Explicit Binding (`maxCount=1`)**: `ios_product_page_header` (`3840x1646` @ `2.0x`), `ios_search_results` (`3840x2560` @ `4.0x`, validator accepts `1920x1280`–`3840x2560` at `3:2`), and `ios_header_search_universal` (`5244x2950` @ `2.0x`, static PNG only) are strictly iOS-only and require explicit `card.targets` membership (`maxCount=1` per target). Never allow unscoped screenshot deck cards to spill into Header/Search targets, and forbid combining `ios_header_search_universal` with dedicated Header/Search targets.
- **Art Safe Area & Copy Compliance**: Interactive Studio/Companion overlays render `[data-safe-area="true"]` guides (hidden during export), and both Studio `layoutReview` and Python `validator.py` reject pricing/discounts, external URLs, competing platform references, and unverified ranking claims.
- **Asset Library Observation Schema**: `asc_observation_adapter.creative_asset_facts()` normalizes live `appAssetLibraryPlacements` / `appAssetPlacements` responses (extracting localization identity from `links.self` when absent from relationships, mapping Asset Library lifecycle states, and unwrapping nested `previewFrameImage.image` dimensions).

### Local Plugin Verification Sync
- When validating uncommitted plugin changes locally against a consuming repository, sync `plugins/app-store-creative/skills/` into the installed plugin cache directories (`~/.agents/plugins/...` and `~/.gemini/config/plugins/...`) before running end-to-end checks.
