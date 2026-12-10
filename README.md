# App Store Creative

GitHub release automation and versioned plugin ZIP installation are documented in
[Automated GitHub releases](docs/releases/automation.md).

App Store Creative prepares App Store screenshots, preview videos, posters, and their provenance through one local artifact lifecycle. CLI, Studio, and agents share immutable records, leased production attempts, content-addressed media, candidate validation, human approvals, and sealed delivery archives. The official ASC plugin owns App Store Connect authentication and remote execution.

The unified redesign is under development on `feat/unified-artifact-lifecycle-v2`; it is not a completed release. See [implementation status](docs/adr/ADR-002-implementation-status.md) and the [delivery closure audit](docs/adr/ADR-002-delivery-closure.md) for remaining gates. The new contract has no historical compatibility requirement. Old task commands, release manifests, and standalone validation/publication writes are removed; existing consumer files are not automatically migrated or deleted.

## Runtime and prerequisites

The complete installed payload lives at `<plugin-root>/skills/app-store-creative/runtime`, including scripts, schemas, templates, and the bundled Studio. Specialist installs require the main skill so the runtime remains available. Source-tree links are development conveniences; consumers use the installed payload.

Use Python 3.11 or newer, a supported Chrome-family browser for screenshot rendering, and FFmpeg/ffprobe for video production and validation. The shell launcher prefers Homebrew Python on macOS; `APP_STORE_CREATIVE_PYTHON` selects an explicit interpreter. Figma is an optional design executor. ASC is required for remote operations.

## Consuming project

Copy `runtime/assets/templates/creative.config.json` into the product repository and set its stable project identity, localized cards, real UI captures, target devices, and storage roots. The effective storage order is defaults, shared project configuration, then the adjacent protected `creative.config.local.json`. Local configuration selects storage roots and named host-local filesystem media backends; it cannot override shared archive or artifact policies and must be untracked and ignored by actual Git policy.

```sh
CREATIVE_RUNTIME=/absolute/path/to/plugin/skills/app-store-creative/runtime
CREATIVE_REPO=/absolute/path/to/product
creative() {
  "$CREATIVE_RUNTIME/scripts/app-store-creative" "$@"
}
creative --help
creative storage inspect --repo "$CREATIVE_REPO"
creative storage git-policy --repo "$CREATIVE_REPO" --media-mode lfs
creative studio --repo "$CREATIVE_REPO"
```

Review Git rule suggestions before applying them. Four configurable roots separate working records, content objects, sealed releases, and publication evidence. Moving existing storage requires the explicit relocation plan/prepare/switch/recovery workflow; editing paths alone does not relocate records.

## Update an existing store listing

In Studio, open **Delivery history**, select a sealed version, and choose **Plan
screenshot updates**. Open a flagged language/device/card to edit it. The plan
compares the saved configuration and actual capture files. A matching capture may
still depict an earlier app build. In the Copy inspector, **Review original capture text** shows the localized and default-language
captures at full resolution and can highlight lines recognized by Apple Vision.
Use a known untranslated phrase such as a search placeholder to check a specific
screen. A search with zero matches still needs visual review. On a Mac with
Apple Vision, run `python3 tests/native/check_capture_copy.py` from this repository
to check a known phrase, its highlighted location and an absent phrase.

For a new listing, choose an audience and a task. Ask the design agent for two
three-card openings using actual capture IDs: one showing the task in order and
one leading with the result. Compare them in **Preview opening sequence** on the
canvas. Applying a sequence reorders the project across languages and devices.
Save the project to keep both proposals for the next session. Agents can populate
`studio.openings` in the same project configuration. For example, given existing
cards named `history`, `search`, and `paste`, supply:

```json
"openings": [
  {"audience":"People retrieving an old link","benefit":"Find yesterday’s link","cardIds":["history","search","paste"]},
  {"audience":"People reusing snippets","benefit":"Paste a saved reply","cardIds":["paste","history","search"]}
]
```

Use the actual card IDs and describe the benefit visible in the first capture.
Both proposals share the underlying cards and localized headlines.

After exporting, select the baseline delivery again and choose **Compare with
current candidate** to inspect changed screenshots, previews, posters, and
placements. The same read-only checks are available to agents:

```sh
creative delivery --repo "$CREATIVE_REPO" screenshot-plan --id "$BASELINE_DELIVERY"
creative input --repo "$CREATIVE_REPO" check-copy --locale zh-Hans --target mac_16_10 --card "$CARD_ID" --phrase 'Copy Result'
creative candidate --repo "$CREATIVE_REPO" compare --id "$CANDIDATE_ID" --baseline-delivery "$BASELINE_DELIVERY"
creative archive --repo "$CREATIVE_REPO" compare --baseline "$OLDER_ARCHIVE_PATH" --path "$NEWER_ARCHIVE_PATH"
```

When App Analytics observations are available, save the experiment decision
alongside the handoff for the next release. Supply the market, change, actual
observation and evidence reference. For a selected variant use
`--decision use-treatment --treatment <id>`; for a retained baseline use
`--decision keep-control`. The result file records the handoff digest and
delivery IDs and requires a new output path. For a selected treatment from a new
handoff, preview its reuse with `ppo reproduce --experiment <id> --result <file>`.
Studio keeps the experiment decision separate from design and upload approvals.

```sh
creative ppo --repo "$CREATIVE_REPO" result --handoff .creative/ppo-handoff.json \
  --market US --change 'Opening screenshot' --observation 'Insufficient traffic' \
  --evidence "$ANALYTICS_REFERENCE" --decision inconclusive --output results/opening-us.json
```

## Custom product pages

Prepare a campaign-specific App Store page from release evidence. Use `cpp discover` to read existing ASC pages, `cpp plan` to review reuse or creation, and Studio to compare and reorder the selected media. The Publisher handoff binds the reviewed order to the CPP version and localization. Import detailed acquisition reports with `cpp report`. [Campaign inputs, commands and recovery](plugins/app-store-creative/skills/app-store-creative/references/custom-product-pages.md)

## Managed production and release

For an editable App Preview, bind real footage to a story and create a local
draft before exporting a release candidate. See the [video workflow](
plugins/app-store-creative/skills/app-store-preview-producer/references/story-workflow.md)
for the CLI, Studio revisions, Capture interchange and archive replay.

Import authentic product captures through `input import`. Use managed screenshot export, `preview record`, `preview produce`, and `preview poster` for production. Each attempt owns its lease and isolated working files; failed or interrupted output remains evidence, and retries create new attempts.

```sh
creative export --repo "$CREATIVE_REPO"
creative candidate validate --repo "$CREATIVE_REPO" --id "$CREATIVE_CANDIDATE_ID"
```

Use actual IDs returned by commands. Select the complete ordered candidate and validate its source dependencies and media matrix. Review visuals separately, record the human design authorization, and seal an immutable delivery. Format checks and generated files do not grant approval.

Persist the selected archive according to its Git/LFS policy only with Git authorization. Verify independent retrieval from the exact intended commit and remote. Create a publication plan for explicit ASC app/version/platform IDs, record separate human upload authorization bound to that plan, then export its handoff:

```sh
creative publication export --repo "$CREATIVE_REPO" --id "$CREATIVE_PUBLICATION_ID" --confirm
creative publication status --repo "$CREATIVE_REPO" --id "$CREATIVE_PUBLICATION_ID"
```

ASC executes authorized remote operations and supplies fresh evidence. Upload, processing, playback, and poster readiness are independent gates. Missing or contradictory evidence remains unproven. Creative never submits a version for review or uploads from CI.

For full commands and approval arguments, read the [operations guide](docs/artifact-operations.md), [storage relocation guide](docs/storage-relocation.md), and installed [lifecycle contract](plugins/app-store-creative/skills/app-store-creative/references/lifecycle-contract.md). Inventory and planned quarantine/restore/purge operations govern retention; unknown files are preserved.

## Repository validation

```sh
python3 -m unittest discover -s tests -q
python3 .github/validate_plugin.py
python3 .github/package_plugin.py --output /absolute/path/to/app-store-creative.zip
```

The package check extracts the complete plugin and runs its installed managed interface independently of the source checkout. Studio tests and its build run from `plugins/app-store-creative/studio`. Package checks and unit tests do not substitute for the two-product production and ASC acceptance required by ADR-002.

## License

MIT

To reuse an already registered capture without losing its acquisition provenance, import
its artifact identity and use the returned managed input path in the screenshot recipe:

```sh
app-store-creative input import --repo . --artifact <capture-id> --actor <actor>
```

`--artifact` and `--source` are mutually exclusive. Artifact imports require a complete
capture from a successful acquisition attempt and retain the original capture dependency.

## Featuring nominations

Prepare an editorial pitch with `creative nomination draft`, inspect the Apple fields and supporting evidence with `nomination review`, and use an authorized plan to save, update or submit it through ASC. The [nomination workflow](plugins/app-store-creative/skills/app-store-creative/references/featuring-nominations.md) includes a sample brief, commands and lost-response recovery.

### In-App Events

Use `app-store-creative events` to plan timed iOS experiences, validate localized card and detail images, check regional schedules and app deep links, then prepare a Publisher handoff and assess the observed result. The [workflow and input contracts](plugins/app-store-creative/skills/app-store-creative/references/in-app-events.md) include the five commands and a two-language example.
