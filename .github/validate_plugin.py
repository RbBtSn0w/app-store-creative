#!/usr/bin/env python3
"""Repository-local, dependency-free plugin packaging checks."""

from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "app-store-creative"
MANIFEST = PLUGIN / ".codex-plugin" / "plugin.json"
MARKETPLACE = ROOT / ".agents" / "plugins" / "marketplace.json"
CANONICAL = PLUGIN / ".agents" / ".plugin.json"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    require(data.get("name") == PLUGIN.name, "plugin name must match its directory")
    version = data.get("version")
    stable_version = isinstance(version, str) and bool(
        re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", version)
    )
    require(stable_version, "plugin version must be a stable semver string")
    require(data.get("author", {}).get("name") == "RbBtSn0w", "unexpected author")
    require(data.get("interface", {}).get("category") == "Creativity", "unexpected category")
    require(bool(data.get("interface", {}).get("capabilities")), "capabilities must not be empty")
    require("apps" not in data, "plugin must not declare apps")
    require("mcpServers" not in data, "plugin must not declare MCP servers")

    encoded = json.dumps(data)
    require("[" + "TO" + "DO:" not in encoded, "plugin manifest contains a placeholder")

    recipe = json.loads((PLUGIN / "assets/templates/creative.config.json").read_text())
    require(recipe.get("project", {}).get("id"), "recipe template requires a stable project ID")
    require(recipe.get("project", {}).get("locales"), "recipe template requires locales")
    require(recipe.get("targets") and recipe.get("cards"), "recipe template requires media targets and cards")
    runtime = PLUGIN / "skills/app-store-creative/runtime"
    for obsolete in ("scripts/creative_workflow.py", "scripts/asc_handoff.py",
                     "schemas/task.schema.json", "assets/templates/project.json",
                     "assets/templates/release.json"):
        require(not (runtime / obsolete).exists(), f"retired workflow payload: {obsolete}")

    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    entries = [entry for entry in marketplace.get("plugins", []) if entry.get("name") == PLUGIN.name]
    require(len(entries) == 1, "marketplace must contain exactly one plugin entry")
    entry = entries[0]
    require(entry.get("source", {}).get("path") == "./plugins/app-store-creative", "invalid marketplace source")
    require(entry.get("category") == "Creativity", "marketplace category must be Creativity")
    require(entry.get("policy") == {
        "installation": "AVAILABLE",
        "authentication": "ON_INSTALL",
    }, "unexpected marketplace policy")

    runtime = PLUGIN / "skills/app-store-creative/runtime"
    for required in ("scripts/app_store_creative.py", "scripts/publication_lifecycle.py",
                         "scripts/record_primitives.py", "scripts/storage_paths.py",
                         "scripts/artifact_policy.py", "scripts/media_budget.py", "scripts/relocation_object_observations.py",
                         "scripts/safe_staging.py", "scripts/archive_policy.py", "scripts/operation_history.py", "scripts/runtime_identity.py", "scripts/media_tool_identity.py", "scripts/asc_observation_adapter.py", "scripts/external_media_store.py", "scripts/external_delivery_archive.py",
                         "scripts/workspace_reclamation.py",
                         "scripts/record_app_window.py", "scripts/record_app_window.swift",
                         "scripts/produce_app_preview.py",
                         "scripts/preview_story.py", "scripts/preview_camera.py", "scripts/preview_review.py",
                         "scripts/preview_capture.py", "scripts/recording_session.py", "scripts/studio_capture.py",
                         "scripts/capture_frame_cues.py", "scripts/preview_capture_edit.py", "scripts/preview_director.py",
                         "scripts/render_preview_captions.swift", "schemas/preview-story.v1.schema.json",
                         "assets/templates/preview-story.example.json",
                         "schemas/preview-capture.v1.schema.json", "assets/templates/preview-capture.example.json",
                     "schemas/creative.config.schema.json", "assets/templates/creative.config.json",
                     "studio/dist/index.html"):
        require((runtime / required).is_file(), f"ADG skill payload missing {required}")
    canonical = json.loads(CANONICAL.read_text(encoding="utf-8"))
    require(canonical.get("version") == version, "stale canonical ADG version: must match manifest version")
    require(canonical.get("selectionDependencies", {}).get("skills", {}).get("skills") ==
            ["app-store-creative"], "specialist installs must include the runtime owner")

    print(f"Validated {PLUGIN.relative_to(ROOT)} at version {version}")


if __name__ == "__main__":
    main()
