"""Normalize official ASC preview-list facts; never execute remote operations."""
import re

_DELIVERY_STATES = ('COMPLETE', 'FAILED', 'PROCESSING', 'UPLOADING')
# Apple's in-flight media states, folded into the lifecycle vocabulary.
_IN_FLIGHT_STATES = {'AWAITING_UPLOAD': 'UPLOADING', 'UPLOAD_COMPLETE': 'PROCESSING'}


def _delivery_state(attributes, field):
    state = attributes.get(field)
    if state is None:
        return None
    if not isinstance(state, dict):
        raise ValueError('Invalid ASC delivery state')
    value = state.get('state')
    if value in _DELIVERY_STATES:
        return value
    return _IN_FLIGHT_STATES.get(value, 'UNKNOWN')


def _preview_processing(attributes):
    """Combine file delivery with video transcoding.

    `assetDeliveryState` reaches COMPLETE as soon as the upload lands, while
    `videoDeliveryState` stays PROCESSING with an empty `videoUrl` until Apple
    finishes transcoding, so only the video state plus a URL establish completion.
    The deprecated asset state may be absent from API 3.7+ responses.
    """
    asset = _delivery_state(attributes, 'assetDeliveryState')
    video = _delivery_state(attributes, 'videoDeliveryState')
    url = attributes.get('videoUrl')
    if url is not None and not isinstance(url, str):
        raise ValueError('Invalid ASC video URL')
    if 'FAILED' in (asset, video):
        return 'FAILED'
    if asset not in (None, 'COMPLETE'):
        return asset
    if video is None:
        return 'UNKNOWN'
    if video != 'COMPLETE':
        return video
    return 'COMPLETE' if url else 'PROCESSING'


def _select_localization_payload(response, localization_id):
    """Select an explicit single-localization payload or entry from an aggregate `localizations[]` envelope."""
    if not isinstance(response, dict):
        raise ValueError('ASC response localization differs from the requested scope')
    if 'localizations' in response:
        if 'versionLocalizationId' in response or 'sets' in response:
            raise ValueError('Ambiguous ASC response envelope mixing top-level and aggregate localizations')
        entries = response['localizations']
        if not isinstance(entries, list):
            raise ValueError('Invalid ASC aggregate localizations list')
        matches = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError('Invalid ASC aggregate localization entry')
            vloc = entry.get('versionLocalizationId')
            eid = entry.get('id')
            if vloc is not None and eid is not None and vloc != eid:
                raise ValueError('Invalid ASC aggregate localization entry')
            resolved = vloc if vloc is not None else eid
            if resolved is not None and (not isinstance(resolved, str) or not resolved.strip()):
                raise ValueError('Invalid ASC aggregate localization entry')
            if resolved == localization_id:
                matches.append(entry)
        if not matches:
            raise ValueError('ASC response localization differs from the requested scope')
        if len(matches) > 1:
            raise ValueError('Ambiguous ASC response localization for requested scope')
        return matches[0]
    if response.get('versionLocalizationId') != localization_id:
        raise ValueError('ASC response localization differs from the requested scope')
    return response


def preview_facts(response, localization_id, remote_id):
    """Select an explicit remote resource within an executor-resolved localization.

    The executor must independently bind the localization to the publication
    target. A URL or positive dimensions cannot prove playback or image loading.
    """
    scoped = _select_localization_payload(response, localization_id)
    sets = scoped.get('sets')
    if not isinstance(sets, list):
        raise ValueError('Invalid ASC preview sets')
    matches = []
    for item in sets:
        if not isinstance(item, dict) or not isinstance(item.get('previews'), list):
            raise ValueError('Invalid ASC preview list')
        for resource in item['previews']:
            if not isinstance(resource, dict) or resource.get('type') != 'appPreviews':
                raise ValueError('Invalid ASC preview resource')
            if resource.get('id') == remote_id:
                matches.append(resource)
    if len(matches) > 1:
        raise ValueError('Duplicate ASC remote preview identity')
    if not matches:
        return {'upload': {'found': False}}
    attributes = matches[0].get('attributes')
    if not isinstance(attributes, dict):
        raise ValueError('Invalid ASC preview attributes')
    upload = {'found': True}
    checksum = attributes.get('sourceFileChecksum')
    if checksum is not None:
        if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-f]{32}', checksum):
            raise ValueError('Invalid ASC source checksum')
        upload['source_checksum'] = checksum
    result = {'upload': upload, 'processing': {'processing_state': _preview_processing(attributes)}}
    poster = {}
    time_code = attributes.get('previewFrameTimeCode')
    if time_code is not None:
        if not isinstance(time_code, str) or not re.fullmatch(r'[0-9:.]{1,32}', time_code):
            raise ValueError('Invalid ASC poster time code')
        poster['poster_frame_time_code'] = time_code
    image = attributes.get('previewFrameImage') or attributes.get('previewImage')
    if image is not None:
        if not isinstance(image, dict):
            raise ValueError('Invalid ASC poster image')
        for field in ('width', 'height'):
            value = image.get(field)
            if value is not None:
                if type(value) is not int or value < 0:
                    raise ValueError('Invalid ASC poster dimensions')
                poster['poster_' + field] = value
        if any(poster.get('poster_' + field) == 0 for field in ('width', 'height')):
            poster['poster_verified'] = False
    if poster:
        result['poster'] = poster
    return result


def media_response(plan, response, scope):
    target = plan['target']
    if target.get('kind') != 'customProductPageVersion':
        return response
    if isinstance(response, dict) and 'localizations' in response:
        raise ValueError('CPP evidence localization differs from the approved target')
    localization_fields = [response[key] for key in ('customProductPageLocalizationId', 'localizationId')
                           if key in response]
    if (target.get('cpp_localization_id') != scope['localization_id']
            or localization_fields != [scope['localization_id']] or 'versionLocalizationId' in response):
        raise ValueError('CPP evidence localization differs from the approved target')
    selected = next(asset for asset in plan['assets'] if asset['artifact_id'] == scope['artifact_id'])
    role = selected['role']
    expected_id = target['set_ids'].get(role)
    display_field = 'screenshotDisplayType' if role == 'screenshot' else 'previewType'
    expected_display = target['display_type']
    if role == 'preview' and target['target'] in ('iphone_6_9', 'iphone_6_9_landscape'):
        expected_display = 'IPHONE_67'
    bound = []
    for item in response['sets']:
        remote_set = item['set']
        relationships = remote_set.get('relationships', {})
        parent = relationships.get('appCustomProductPageLocalization', {}).get('data')
        if parent and parent.get('id') != scope['localization_id']:
            raise ValueError('Foreign CPP media set localization')
        if any(relationships.get(k, {}).get('data') for k in
               ('appStoreVersionLocalization', 'appStoreVersionExperimentTreatmentLocalization')):
            raise ValueError('Foreign CPP media set parent')
        display = remote_set.get('attributes', {}).get(display_field, '').removeprefix('APP_')
        if expected_id:
            if remote_set['id'] == expected_id and display == expected_display:
                bound.append(item)
        elif display == expected_display:
            bound.append(item)
    if len(bound) != 1:
        raise ValueError('Could not identify one matching CPP media set')
    return {**response, 'versionLocalizationId': scope['localization_id'], 'sets': bound}


def _is_asset_library_response(response, asset=None):
    if not isinstance(response, dict) or 'data' not in response or 'sets' in response:
        return False
    data = response['data']
    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    if any(
        isinstance(item, dict)
        and item.get('type') in (
            'appAssetLibraryPlacements',
            'appAssetPlacements',
            'appAssetLibraryImages',
            'appAssetLibraryVideos',
        )
        for item in items
    ):
        return True
    if isinstance(data, list) and not data:
        links = response.get('links')
        has_placement_link = (
            isinstance(links, dict)
            and isinstance(links.get('self'), str)
            and bool(_PLACEMENT_SELF_LINK_RE.search(links['self']))
        )
        if has_placement_link or (isinstance(asset, dict) and asset.get('surface') == 'asset_library'):
            return True
    return False


def _validate_cpp_localization(plan, response, scope):
    target = plan.get('target', {})
    if target.get('kind') != 'customProductPageVersion':
        return
    if isinstance(response, dict) and 'localizations' in response:
        raise ValueError('CPP evidence localization differs from the approved target')
    localization_fields = [
        response[key]
        for key in ('customProductPageLocalizationId', 'localizationId')
        if isinstance(response, dict) and key in response
    ]
    if (
        target.get('cpp_localization_id') != scope['localization_id']
        or (localization_fields and localization_fields != [scope['localization_id']])
        or (isinstance(response, dict) and 'versionLocalizationId' in response)
    ):
        raise ValueError('CPP evidence localization differs from the approved target')


def preview_observations(plan, response, scope):
    """Prepare observations from an explicit ASC executor scope, without writes."""
    from record_primitives import canonical
    import json
    if not isinstance(response, bytes) or not response:
        raise ValueError('ASC evidence must be nonempty response bytes')
    response_bytes = response
    response = json.loads(response_bytes)
    from datetime import datetime, timezone, timedelta
    import hashlib
    fields = {'target', 'artifact_id', 'localization_id', 'remote_id',
              'observed_at', 'evidence_reference'}
    if not isinstance(scope, dict) or set(scope) != fields or scope['target'] != plan['target']:
        raise ValueError('ASC executor scope differs from publication plan')
    asset = next((a for a in plan['assets'] if a['artifact_id'] == scope['artifact_id']), None)
    if not asset or asset['role'] != 'preview':
        raise ValueError('Preview artifact is outside publication scope')
    for key in ('localization_id', 'remote_id', 'evidence_reference'):
        value = scope[key]
        if (not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,256}', value)
                or value.startswith('/')
                or re.search(r'(?:https?|file):', value, re.IGNORECASE)):
            raise ValueError('ASC executor references must be sanitized identities')
    observed = datetime.fromisoformat(scope['observed_at'])
    if observed.tzinfo is None or observed > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError('ASC observation time must be timezone-aware and not in the future')
    _validate_cpp_localization(plan, response, scope)
    from asc_display_types import IOS_CREATIVE_ASSET_TARGETS
    is_creative = asset.get('surface') == 'creative_assets' or any(
        f'/{t}/' in f"/{asset.get('path', '')}" for t in IOS_CREATIVE_ASSET_TARGETS
    )
    if is_creative or _is_asset_library_response(response, asset):
        facts = creative_asset_facts(
            response,
            scope['localization_id'],
            scope['remote_id'],
            expected_role='preview',
            expected_placements=asset.get('placement_types') if is_creative else ['APP_PREVIEW'],
            expected_cpp_localization=plan['target'].get('kind') == 'customProductPageVersion',
        )
    else:
        facts = preview_facts(media_response(plan, response, scope), scope['localization_id'], scope['remote_id'])
    binding = {'plan_sha256': hashlib.sha256(canonical(plan)).hexdigest(),
               'target': plan['target'], 'artifact_id': scope['artifact_id'],
               'remote_id': scope['remote_id'], 'source': 'asc-cli',
               'observed_at': scope['observed_at'], 'evidence_reference': scope['evidence_reference'],
               'evidence_sha256': hashlib.sha256(response_bytes).hexdigest()}
    return [{**binding, 'gate': gate, 'facts': values} for gate, values in facts.items()]


video_facts = preview_facts
video_observations = preview_observations


def screenshot_facts(response, localization_id, remote_id):
    """Select an explicit remote screenshot resource within an executor-resolved localization.

    The executor must independently bind the localization to the publication
    target. A URL or positive dimensions cannot prove image display.
    """
    scoped = _select_localization_payload(response, localization_id)
    sets = scoped.get('sets')
    if not isinstance(sets, list):
        raise ValueError('Invalid ASC screenshot sets')
    matches = []
    for item in sets:
        if not isinstance(item, dict) or not isinstance(item.get('screenshots'), list):
            raise ValueError('Invalid ASC screenshot list')
        for resource in item['screenshots']:
            if not isinstance(resource, dict) or resource.get('type') != 'appScreenshots':
                raise ValueError('Invalid ASC screenshot resource')
            if resource.get('id') == remote_id:
                matches.append(resource)
    if len(matches) > 1:
        raise ValueError('Duplicate ASC remote screenshot identity')
    if not matches:
        return {'upload': {'found': False}}
    attributes = matches[0].get('attributes')
    if not isinstance(attributes, dict):
        raise ValueError('Invalid ASC screenshot attributes')
    upload = {'found': True}
    checksum = attributes.get('sourceFileChecksum')
    if checksum is not None:
        if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-f]{32}', checksum):
            raise ValueError('Invalid ASC source checksum')
        upload['source_checksum'] = checksum
    state = attributes.get('assetDeliveryState') or {}
    if not isinstance(state, dict):
        raise ValueError('Invalid ASC delivery state')
    processing = state.get('state')
    result = {'upload': upload, 'processing': {'processing_state': processing
        if processing in ('COMPLETE', 'FAILED', 'PROCESSING', 'UPLOADING') else 'UNKNOWN'}}
    image = attributes.get('imageAsset')
    if image is not None:
        if not isinstance(image, dict):
            raise ValueError('Invalid ASC screenshot image asset')
        media = {}
        for field in ('width', 'height'):
            value = image.get(field)
            if value is not None:
                if type(value) is not int or value < 0:
                    raise ValueError('Invalid ASC screenshot dimensions')
                media['image_' + field] = value
        if any(media.get('image_' + field) == 0 for field in ('width', 'height')):
            media['media_verified'] = False
        if media:
            result['media'] = media
    return result


def app_clip_header_facts(response, localization_id, remote_id):
    """Select an explicit remote appClipHeaderImages resource within an App Clip localization."""
    if not isinstance(response, dict):
        raise ValueError('Invalid ASC App Clip header response')
    loc_fields = [
        response[key]
        for key in ('appClipDefaultExperienceLocalizationId', 'localizationId')
        if key in response
    ]
    if loc_fields and any(loc != localization_id for loc in loc_fields):
        raise ValueError('ASC response localization differs from the requested scope')
    if 'versionLocalizationId' in response:
        raise ValueError('ASC response localization differs from the requested scope')
    resources = []
    if 'data' in response:
        data = response['data']
        if isinstance(data, list):
            resources.extend(data)
        elif isinstance(data, dict):
            resources.append(data)
        elif data is not None:
            raise ValueError('Invalid ASC App Clip header resource')
    elif 'images' in response:
        if not isinstance(response['images'], list):
            raise ValueError('Invalid ASC App Clip header image list')
        resources.extend(response['images'])
    else:
        raise ValueError('Invalid ASC App Clip header response')
    matches = []
    for resource in resources:
        if not isinstance(resource, dict) or resource.get('type') != 'appClipHeaderImages':
            raise ValueError('Invalid ASC App Clip header resource')
        if resource.get('id') == remote_id:
            matches.append(resource)
    if len(matches) > 1:
        raise ValueError('Duplicate ASC remote App Clip header identity')
    if not matches:
        if not loc_fields:
            raise ValueError('ASC App Clip header response must identify its localization')
        return {'upload': {'found': False}}
    matched = matches[0]
    rel_loc_id = None
    relationships = matched.get('relationships')
    if isinstance(relationships, dict):
        loc_rel = relationships.get('appClipDefaultExperienceLocalization')
        if isinstance(loc_rel, dict) and isinstance(loc_rel.get('data'), dict):
            rel_loc_id = loc_rel['data'].get('id')
    if rel_loc_id is not None and rel_loc_id != localization_id:
        raise ValueError('ASC response localization differs from the requested scope')
    if not loc_fields and rel_loc_id is None:
        raise ValueError('ASC App Clip header response must identify its localization')
    attributes = matched.get('attributes')
    if not isinstance(attributes, dict):
        raise ValueError('Invalid ASC App Clip header attributes')
    upload = {'found': True}
    checksum = attributes.get('sourceFileChecksum')
    if checksum is not None:
        if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-f]{32}', checksum):
            raise ValueError('Invalid ASC source checksum')
        upload['source_checksum'] = checksum
    state = _delivery_state(attributes, 'assetDeliveryState')
    result = {'upload': upload, 'processing': {'processing_state': state or 'UNKNOWN'}}
    image = attributes.get('imageAsset')
    if image is not None:
        if not isinstance(image, dict):
            raise ValueError('Invalid ASC App Clip header image asset')
        media = {}
        for field in ('width', 'height'):
            value = image.get(field)
            if value is not None:
                if type(value) is not int or value < 0:
                    raise ValueError('Invalid ASC App Clip header dimensions')
                media['image_' + field] = value
        if any(media.get('image_' + field) == 0 for field in ('width', 'height')):
            media['media_verified'] = False
        if media:
            result['media'] = media
    return result


_ASSET_LIBRARY_STATE_MAP = {
    'PREPARE_FOR_SUBMISSION': 'COMPLETE',
    'WAITING_FOR_REVIEW': 'COMPLETE',
    'IN_REVIEW': 'COMPLETE',
    'APPROVED': 'COMPLETE',
    'COMPLETE': 'COMPLETE',
    'AWAITING_UPLOAD': 'UPLOADING',
    'UPLOAD_COMPLETE': 'PROCESSING',
    'PROCESSING': 'PROCESSING',
    'FAILED': 'FAILED',
    'REJECTED': 'FAILED',
}
_PLACEMENT_SELF_LINK_RE = re.compile(
    r'/(?:appStoreVersionLocalizations|appCustomProductPageLocalizations|'
    r'appStoreVersionExperimentTreatmentLocalizations)/([^/?#]+)/placements\b'
)


def _normalize_asset_library_state(raw_state):
    if not isinstance(raw_state, str):
        return 'UNKNOWN'
    return _ASSET_LIBRARY_STATE_MAP.get(raw_state, 'UNKNOWN')


def creative_asset_facts(
    response,
    localization_id,
    remote_id,
    *,
    expected_role='screenshot',
    expected_placements=None,
    expected_cpp_localization=False,
):
    """Extract Asset Library placement & media facts for Header and Search Results."""
    if not isinstance(response, dict) or 'data' not in response:
        raise ValueError('Invalid ASC Asset Library placement response')
    loc_fields = [
        response[key]
        for key in (
            'versionLocalizationId',
            'customProductPageLocalizationId',
            'experimentTreatmentLocalizationId',
            'localizationId',
        )
        if key in response
    ]
    links = response.get('links')
    if not loc_fields and isinstance(links, dict) and isinstance(links.get('self'), str):
        link_match = _PLACEMENT_SELF_LINK_RE.search(links['self'])
        if link_match:
            loc_fields.append(link_match.group(1))
    if loc_fields and any(loc != localization_id for loc in loc_fields):
        raise ValueError('ASC response localization differs from the requested scope')

    data = response['data']
    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else None)
    if items is None:
        raise ValueError('Invalid ASC Asset Library placement data')
    included = response.get('included') or []
    if not isinstance(included, list):
        raise ValueError('Invalid ASC Asset Library included resources')
    included_by_key = {
        (inc.get('type'), inc.get('id')): inc
        for inc in included
        if isinstance(inc, dict) and isinstance(inc.get('type'), str) and isinstance(inc.get('id'), str)
    }

    expected_media_type = 'appAssetLibraryVideos' if expected_role == 'preview' else 'appAssetLibraryImages'
    media_rel_key = 'video' if expected_role == 'preview' else 'image'

    placement_rows = []
    direct_media_rows = []
    for resource in items:
        if not isinstance(resource, dict):
            raise ValueError('Invalid ASC Asset Library resource')
        rtype = resource.get('type')
        if rtype in ('appAssetLibraryPlacements', 'appAssetPlacements'):
            rels = resource.get('relationships') or {}
            if not isinstance(rels, dict):
                raise ValueError('Invalid ASC placement relationships')
            media_rel = (rels.get(media_rel_key) or {}).get('data') or {}
            media_id = media_rel.get('id') if isinstance(media_rel, dict) else None
            placement_rows.append((resource, rels, media_id))
        elif rtype == expected_media_type and resource.get('id') == remote_id:
            direct_media_rows.append(resource)

    seed_placements = [
        row for row in placement_rows
        if row[0].get('id') == remote_id or row[2] == remote_id
    ]
    if (direct_media_rows and seed_placements) or len(direct_media_rows) > 1:
        raise ValueError('Duplicate ASC remote creative placement identity')
    if not direct_media_rows and not seed_placements:
        if not loc_fields:
            raise ValueError('ASC creative placement response must identify its localization')
        return {'upload': {'found': False}}

    if direct_media_rows:
        if not loc_fields:
            raise ValueError('ASC creative placement response must identify its localization')
        matched_media = direct_media_rows[0]
    else:
        matched_placements = list(seed_placements)
        if (
            expected_placements is not None
            and len(set(expected_placements)) > 1
            and any(row[0].get('id') == remote_id for row in seed_placements)
        ):
            seed_media_ids = {row[2] for row in seed_placements if row[2]}
            if len(seed_media_ids) == 1:
                resolved_media_id = next(iter(seed_media_ids))
                matched_placements = [
                    row for row in placement_rows
                    if row[0].get('id') == remote_id or row[2] == resolved_media_id
                ]

        matched_media = None
        matched_loc_id = None
        seen_placement_ids = set()
        matched_media_keys = set()
        matched_placement_types = []
        for resource, rels, media_id in matched_placements:
            rtype = resource.get('type')
            placement_id = resource.get('id')
            if placement_id is not None:
                if placement_id in seen_placement_ids:
                    raise ValueError('Duplicate ASC remote creative placement identity')
                seen_placement_ids.add(placement_id)
            if expected_cpp_localization and any(
                (rels.get(foreign) or {}).get('data')
                for foreign in ('appStoreVersionLocalization', 'appStoreVersionExperimentTreatmentLocalization')
            ):
                raise ValueError('Foreign CPP media placement parent')
            attrs = resource.get('attributes') or {}
            ptype = attrs.get('placementType')
            if expected_placements and ptype and ptype not in expected_placements:
                raise ValueError(f'ASC placement type {ptype} differs from expected {expected_placements}')
            matched_placement_types.append(ptype)
            row_loc_id = None
            for rel_name in (
                'appStoreVersionLocalization',
                'appCustomProductPageLocalization',
                'appStoreVersionExperimentTreatmentLocalization',
                'localization',
            ):
                loc_data = (rels.get(rel_name) or {}).get('data')
                if isinstance(loc_data, dict) and isinstance(loc_data.get('id'), str):
                    row_loc_id = loc_data['id']
                    break
            if row_loc_id is not None:
                if matched_loc_id is not None and row_loc_id != matched_loc_id:
                    raise ValueError('ASC response localization differs from the requested scope')
                matched_loc_id = row_loc_id
            if media_id and (expected_media_type, media_id) in included_by_key:
                candidate_media = included_by_key[(expected_media_type, media_id)]
                matched_media_keys.add((expected_media_type, media_id))
            else:
                candidate_media = resource
                matched_media_keys.add((rtype, media_id or placement_id))
            matched_media = candidate_media

        if len(matched_placements) > 1:
            shared_universal_media = (
                expected_placements is not None
                and len(set(expected_placements)) > 1
                and len(matched_media_keys) == 1
                and None not in matched_placement_types
                and len(matched_placement_types) == len(set(matched_placement_types))
            )
            if not shared_universal_media:
                raise ValueError('Duplicate ASC remote creative placement identity')
        if matched_loc_id is not None and matched_loc_id != localization_id:
            raise ValueError('ASC response localization differs from the requested scope')
        if not loc_fields and matched_loc_id is None:
            raise ValueError('ASC creative placement response must identify its localization')
        if (
            expected_placements is not None
            and len(set(expected_placements)) > 1
            and not set(expected_placements).issubset(set(matched_placement_types))
        ):
            return {'upload': {'found': False}}

    attributes = matched_media.get('attributes') if isinstance(matched_media, dict) else None
    if not isinstance(attributes, dict):
        raise ValueError('Invalid ASC Asset Library media attributes')
    upload = {'found': True}
    checksum = attributes.get('sourceFileChecksum')
    if checksum is not None:
        if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-f]{32}', checksum):
            raise ValueError('Invalid ASC source checksum')
        upload['source_checksum'] = checksum

    if expected_role == 'preview':
        if 'videoDeliveryState' in attributes or 'assetDeliveryState' in attributes:
            # Creative asset videos may report null videoUrl after COMPLETE; check delivery states cleanly.
            asset_state = _delivery_state(attributes, 'assetDeliveryState')
            video_state = _delivery_state(attributes, 'videoDeliveryState')
            if 'FAILED' in (asset_state, video_state):
                proc_state = 'FAILED'
            elif asset_state not in (None, 'COMPLETE'):
                proc_state = asset_state
            elif video_state is not None:
                proc_state = video_state
            elif asset_state is not None:
                proc_state = asset_state
            else:
                proc_state = 'UNKNOWN'
        else:
            proc_state = _normalize_asset_library_state(attributes.get('state'))
        result = {'upload': upload, 'processing': {'processing_state': proc_state}}
        poster = {}
        time_code = attributes.get('previewFrameTimeCode')
        if time_code is not None:
            if not isinstance(time_code, str) or not re.fullmatch(r'[0-9:.]{1,32}', time_code):
                raise ValueError('Invalid ASC poster time code')
            poster['poster_frame_time_code'] = time_code
        raw_poster = attributes.get('previewFrameImage') or attributes.get('previewImage')
        if raw_poster is not None:
            if not isinstance(raw_poster, dict):
                raise ValueError('Invalid ASC poster image')
            image = raw_poster.get('image') if isinstance(raw_poster.get('image'), dict) else raw_poster
            for field in ('width', 'height'):
                value = image.get(field)
                if value is not None:
                    if type(value) is not int or value < 0:
                        raise ValueError('Invalid ASC poster dimensions')
                    poster['poster_' + field] = value
            if any(poster.get('poster_' + field) == 0 for field in ('width', 'height')):
                poster['poster_verified'] = False
        if poster:
            result['poster'] = poster
        return result

    state = _delivery_state(attributes, 'assetDeliveryState')
    if state is None and isinstance(attributes.get('state'), str):
        state = _normalize_asset_library_state(attributes['state'])
    result = {'upload': upload, 'processing': {'processing_state': state or 'UNKNOWN'}}
    image = attributes.get('imageAsset')
    if image is not None:
        if not isinstance(image, dict):
            raise ValueError('Invalid ASC creative image asset')
        media = {}
        for field in ('width', 'height'):
            value = image.get(field)
            if value is not None:
                if type(value) is not int or value < 0:
                    raise ValueError('Invalid ASC creative image dimensions')
                media['image_' + field] = value
        if any(media.get('image_' + field) == 0 for field in ('width', 'height')):
            media['media_verified'] = False
        if media:
            result['media'] = media
    return result


def screenshot_observations(plan, response, scope):
    """Prepare screenshot observations from an explicit ASC executor scope, without writes."""
    from record_primitives import canonical
    import json
    if not isinstance(response, bytes) or not response:
        raise ValueError('ASC evidence must be nonempty response bytes')
    response_bytes = response
    response = json.loads(response_bytes)
    from datetime import datetime, timezone, timedelta
    import hashlib
    fields = {'target', 'artifact_id', 'localization_id', 'remote_id',
              'observed_at', 'evidence_reference'}
    if not isinstance(scope, dict) or set(scope) != fields or scope['target'] != plan['target']:
        raise ValueError('ASC executor scope differs from publication plan')
    asset = next((a for a in plan['assets'] if a['artifact_id'] == scope['artifact_id']), None)
    if not asset or asset['role'] != 'screenshot':
        raise ValueError('Screenshot artifact is outside publication scope')
    for key in ('localization_id', 'remote_id', 'evidence_reference'):
        value = scope[key]
        if (not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,256}', value)
                or value.startswith('/')
                or re.search(r'(?:https?|file):', value, re.IGNORECASE)):
            raise ValueError('ASC executor references must be sanitized identities')
    observed = datetime.fromisoformat(scope['observed_at'])
    if observed.tzinfo is None or observed > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError('ASC observation time must be timezone-aware and not in the future')
    _validate_cpp_localization(plan, response, scope)
    from asc_display_types import IOS_CREATIVE_ASSET_TARGETS
    is_app_clip = asset.get('surface') == 'app_clip_header' or '/app_clip_header/' in f"/{asset.get('path', '')}"
    is_creative = asset.get('surface') == 'creative_assets' or any(
        f'/{t}/' in f"/{asset.get('path', '')}" for t in IOS_CREATIVE_ASSET_TARGETS
    )
    if is_app_clip:
        facts = app_clip_header_facts(response, scope['localization_id'], scope['remote_id'])
    elif is_creative or _is_asset_library_response(response, asset):
        facts = creative_asset_facts(
            response,
            scope['localization_id'],
            scope['remote_id'],
            expected_role='screenshot',
            expected_placements=asset.get('placement_types') if is_creative else ['APP_SCREENSHOT'],
            expected_cpp_localization=plan['target'].get('kind') == 'customProductPageVersion',
        )
    else:
        facts = screenshot_facts(media_response(plan, response, scope), scope['localization_id'], scope['remote_id'])
    binding = {'plan_sha256': hashlib.sha256(canonical(plan)).hexdigest(),
               'target': plan['target'], 'artifact_id': scope['artifact_id'],
               'remote_id': scope['remote_id'], 'source': 'asc-cli',
               'observed_at': scope['observed_at'], 'evidence_reference': scope['evidence_reference'],
               'evidence_sha256': hashlib.sha256(response_bytes).hexdigest()}
    return [{**binding, 'gate': gate, 'facts': values} for gate, values in facts.items()]
