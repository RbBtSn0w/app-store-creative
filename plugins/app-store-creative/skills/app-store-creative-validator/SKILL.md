---
name: app-store-creative-validator
description: Validate App Store screenshot and App Preview artifacts, receipts, manifests, visual acceptance evidence, and upload readiness without mutating App Store Connect. Use before design approval, promotion, upload approval, or publishing, and when diagnosing missing locales, bad dimensions, alpha, color, naming, ordering, codec, duration, stale hashes, or incomplete provenance. Check event card media, calendars, and deep-link evidence for iOS In-App Events.
metadata:
  feedback_target: https://github.com/RbBtSn0w/app-store-creative
---

# App Store Creative Validator

Resolve `<runtime-root>` as `<plugin-root>/skills/app-store-creative/runtime`.
All executable and template resources ship with the main orchestration skill.


Validate without changing media or mutating ASC. A passing validation never substitutes for human approval.

## Managed Candidate Validation

Read the [managed lifecycle contract](../app-store-creative/references/lifecycle-contract.md). New work validates an exact candidate through the shared core, which records immutable validation evidence. Check the declared media matrix, current source dependencies, artifact closure, and actual decoded media. Review visual quality and product authenticity separately. Return defects to the producing attempt and create a new candidate after repairs; never edit selected CAS bytes.

```sh
python3 <runtime-root>/scripts/app_store_creative.py candidate validate --repo <repo> --id <candidate-id>
python3 <runtime-root>/scripts/app_store_creative.py archive verify --repo <repo> --path <sealed-package> --expected-sha256 <manifest-sha256>
python3 <runtime-root>/scripts/app_store_creative.py publication status --repo <repo> --id <publication-id>
```

Missing, stale, or contradictory remote evidence remains unproven. The official ASC plugin performs fresh reads. A local media pass is not processing, playback, or poster readiness.

## Review

On the rendered App Preview, review the setup, each required result, legibility
at small size, sensitive-region coverage, and the poster. An editable story
provides projected regions and source/output time references for these checks.
Local validation records media facts. Record playback and viewer understanding
as separate review evidence.

Read [validation.md](references/validation.md). Compare the candidate's selected artifacts with its declared media matrix, current inputs, hashes, dimensions, locale, order, and provenance. Inspect every screenshot, play each selected preview in full, and inspect its selected poster for product authenticity and visual defects. Acceptance frames or contact sheets alone do not prove timing, transitions, or complete playback. Use the official ASC plugin for fresh remote reads. Return defects to their producing attempts and record a new candidate after repairs; validation never edits existing media or grants approval.

Poster media validation honors `previewVideo.posterRequired`. A present poster
must match the dimensions of a locally validated preview. Managed candidate
validation additionally requires the poster's exact selected-preview dependency;
filesystem validation alone cannot prove that identity relationship.

For iOS In-App Events, validate the two event media slots, schedule inventory and build-bound route evidence using the [event validation contract](../app-store-creative/references/in-app-events.md).
