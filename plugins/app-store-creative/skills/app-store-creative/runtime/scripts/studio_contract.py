"""Shared local Studio input, persistence, and render-evidence contracts."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import zlib

WRITE_LOCK = threading.RLock()
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
MAX_IMAGE_BYTES = 50 * 1024 * 1024
MAX_PIXELS = 40_000_000
VALID_PLATFORMS = ("IOS", "MAC_OS", "TV_OS", "VISION_OS")
VALID_UPLOAD_METHODS = ("screenshot-sets", "asset-library")

_CREATIVE_PRICE_RE = re.compile(
    r"(?:[$€£¥]\s*\d+(?:[.,]\d{1,2})?|\b(?:USD|EUR|GBP|CNY|JPY)\s*\d+\b|\b\d{1,2}\s*%\s*off\b|"
    r"\bfree\s+trial\b|\bhalf\s+price\b|限时免费|半价|立减|\d+(?:\.\d+)?\s*折)",
    re.IGNORECASE,
)
_CREATIVE_URL_RE = re.compile(
    r"(?:https?://\S+|\bwww\.[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b|\b[A-Za-z0-9-]+\.(?:com|io|app|net|org|co|ai)(?:/\S*)?\b)",
    re.IGNORECASE,
)
_CREATIVE_PLATFORM_RE = re.compile(
    r"(?:\bAndroid\b|\bGoogle\s+Play\b|\bPlay\s+Store\b|\bWindows\s+PC\b)",
    re.IGNORECASE,
)
_CREATIVE_RANKING_RE = re.compile(
    r"(?:(?:#\s*1|\bNo\.\s*1)\s+(?:App|in\s+the\s+App\s+Store)\b|\bEditor'?s\s+Choice\b)",
    re.IGNORECASE,
)


def check_creative_copy_compliance(headline, subheadline=None, badges=None):
    """Return App Review compliance violations for Header & Search Results copy."""
    badge_parts = [item for item in (badges or []) if isinstance(item, str) and item.strip()] if isinstance(badges, list) else []
    combined = " ".join(part for part in (headline, subheadline, *badge_parts) if isinstance(part, str) and part.strip())
    if not combined:
        return []
    violations = []
    if _CREATIVE_PRICE_RE.search(combined):
        violations.append(
            "Creative asset compliance violation: pricing, discounts, or trial offers are prohibited in Header and Search Results"
        )
    if _CREATIVE_URL_RE.search(combined):
        violations.append(
            "Creative asset compliance violation: external URLs or web domains are prohibited in Header and Search Results"
        )
    if _CREATIVE_PLATFORM_RE.search(combined):
        violations.append(
            "Creative asset compliance violation: competing platform references are prohibited in Header and Search Results"
        )
    if _CREATIVE_RANKING_RE.search(combined):
        violations.append(
            "Creative asset compliance violation: unverified store ranking or editorial award claims are prohibited in Header and Search Results"
        )
    return violations


def digest(data):
    return hashlib.sha256(data).hexdigest()


def revision(path):
    return '"' + (digest(path.read_bytes()) if path.exists() else 'missing') + '"'


def atomic_json(path, data):
    payload = (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    identity = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.name, delete=False) as out:
            temporary = Path(out.name)
            opened = os.fstat(out.fileno())
            identity = (opened.st_dev, opened.st_ino)
            out.write(payload)
        observed = temporary.lstat()
        if (observed.st_dev, observed.st_ino) != identity:
            raise ValueError('Configuration temporary identity changed')
        temporary.replace(path)
    finally:
        if temporary is not None and identity is not None:
            try:
                observed = temporary.lstat()
            except FileNotFoundError:
                pass
            else:
                if (observed.st_dev, observed.st_ino) == identity:
                    temporary.unlink()


def check_copy(fields, label):
    if not isinstance(fields, dict):
        raise ValueError(f"{label} must be an object")
    for field in ('headline', 'subheadline', 'screenshot', 'auxiliaryScreenshot', 'layout'):
        if field in fields and not isinstance(fields[field], str):
            raise ValueError(f"{label}.{field} must be text")
    if 'badges' in fields:
        badges = fields['badges']
        if (not isinstance(badges, list) or len(badges) > 3
                or any(not isinstance(item, str) or not item.strip() or len(item) > 40 for item in badges)):
            raise ValueError(f"{label}.badges must be at most 3 nonempty strings of up to 40 characters")
    if 'inheritDefault' in fields and not isinstance(fields['inheritDefault'], bool):
        raise ValueError(f"{label}.inheritDefault must be a boolean")
    if 'deviceOffset' in fields:
        offset = fields['deviceOffset']
        if not isinstance(offset, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float))
                                              or not math.isfinite(v) for v in offset.values()):
            raise ValueError(f"{label}.deviceOffset requires finite numeric values")


def check_localizations(values, label):
    if not isinstance(values, dict):
        raise ValueError(f"{label} must be an object")
    for locale, fields in values.items():
        if locale == 'previewVideo':
            continue
        check_copy(fields, f"{label}.{locale}")


def _check_preview_video_obj(pv, label, declared_targets, project_locales, *, allow_targets=True):
    if pv is None:
        return
    if not isinstance(pv, dict):
        raise ValueError(f"{label} must be an object")
    for flag in ('enabled', 'posterRequired', 'allowSilentAudio'):
        if flag in pv and not isinstance(pv[flag], bool):
            raise ValueError(f"{label}.{flag} must be a boolean")
    for num_field in ('fps', 'duration'):
        if num_field in pv:
            val = pv[num_field]
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val <= 0:
                raise ValueError(f"{label}.{num_field} must be a positive finite number")
    for int_field in ('width', 'height'):
        if int_field in pv:
            val = pv[int_field]
            if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
                raise ValueError(f"{label}.{int_field} must be a positive integer")
    if 'orientation' in pv and pv['orientation'] not in ('portrait', 'landscape'):
        raise ValueError(f"{label}.orientation must be 'portrait' or 'landscape'")
    fit_mode = pv.get('fitMode', pv.get('fit_mode'))
    if fit_mode is not None and fit_mode not in ('pad', 'cover', 'blur_pad'):
        raise ValueError(f"{label}.fitMode must be 'pad', 'cover', or 'blur_pad'")
    for str_field in ('source', 'audioSource', 'audio_source', 'posterFrameTimeCode'):
        if str_field in pv and not isinstance(pv[str_field], str):
            raise ValueError(f"{label}.{str_field} must be text")
    if 'locales' in pv:
        pv_locales = pv['locales']
        if (not isinstance(pv_locales, list) or not pv_locales
                or any(not isinstance(item, str) or item not in project_locales for item in pv_locales)
                or len(set(pv_locales)) != len(pv_locales)):
            raise ValueError(f"{label}.locales must be a nonempty unique subset of project locales")
    if 'audio' in pv:
        audio = pv['audio']
        if not isinstance(audio, dict):
            raise ValueError(f"{label}.audio must be an object")
        for flag in ('required', 'addSilentTrackIfMissing'):
            if flag in audio and not isinstance(audio[flag], bool):
                raise ValueError(f"{label}.audio.{flag} must be a boolean")
    if 'targets' in pv:
        if not allow_targets:
            raise ValueError(f"{label}.targets cannot be nested")
        pv_targets = pv['targets']
        if not isinstance(pv_targets, dict):
            raise ValueError(f"{label}.targets must be an object")
        from asc_display_types import APP_PREVIEW_UNSUPPORTED_TARGETS
        for t_key, t_cfg in pv_targets.items():
            if not isinstance(t_key, str) or t_key not in declared_targets:
                raise ValueError(f"{label}.targets.{t_key} must reference a declared project target")
            if t_key in APP_PREVIEW_UNSUPPORTED_TARGETS:
                raise ValueError(f"{label}.targets.{t_key} does not support App Preview videos")
            _check_preview_video_obj(t_cfg, f"{label}.targets.{t_key}", declared_targets, project_locales, allow_targets=False)


def check_background(value, label):
    if not isinstance(value, dict) or not isinstance(value.get('type'), str):
        raise ValueError(f"{label} requires a background type")
    if 'colors' in value and (not isinstance(value['colors'], list) or
                              any(not isinstance(color, str) for color in value['colors'])):
        raise ValueError(f"{label}.colors must be a list of text colors")
    if 'imageUrl' in value and not isinstance(value['imageUrl'], str):
        raise ValueError(f"{label}.imageUrl must be text")


def check_publishing(config):
    publishing = config.get('publishing')
    if publishing is None:
        return
    if not isinstance(publishing, dict):
        raise ValueError("Configuration publishing must be an object")
    for field in ('appId', 'version', 'versionId'):
        if field in publishing and not isinstance(publishing[field], str):
            raise ValueError(f"publishing.{field} must be text")
    if 'platform' in publishing:
        plat = publishing['platform']
        if not isinstance(plat, str) or plat.upper() not in VALID_PLATFORMS:
            raise ValueError(f"publishing.platform must be one of {', '.join(VALID_PLATFORMS)}")
    if 'uploadMethod' in publishing and publishing['uploadMethod'] not in VALID_UPLOAD_METHODS:
        raise ValueError(f"publishing.uploadMethod must be one of {', '.join(VALID_UPLOAD_METHODS)}")
    if 'platforms' in publishing:
        platforms = publishing['platforms']
        if not isinstance(platforms, dict) or not platforms:
            raise ValueError("publishing.platforms must be a nonempty object")
        from asc_display_types import target_platform
        declared_targets = config.get('targets', ['iphone_6_9'])
        seen_platforms = set()
        for raw_key, entry in platforms.items():
            if not isinstance(raw_key, str) or raw_key.upper() not in VALID_PLATFORMS:
                raise ValueError(f"publishing.platforms key '{raw_key}' must be one of {', '.join(VALID_PLATFORMS)}")
            norm_key = raw_key.upper()
            if norm_key in ('TV_OS', 'VISION_OS'):
                raise ValueError(f"publishing.platforms.{raw_key} is not supported yet; no {norm_key} targets are registered")
            if norm_key in seen_platforms:
                raise ValueError(f"Duplicate publishing.platforms entry for {norm_key}")
            seen_platforms.add(norm_key)
            if not isinstance(entry, dict):
                raise ValueError(f"publishing.platforms.{raw_key} must be an object")
            for field in ('appId', 'version', 'versionId'):
                if field in entry and not isinstance(entry[field], str):
                    raise ValueError(f"publishing.platforms.{raw_key}.{field} must be text")
            if 'uploadMethod' in entry and entry['uploadMethod'] not in VALID_UPLOAD_METHODS:
                raise ValueError(f"publishing.platforms.{raw_key}.uploadMethod must be one of {', '.join(VALID_UPLOAD_METHODS)}")
            if 'targets' in entry:
                p_targets = entry['targets']
                if (not isinstance(p_targets, list) or not p_targets
                        or any(not isinstance(t, str) or not SAFE_ID.fullmatch(t) for t in p_targets)
                        or len(set(p_targets)) != len(p_targets)):
                    raise ValueError(f"publishing.platforms.{raw_key}.targets must be a nonempty list of unique safe targets")
                for target in p_targets:
                    if target not in declared_targets:
                        raise ValueError(f"publishing.platforms.{raw_key}.targets references undeclared target '{target}'")
                    if target_platform(target) != norm_key:
                        raise ValueError(f"Target '{target}' does not belong to platform {norm_key}")
            elif not any(target_platform(target) == norm_key for target in declared_targets):
                raise ValueError(f"publishing.platforms.{raw_key} has no matching targets in project targets")


def _normalized_platforms_map(config):
    raw = config.get('publishing', {}).get('platforms')
    if not isinstance(raw, dict):
        return {}
    return {k.upper(): v for k, v in raw.items() if isinstance(k, str) and isinstance(v, dict)}


def resolve_platform_scope(config, platform=None, targets=None):
    """Resolve (platform, active_targets, version, platform_cfg) for single- or multi-platform configs."""
    from asc_display_types import target_platform
    publishing = config.get('publishing', {}) or {}
    platforms_map = _normalized_platforms_map(config)
    all_targets = list(config.get('targets', ['iphone_6_9']))

    if platform is not None:
        if not isinstance(platform, str) or platform.upper() not in VALID_PLATFORMS:
            raise ValueError(f"Unsupported platform '{platform}'; choose one of {', '.join(VALID_PLATFORMS)}")
        plat = platform.upper()
        plat_cfg = platforms_map.get(plat, {})
        plat_targets = list(plat_cfg['targets']) if 'targets' in plat_cfg else [
            t for t in all_targets if target_platform(t) == plat
        ]
        if targets is not None:
            for t in targets:
                if t not in all_targets:
                    raise ValueError('Choose a declared supported target')
                if target_platform(t) != plat or ('targets' in plat_cfg and t not in plat_cfg['targets']):
                    raise ValueError(f"Target '{t}' does not belong to platform {plat}")
            active_targets = list(targets)
        else:
            active_targets = plat_targets
        if not active_targets:
            raise ValueError(f"No configured targets belong to platform {plat}")
        version = plat_cfg.get('version') or publishing.get('version') or 'draft'
        return plat, active_targets, version, plat_cfg

    if targets is not None:
        for t in targets:
            if t not in all_targets:
                raise ValueError('Choose a declared supported target')
        inferred = {target_platform(t) for t in targets}
        if len(inferred) > 1:
            raise ValueError(
                "Selected targets span multiple platforms ("
                + ", ".join(sorted(inferred))
                + "); pass --platform and select targets for a single platform"
            )
        if inferred:
            plat = next(iter(inferred))
            if plat not in VALID_PLATFORMS:
                raise ValueError(
                    f"Selected target platform '{plat}' is not an Apple publishing platform ({', '.join(VALID_PLATFORMS)})"
                )
            plat_cfg = platforms_map.get(plat, {})
            if 'targets' in plat_cfg:
                for t in targets:
                    if t not in plat_cfg['targets']:
                        raise ValueError(f"Target '{t}' does not belong to platform {plat}")
            version = plat_cfg.get('version') or publishing.get('version') or 'draft'
            return plat, list(targets), version, plat_cfg
        plat = release_platform(config)
        version = publishing.get('version') or 'draft'
        return plat, list(targets), version, platforms_map.get(plat, {})

    if len(platforms_map) > 1:
        raise ValueError(
            "Multi-platform project declares " + ", ".join(sorted(platforms_map)) + "; pass --platform <PLATFORM>"
        )

    if len(platforms_map) == 1:
        plat, plat_cfg = next(iter(platforms_map.items()))
        active_targets = list(plat_cfg['targets']) if 'targets' in plat_cfg else [
            t for t in all_targets if target_platform(t) == plat
        ]
        if not active_targets:
            raise ValueError(f"No configured targets belong to platform {plat}")
        version = plat_cfg.get('version') or publishing.get('version') or 'draft'
        return plat, active_targets, version, plat_cfg

    plat = release_platform(config)
    version = publishing.get('version') or 'draft'
    return plat, all_targets, version, {}


def release_platform(config, platform=None, targets=None):
    if platform is not None or targets is not None:
        return resolve_platform_scope(config, platform=platform, targets=targets)[0]
    explicit = config.get('publishing', {}).get('platform')
    if explicit:
        return explicit.upper()
    platforms_map = _normalized_platforms_map(config)
    if len(platforms_map) == 1:
        return next(iter(platforms_map))
    return 'MAC_OS' if all(target.startswith('mac_') for target in config.get('targets', [])) else 'IOS'


def check_config(config):
    if isinstance(config, dict):
        from artifact_policy import resolve
        resolve(config)
        from archive_policy import resolve as resolve_archive_policy
        resolve_archive_policy(config)
    if not isinstance(config, dict) or not isinstance(config.get('cards'), list):
        raise ValueError("Configuration requires a cards array")
    from project_identity import require_project_identity
    require_project_identity(config)
    for field in ('project',):
        if not isinstance(config.get(field), dict):
            raise ValueError(f'Configuration requires a {field} object')
    for field in ('project', 'theme', 'studio', 'localizations'):
        if field in config and not isinstance(config[field], dict):
            raise ValueError(f"Configuration {field} must be an object")
    for field in ('id', 'name', 'bundleId', 'defaultLocale'):
        if field in config.get('project', {}) and not isinstance(config['project'][field], str):
            raise ValueError(f"Project {field} must be text")
    if 'openings' in config.get('studio', {}):
        openings = config['studio']['openings']
        if not isinstance(openings, list) or len(openings) != 2:
            raise ValueError('studio.openings requires two opening proposals')
        for proposal in openings:
            if (not isinstance(proposal, dict)
                    or any(not isinstance(proposal.get(key), str) for key in ('audience', 'benefit'))):
                raise ValueError('Each opening requires audience and benefit text')
            cards = proposal.get('cardIds')
            if (not isinstance(cards, list) or not 1 <= len(cards) <= 3
                    or any(not isinstance(key, str) or not SAFE_ID.fullmatch(key) for key in cards)
                    or len(cards) != len(set(cards))):
                raise ValueError('Each opening requires one to three distinct card IDs')
    theme = config.get('theme', {})
    if 'background' in theme:
        check_background(theme['background'], 'theme.background')
    if 'fontFamily' in theme and not isinstance(theme['fontFamily'], str):
        raise ValueError('Theme fontFamily must be text')
    for locale, cards in config.get('localizations', {}).items():
        check_localizations(cards, f'localizations.{locale}')
    identifiers = [c.get('id') for c in config['cards'] if isinstance(c, dict)]
    if len(identifiers) != len(config['cards']) or any(not isinstance(x, str) or not SAFE_ID.fullmatch(x) for x in identifiers):
        raise ValueError("Cards require safe, stable IDs")
    if 'previewVideo' in identifiers:
        raise ValueError("Card ID 'previewVideo' is reserved")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Card IDs must be unique")
    for values, label in ((config.get('targets', ['iphone_6_9']), 'targets'),
                          (config.get('project', {}).get('locales', ['en-US']), 'locales')):
        if not isinstance(values, list) or not values or any(not isinstance(x, str) or not SAFE_ID.fullmatch(x) for x in values) or len(set(values)) != len(values):
            raise ValueError(f"Declare a nonempty list of unique safe {label}")
    check_publishing(config)
    project_locales = config.get('project', {}).get('locales', ['en-US'])
    default = config.get('project', {}).get('defaultLocale', 'en-US')
    if default not in project_locales:
        raise ValueError('Default language must be declared in project locales')
    declared_targets = config.get('targets', ['iphone_6_9'])
    from asc_display_types import IOS_CREATIVE_ASSET_TARGETS
    if 'ios_header_search_universal' in declared_targets and (
        'ios_product_page_header' in declared_targets or 'ios_search_results' in declared_targets
    ):
        raise ValueError(
            "Universal target 'ios_header_search_universal' already populates both "
            "PRODUCT_PAGE_HEADER_ASSET and APP_STORE_SEARCH_RESULTS_ASSET; "
            "do not combine it with dedicated 'ios_product_page_header' or 'ios_search_results' targets"
        )
    if 'previewVideo' in config:
        _check_preview_video_obj(config['previewVideo'], 'previewVideo', declared_targets, project_locales)
    if 'previewStory' in config:
        from preview_story import validate_story
        from video_engine import resolve_preview_entries
        validate_story(config['previewStory'])
        declared = {entry['key'] for entry in resolve_preview_entries(config) if entry['mode'] == 'target'}
        if set(config['previewStory']['variants']) - declared:
            raise ValueError('Every story variant must match an enabled locale and device preview entry')
    for locale, loc_cards in config.get('localizations', {}).items():
        if isinstance(loc_cards, dict) and 'previewVideo' in loc_cards:
            _check_preview_video_obj(
                loc_cards['previewVideo'], f'localizations.{locale}.previewVideo', declared_targets, project_locales
            )
    from export_engine import TARGET_SPECS
    for card in config['cards']:
        check_copy(card, f"cards.{card['id']}")
        if 'targets' in card:
            card_targets = card['targets']
            if (not isinstance(card_targets, list) or not card_targets
                    or any(not isinstance(item, str) or item not in declared_targets for item in card_targets)
                    or len(set(card_targets)) != len(card_targets)):
                raise ValueError(f"Card {card['id']} targets must be a unique subset of project targets")
        if 'customBackground' in card:
            check_background(card['customBackground'], f"cards.{card['id']}.customBackground")
        if config.get('studio', {}).get('requireExportEvidence') and not isinstance(card.get('headline'), str):
            raise ValueError(f"Card {card['id']} requires a text headline")
        if 'variants' in card and not isinstance(card['variants'], dict):
            raise ValueError(f"Card {card['id']} variants must be an object")
        for v_target, variant in card.get('variants', {}).items():
            if not isinstance(v_target, str) or v_target not in TARGET_SPECS:
                raise ValueError(f"Card {card['id']} variant targets unknown device '{v_target}'")
            check_copy(variant, f"cards.{card['id']}.variant")
            check_localizations(variant.get('localizations', {}), f"cards.{card['id']}.variant.localizations")
    if config['cards']:
        for target in declared_targets:
            matched_cards = cards_for_target(config, target)
            if not matched_cards:
                if target in IOS_CREATIVE_ASSET_TARGETS:
                    raise ValueError(
                        f"Creative target '{target}' requires an explicit card with targets including '{target}' (max 1 card)"
                    )
                raise ValueError(f"Target '{target}' has no matching cards")
            if target in IOS_CREATIVE_ASSET_TARGETS and len(matched_cards) > 1:
                raise ValueError(
                    f"Creative target '{target}' supports at most 1 card per placement (found {len(matched_cards)})"
                )
    if len(config['cards']) > 100:
        raise ValueError("Studio supports at most 100 cards per project")
    if config.get('studio', {}).get('requireExportEvidence'):
        for field in ('id', 'name', 'bundleId'):
            if not isinstance(config.get('project', {}).get(field), str) or not config['project'][field].strip():
                raise ValueError(f"Project {field} is required")
        if not isinstance(config.get('theme'), dict):
            raise ValueError("Project theme is required")
    return config


def cards_for_target(config, target):
    """Return cards scoped to *target*.

    Standard screenshot and App Clip targets inherit unscoped cards; iOS Header and
    Search Results creative placements require explicit ``card.targets`` membership so
    multi-card screenshot decks never spill into single-slot storefront placements.
    """
    from asc_display_types import IOS_CREATIVE_ASSET_TARGETS
    if target in IOS_CREATIVE_ASSET_TARGETS:
        return [
            card for card in config.get('cards', [])
            if isinstance(card.get('targets'), list) and target in card['targets']
        ]
    return [
        card for card in config.get('cards', [])
        if not card.get('targets') or target in card['targets']
    ]


def resolve_card(config, card, target, locale):
    variant = card.get('variants', {}).get(target, {})
    localized = {**config.get('localizations', {}).get(locale, {}).get(card['id'], {}),
                 **variant.get('localizations', {}).get(locale, {})}
    result = {**card, **{k: v for k, v in variant.items() if k != 'localizations'}}
    result.update({k: v for k, v in localized.items() if k in ('headline', 'subheadline', 'screenshot', 'auxiliaryScreenshot', 'badges')})
    if 'deviceOffset' in card or 'deviceOffset' in variant:
        result['deviceOffset'] = {**card.get('deviceOffset', {}), **variant.get('deviceOffset', {})}
    return result, localized


def local_asset(root, name, config=None):
    if not isinstance(name, str) or not name or '://' in name or name.startswith('data:'):
        raise ValueError("Assign an existing local capture")
    from input_lifecycle import imported_identity, SNAPSHOT_INDEX
    if imported_identity(name):
        logical = name.lstrip('/')
        snapshot = root / SNAPSHOT_INDEX
        if snapshot.is_file() and not snapshot.is_symlink():
            expected = json.loads(snapshot.read_text()).get(logical)
            candidate = root / logical
            if candidate.resolve() != candidate or not candidate.is_file() or digest(candidate.read_bytes()) != expected:
                raise ValueError('Managed input snapshot integrity failure')
            return candidate
        if config is None:
            raise ValueError('Managed input resolution requires project configuration')
        from artifact_lifecycle import Lifecycle
        try:
            return Lifecycle(root, config).resolve_import(logical)[1]
        except OSError as error:
            raise ValueError('Missing managed input') from error
    path = (root / name.lstrip('/')).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Missing or escaped local capture: {name}")
    return path


def input_hashes(root, config, targets=None, locales=None):
    from input_lifecycle import imported_identity as imported_identity_for_hash
    sources = {}
    findings = []
    strict = config.get('studio', {}).get('requireExportEvidence', False)
    for locale in locales or config.get('project', {}).get('locales', ['en-US']):
        for target in targets or config.get('targets', ['iphone_6_9']):
            for card in cards_for_target(config, target):
                resolved, localized = resolve_card(config, card, target, locale)
                label = f"{locale}/{target}/{card['id']}"
                try:
                    if strict and locale != config.get('project', {}).get('defaultLocale', 'en-US'):
                        required = ['headline'] + ([] if resolved.get('layout') == 'pure_text' else ['screenshot'])
                        if any(field not in localized for field in required) and not localized.get('inheritDefault'):
                            raise ValueError("Review inherited copy/capture or assign a localized version")
                    card_scope = card.get('targets') or config.get('targets', [])
                    if strict and target.startswith('mac_') and any(t.startswith('iphone_') for t in card_scope):
                        variant = card.get('variants', {}).get(target, {})
                        if resolved.get('layout') != 'pure_text' and not variant.get('screenshot') and not variant.get('localizations', {}).get(locale, {}).get('screenshot'):
                            raise ValueError("Assign a desktop capture for the desktop composition")
                    if resolved.get('layout') != 'pure_text':
                        name = resolved.get('screenshot')
                        if name or strict:
                            path = local_asset(root, name, config)
                            sources[name.lstrip('/') if imported_identity_for_hash(name) else str(path.relative_to(root.resolve()))] = digest(path.read_bytes())
                        aux_name = resolved.get('auxiliaryScreenshot')
                        if aux_name:
                            aux_path = local_asset(root, aux_name, config)
                            sources[aux_name.lstrip('/') if imported_identity_for_hash(aux_name) else str(aux_path.relative_to(root.resolve()))] = digest(aux_path.read_bytes())
                    bg = resolved.get('customBackground', config.get('theme', {}).get('background', {}))
                    if bg.get('type') == 'image':
                        name = bg.get('imageUrl')
                        path = local_asset(root, name, config)
                        sources[name.lstrip('/') if imported_identity_for_hash(name) else str(path.relative_to(root.resolve()))] = digest(path.read_bytes())
                except ValueError as error:
                    findings.append(f"{label}: {error}")
    return sources, findings


def inspect_png(data):
    """Validate all chunks and decompressed scanlines, not just the PNG header."""
    if len(data) > MAX_IMAGE_BYTES or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError("Invalid or oversized PNG")
    offset, compressed, header, alpha, ended = 8, bytearray(), None, False, False
    while offset + 12 <= len(data):
        size = int.from_bytes(data[offset:offset + 4], 'big')
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + size
        if end > len(data):
            raise ValueError("Truncated PNG chunk")
        payload = data[offset + 8:offset + 8 + size]
        if zlib.crc32(kind + payload) & 0xffffffff != int.from_bytes(data[end - 4:end], 'big'):
            raise ValueError("Corrupt PNG checksum")
        if kind == b'IHDR':
            if header is not None or offset != 8 or size != 13:
                raise ValueError("Invalid PNG header")
            header = struct.unpack('>IIBBBBB', payload)
        elif kind == b'IDAT':
            compressed.extend(payload)
        elif kind == b'tRNS':
            alpha = True
        elif kind == b'IEND':
            ended = True
            if size or end != len(data):
                raise ValueError("Invalid PNG ending")
            break
        offset = end
    if not header or not ended or not compressed:
        raise ValueError("Incomplete PNG")
    width, height, depth, color, compression, filtering, interlace = header
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
    if not channels or not width or not height or width * height > MAX_PIXELS or compression or filtering:
        raise ValueError("Unsupported or oversized PNG")
    if depth not in (1, 2, 4, 8, 16) or (color in (2, 4, 6) and depth not in (8, 16)):
        raise ValueError("Invalid PNG bit depth")
    if interlace:
        raise ValueError("Interlaced PNG: re-export the capture as a standard PNG")
    stride = (width * channels * depth + 7) // 8 + 1
    decoder = zlib.decompressobj()
    raw = decoder.decompress(bytes(compressed), stride * height + 1)
    if len(raw) != stride * height or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("Corrupt PNG pixel data")
    if any(raw[row * stride] > 4 for row in range(height)):
        raise ValueError("Invalid PNG scanline")
    return width, height, alpha or color in (4, 6)


def inspect_capture(data):
    if data.startswith(b'\x89PNG'):
        return (*inspect_png(data)[:2], 'png')
    if len(data) > MAX_IMAGE_BYTES or not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError("Use a valid PNG or JPEG capture (up to 20 MB)")
    if not shutil.which('sips'):
        raise ValueError("JPEG decoding unavailable; import a PNG capture instead")
    with tempfile.TemporaryDirectory() as directory:
        source, decoded = Path(directory) / 'capture.jpg', Path(directory) / 'decoded.png'
        source.write_bytes(data)
        result = subprocess.run(['sips', '-s', 'format', 'png', str(source), '--out', str(decoded)], capture_output=True, timeout=15)
        if result.returncode or not decoded.exists():
            raise ValueError("Could not decode JPEG capture")
        width, height, _ = inspect_png(decoded.read_bytes())
        return width, height, 'jpeg'
