"""Local ASC handoffs bound to immutable archives and actual Git commits."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess


def check_remote_target(target, delivery, config=None):
    if not isinstance(target, dict):
        raise ValueError('Explicit ASC app, version resource and platform are required')
    kind = target.get('kind', 'appStoreVersion')
    if kind == 'customProductPageVersion':
        fields = ('app_id', 'page_id', 'page_version_id', 'cpp_localization_id', 'platform',
                  'locale', 'target', 'plan_digest', 'display_type')
        if target.get('platform') != 'IOS' or 'version_id' in target:
            raise ValueError('Invalid CPP publication target')
        from asc_display_types import IOS_SCREENSHOT_TYPES
        if target.get('display_type') != IOS_SCREENSHOT_TYPES.get(target.get('target')):
            raise ValueError('CPP display type does not match device')
        sets = target.get('set_ids')
        if (not isinstance(sets, dict) or set(sets) - {'screenshot', 'preview'} or
                any(not isinstance(v, str) or not v.strip() for v in sets.values())):
            raise ValueError('Invalid CPP media set bindings')
        if not re.fullmatch(r'[0-9a-f]{64}', str(target.get('plan_digest', ''))):
            raise ValueError('CPP publication requires the reviewed plan digest')
    elif kind == 'appStoreVersion' and not {'page_id', 'page_version_id', 'cpp_localization_id'}.intersection(target):
        fields = ('app_id', 'version_id', 'platform')
    else:
        raise ValueError('Unknown or mixed publication target')
    if any(not isinstance(target.get(key), str) or not target[key].strip() for key in fields):
        raise ValueError('Explicit ASC app, version resource and platform are required')
    if not isinstance(target.get('bundle_id'), str) or not target['bundle_id'].strip():
        raise ValueError('Remote target requires explicit bundle_id')
    if target['platform'] != delivery['target']['platform']:
        raise ValueError('Remote platform does not match the approved delivery')
    expected_bundle_id = None
    if config and isinstance(config, dict):
        expected_bundle_id = config.get('project', {}).get('bundleId')
    if not expected_bundle_id and isinstance(delivery, dict):
        if isinstance(delivery.get('config'), dict):
            expected_bundle_id = delivery['config'].get('project', {}).get('bundleId')
        elif delivery.get('local_path'):
            recipe_cfg = Path(delivery['local_path']) / 'recipe' / 'config.json'
            if recipe_cfg.is_file():
                try:
                    expected_bundle_id = json.loads(recipe_cfg.read_text()).get('project', {}).get('bundleId')
                except (json.JSONDecodeError, OSError) as error:
                    raise ValueError(f'Invalid delivery recipe configuration: {error}') from error
    if expected_bundle_id and target['bundle_id'] != expected_bundle_id:
        raise ValueError('Remote target bundle identifier does not match configuration')


def publication_assets(manifest, config, package=None, prefix='', target=None):
    assets = []
    selected = manifest['assets']
    if target and target.get('kind') == 'customProductPageVersion':
        from record_primitives import safe_id
        locale, device = safe_id(target['locale']), safe_id(target['target'])
        indexed = {a['artifact_id']: a for a in selected}
        selected = []
        ordered = target.get('ordered_assets')
        if not isinstance(ordered, list) or not ordered:
            raise ValueError('CPP target requires ordered sealed media')
        used = set()
        for item in ordered:
            asset = indexed.get(item['artifactId'])
            if (not asset or asset['artifact_id'] in used or item['sha256'] != asset['sha256']
                    or asset['role'] != item['role'] or asset['role'] not in ('preview', 'screenshot')):
                raise ValueError('CPP selection differs from sealed assets')
            if asset['role'] == 'screenshot' and not asset['path'].startswith(f'media/{locale}/{device}/'):
                raise ValueError('CPP screenshot belongs to another locale or device')
            if asset['role'] == 'preview' and not asset['path'].startswith(f'media/{locale}/{device}/'):
                # Legacy unscoped previews can only identify a single project locale and device.
                scoped_locale = asset['path'].startswith(f'media/{locale}/preview/')
                single_locale = (asset['path'].startswith('media/preview/')
                                 and config.get('project', {}).get('locales') == [locale])
                if config.get('targets') != [device] or not (scoped_locale or single_locale):
                    raise ValueError('CPP preview needs an unambiguous sealed locale and device')
            used.add(asset['artifact_id'])
            selected.append(asset)
    for asset in selected:
        metadata = {key: asset[key] for key in ('path', 'artifact_id', 'role', 'sha256')}
        metadata['path'] = prefix + asset['path']
        if asset['role'] == 'screenshot' and '/app_clip_header/' in f"/{asset['path']}":
            metadata['surface'] = 'app_clip_header'
        if package is not None:
            with (package / asset['path']).open('rb') as stream:
                metadata['source_checksum'] = hashlib.file_digest(stream, 'md5').hexdigest()
        if asset['role'] == 'preview':
            time_code = config.get('previewVideo', {}).get('posterFrameTimeCode')
            parts = asset['path'].split('/')
            # Check target-scoped preview path: media/<locale>/<target>/preview/app_preview.mp4
            if len(parts) >= 5 and parts[0] == 'media' and parts[3] == 'preview':
                p_locale, p_target = parts[1], parts[2]
                l_cfg = config.get('localizations', {}).get(p_locale, {})
                l_pv = l_cfg.get('previewVideo') if isinstance(l_cfg, dict) else None
                if isinstance(l_pv, dict) and 'posterFrameTimeCode' in l_pv:
                    time_code = l_pv['posterFrameTimeCode']
                g_t = config.get('previewVideo', {}).get('targets', {}).get(p_target, {})
                if isinstance(g_t, dict) and 'posterFrameTimeCode' in g_t:
                    time_code = g_t['posterFrameTimeCode']
                if isinstance(l_pv, dict):
                    l_t = l_pv.get('targets', {}).get(p_target, {})
                    if isinstance(l_t, dict) and 'posterFrameTimeCode' in l_t:
                        time_code = l_t['posterFrameTimeCode']
            else:
                for locale, l_cfg in config.get('localizations', {}).items():
                    if isinstance(l_cfg, dict) and f'/{locale}/' in f"/{asset['path']}":
                        if isinstance(l_cfg.get('previewVideo'), dict) and 'posterFrameTimeCode' in l_cfg['previewVideo']:
                            time_code = l_cfg['previewVideo']['posterFrameTimeCode']
            metadata['poster_frame_time_code'] = time_code
        assets.append(metadata)
    return assets


def asc_delivery_guidance(manifest, config, delivery_target=None, upload_method=None):
    """Build per-target ASC handoff guidance (Asset Library, iPhone Duo, App Clip)."""
    from asc_display_types import APP_CLIP_TARGETS, IPHONE_DUO_TARGETS, asc_upload_spec
    publishing = config.get('publishing', {}) or {}
    platform = (delivery_target or {}).get('platform') if isinstance(delivery_target, dict) else None
    plat_cfg = {}
    if platform and isinstance(publishing.get('platforms'), dict):
        for k, v in publishing['platforms'].items():
            if isinstance(k, str) and k.upper() == platform.upper() and isinstance(v, dict):
                plat_cfg = v
                break
    effective_method = upload_method or plat_cfg.get('uploadMethod') or publishing.get('uploadMethod')

    seen = {}
    for asset in manifest.get('assets', []):
        role = asset.get('role')
        if role not in ('screenshot', 'preview'):
            continue
        parts = asset.get('path', '').split('/')
        inferred_targets = []
        if len(parts) >= 5 and parts[0] == 'media' and parts[3] == 'preview':
            inferred_targets = [parts[2]]
        elif (
            (len(parts) >= 4 and parts[0] == 'media' and parts[2] == 'preview')
            or (len(parts) == 3 and parts[0] == 'media' and parts[1] == 'preview')
        ):
            from asc_display_types import APP_PREVIEW_SPECS, target_platform
            candidate_targets = (
                list(delivery_target['targets'])
                if isinstance(delivery_target, dict) and isinstance(delivery_target.get('targets'), list) and delivery_target['targets']
                else [
                    t for t in config.get('targets', [])
                    if not platform or target_platform(t) == platform.upper()
                ]
            )
            inferred_targets = [t for t in candidate_targets if t in APP_PREVIEW_SPECS]
        elif len(parts) >= 4 and parts[0] == 'media' and parts[2] != 'preview':
            inferred_targets = [parts[2]]
        elif isinstance(delivery_target, dict) and isinstance(delivery_target.get('targets'), list) and len(delivery_target['targets']) == 1:
            inferred_targets = [delivery_target['targets'][0]]
        elif len(config.get('targets', [])) == 1:
            inferred_targets = [config['targets'][0]]
        for target_name in inferred_targets:
            key = (target_name, role)
            if key not in seen:
                spec = asc_upload_spec(target_name, role, upload_method=effective_method)
                seen[key] = {'target': target_name, 'role': role, **spec}
    entries = list(seen.values())
    if effective_method is None and not any(
        e['target'] in IPHONE_DUO_TARGETS or e['target'] in APP_CLIP_TARGETS or e['role'] == 'preview'
        for e in entries
    ):
        return None
    return {'upload_method': effective_method or 'auto', 'targets': entries}


def committed_archive(root, package, commit, manifest, archive_path=None):
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit):
        raise ValueError('Archive commit must be a full hexadecimal commit identity')
    root = Path(root).resolve(); package = Path(package).resolve()
    from delivery_lifecycle import relative_name
    if archive_path is None:
        if not package.is_relative_to(root):
            raise ValueError('Git archive must be inside the repository')
        relative = package.relative_to(root).as_posix()
    else:
        relative = relative_name(archive_path)
    def blob(name):
        result = subprocess.run(['git', '-C', str(root), 'show', f'{commit}:{name}'], capture_output=True)
        if result.returncode:
            raise ValueError('Archive is not persisted at the specified Git commit')
        return result.stdout
    from record_primitives import digest
    manifest_bytes = blob(relative + '/manifest.json')
    if hashlib.sha256(manifest_bytes).hexdigest() != digest(package / 'manifest.json'):
        raise ValueError('Git archive manifest differs from sealed delivery')
    for record in manifest['files']:
        data = blob(relative + '/' + record['path'])
        if data.startswith(b'version https://git-lfs.github.com/spec/v1\n'):
            pointer = re.fullmatch(rb'version https://git-lfs.github.com/spec/v1\noid sha256:([0-9a-f]{64})\nsize ([0-9]+)\n?', data)
            if (not pointer or pointer[1].decode() != record['sha256']
                    or int(pointer[2]) != record['size_bytes']):
                raise ValueError('Git LFS pointer differs from sealed archive manifest')
            continue
        if len(data) != record['size_bytes'] or hashlib.sha256(data).hexdigest() != record['sha256']:
            raise ValueError('Git archive media or recipe integrity failure')
    return relative


def inspect_portable_publication(project_root, publication_dir, *, max_age_seconds=86400, archive_root_error: str | None = None):
    """Inspect a committed portable publication directory without requiring the producer workspace."""
    from datetime import datetime, timedelta, timezone
    from configuration_layers import _read_regular
    from delivery_lifecycle import relative_name, verify_archive
    from record_primitives import canonical
    from remote_observations import FACTS, SOURCES, evaluate_publication_gates, validate_observation_facts

    root = Path(project_root).resolve()
    pub_dir = Path(publication_dir)
    if pub_dir.is_symlink() or pub_dir.resolve() != pub_dir:
        raise ValueError('Portable publication directory cannot be symlinked')
    plan_file = pub_dir / 'plan.json'
    if not plan_file.is_file():
        raise ValueError('Portable publication plan.json is missing')
    plan = json.loads(_read_regular(plan_file))
    plan_hash = hashlib.sha256(canonical(plan)).hexdigest()
    publication_id = plan.get('id')
    if not isinstance(publication_id, str) or not publication_id:
        raise ValueError('Portable publication plan requires an id')

    # Verify content anchored on manifest_sha256 in the checked-out repository tree.
    archive_rel = relative_name(plan.get('archive_path') or '')
    media_mode = (plan.get('archive_policy') or {}).get('mediaMode') or (plan.get('retrieval_proof') or {}).get('media_mode')
    content_verified = False
    descriptor_verified = False
    errors = []
    archive_commit = plan.get('archive_commit')
    archive_commit_present = False
    if archive_root_error is not None:
        errors.append(archive_root_error)
    else:
        raw_archive_path = root / archive_rel
        cur = raw_archive_path
        while cur != root and cur != cur.parent:
            if cur.is_symlink():
                raise ValueError('Portable publication archive path cannot contain symlinks')
            cur = cur.parent
        archive_path = raw_archive_path.resolve()
        if archive_path != raw_archive_path or not archive_path.is_relative_to(root):
            raise ValueError('Portable publication archive path escapes repository root')

        if media_mode == 'external':
            descriptor_file = archive_path / 'external.json'
            manifest_file = archive_path / 'archive' / 'manifest.json'
            recipe_file = archive_path / 'archive' / 'recipe' / 'config.json'
            if descriptor_file.is_file() and manifest_file.is_file():
                try:
                    desc_sha = hashlib.sha256(_read_regular(descriptor_file)).hexdigest()
                    man_sha = hashlib.sha256(_read_regular(manifest_file)).hexdigest()
                    if desc_sha != plan.get('descriptor_sha256') or man_sha != plan.get('manifest_sha256'):
                        errors.append('Committed external descriptor or manifest differs from plan')
                    else:
                        manifest = json.loads(_read_regular(manifest_file))
                        config_record = next((item for item in manifest.get('files', [])
                                              if item.get('path') == 'recipe/config.json'), None)
                        if (not recipe_file.is_file() or not config_record
                                or hashlib.sha256(_read_regular(recipe_file)).hexdigest() != config_record.get('sha256')):
                            errors.append('Committed external recipe differs from sealed archive')
                        else:
                            recipe_cfg = json.loads(_read_regular(recipe_file))
                            expected_assets = publication_assets(manifest, recipe_cfg, target=plan.get('target'))
                            actual_assets = plan.get('assets')
                            if (not isinstance(actual_assets, list)
                                    or any(not isinstance(asset, dict)
                                           or not isinstance(asset.get('source_checksum'), str)
                                           or not re.fullmatch('[0-9a-f]{32}', asset['source_checksum'])
                                           for asset in actual_assets)
                                    or [{key: value for key, value in asset.items() if key != 'source_checksum'}
                                        for asset in actual_assets] != expected_assets):
                                errors.append('External publication assets differ from sealed archive')
                            else:
                                descriptor_verified = True
                except (ValueError, OSError) as err:
                    errors.append(str(err))
            else:
                errors.append('Committed external descriptor is missing')
        else:
            if (archive_path / 'manifest.json').is_file():
                try:
                    verify_archive(archive_path, plan.get('manifest_sha256'))
                    manifest = json.loads(_read_regular(archive_path / 'manifest.json'))
                    recipe_cfg = json.loads(_read_regular(archive_path / 'recipe' / 'config.json'))
                    rel_prefix = archive_rel + '/' if archive_rel and not archive_rel.endswith('/') else archive_rel
                    expected_assets = publication_assets(manifest, recipe_cfg, archive_path, rel_prefix, plan.get('target'))
                    if plan.get('assets') != expected_assets:
                        errors.append('Publication assets differ from sealed archive')
                    else:
                        content_verified = True
                except (ValueError, OSError) as err:
                    errors.append(str(err))
            else:
                errors.append('Committed release archive manifest is missing')

        if isinstance(archive_commit, str) and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', archive_commit):
            cat = subprocess.run(['git', '-C', str(root), 'cat-file', '-e', f'{archive_commit}^{{commit}}'],
                                 capture_output=True)
            archive_commit_present = (cat.returncode == 0)

    # Check exported sanitized upload approvals.
    approvals = []
    approvals_dir = pub_dir / 'approvals'
    if approvals_dir.is_dir():
        for app_path in sorted(approvals_dir.glob('*.json')):
            item = json.loads(_read_regular(app_path))
            if (item.get('stage') == 'upload'
                    and item.get('publication_id') == publication_id
                    and item.get('plan_sha256') == plan_hash
                    and item.get('target') == plan.get('target')
                    and isinstance(item.get('authorization_reference_sha256'), str)
                    and re.fullmatch(r'[0-9a-f]{64}', item['authorization_reference_sha256'])):
                approvals.append(item)

    # Reduce exported observations.
    raw_obs = []
    obs_dir = pub_dir / 'observations'
    cutoff_future = datetime.now(timezone.utc) + timedelta(minutes=5)
    if obs_dir.is_dir():
        for obs_path in sorted(obs_dir.glob('*.json')):
            obs = json.loads(_read_regular(obs_path))
            if not isinstance(obs, dict):
                errors.append(f'Exported observation {obs_path.name} must be a JSON object')
                continue
            if obs.get('publication_id') == publication_id and obs.get('plan_sha256') == plan_hash:
                label = obs.get('id') or obs_path.name
                if obs.get('target') != plan.get('target'):
                    errors.append(f'Exported observation {label} target differs from publication plan')
                    continue
                gate = obs.get('gate')
                if not isinstance(gate, str) or gate not in FACTS:
                    errors.append(f'Exported observation {label} has unknown gate')
                    continue
                source = obs.get('source')
                if not isinstance(source, str) or source not in SOURCES:
                    errors.append(f'Exported observation {label} has unknown source')
                    continue
                try:
                    validate_observation_facts(gate, obs.get('facts'))
                except ValueError as err:
                    errors.append(f'Exported observation {label} has invalid facts: {err}')
                    continue
                observed_at = obs.get('observed_at')
                if not isinstance(observed_at, str):
                    errors.append(f'Exported observation {label} has invalid observed_at')
                    continue
                try:
                    observed_dt = datetime.fromisoformat(observed_at)
                except ValueError:
                    errors.append(f'Exported observation {label} has invalid observed_at')
                    continue
                if observed_dt.tzinfo is None or observed_dt > cutoff_future:
                    errors.append(
                        f'Exported observation {label} observed_at must be timezone-aware and not in the future'
                    )
                    continue
                raw_obs.append(obs)
    obs_by_id = {item['id']: item for item in raw_obs if isinstance(item.get('id'), str) and item['id']}
    superseded = set()
    valid_obs = []
    for item in raw_obs:
        label = item.get('id') or 'observation'
        item_supersedes = item.get('supersedes', [])
        if (not isinstance(item_supersedes, list)
                or any(not isinstance(sid, str) or not sid for sid in item_supersedes)
                or len(set(item_supersedes)) != len(item_supersedes)):
            errors.append(f'Exported observation {label} has invalid supersedes list')
            continue
        item_dt = datetime.fromisoformat(item['observed_at'])
        scope_ok = True
        for sid in item_supersedes:
            prior = obs_by_id.get(sid)
            if (prior is None
                    or prior.get('artifact_id') != item.get('artifact_id')
                    or prior.get('gate') != item.get('gate')
                    or prior.get('plan_sha256') != item.get('plan_sha256')
                    or prior.get('publication_id') != item.get('publication_id')):
                errors.append(f'Exported observation {label} supersession crosses observation scope')
                scope_ok = False
                break
            if datetime.fromisoformat(prior['observed_at']) > item_dt:
                errors.append(f'Exported observation {label} supersession cannot use an older observation')
                scope_ok = False
                break
        if not scope_ok:
            continue
        superseded.update(item_supersedes)
        valid_obs.append(item)
    active = [o for o in valid_obs if o.get('id') not in superseded]
    gates = evaluate_publication_gates(plan.get('assets', []), active, max_age_seconds=max_age_seconds)

    statuses = {g['status'] for g in gates}
    archive_ok = content_verified or (media_mode == 'external' and descriptor_verified)
    approved = bool(approvals)
    if 'CONFLICT' in statuses:
        overall = 'CONFLICT'
    elif 'FAIL' in statuses or not archive_ok:
        overall = 'FAIL'
    elif statuses == {'PASS'} and approved and content_verified:
        overall = 'PASS'
    else:
        overall = 'UNKNOWN'

    return {
        'publication_id': publication_id,
        'delivery_id': plan.get('delivery_id'),
        'plan_sha256': plan_hash,
        'manifest_sha256': plan.get('manifest_sha256'),
        'source_mode': 'portable-publication',
        'status': overall,
        'remote_verified': overall == 'PASS',
        'remote_write': False,
        'archive_verified': content_verified,
        'content_verified': content_verified,
        'descriptor_verified': descriptor_verified if media_mode == 'external' else None,
        'retrieval_verified': content_verified,
        'archive_commit': archive_commit,
        'archive_commit_present': archive_commit_present,
        'upload_approval': 'approved' if approved else 'pending',
        'historical_approval_verified': approved,
        'approvals': approvals,
        'gates': gates,
        'max_age_seconds': max_age_seconds,
        'errors': errors,
    }


class PublicationOperations:
    def list_publications(self, limit=20, cursor=None):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Record list limit must be an integer between 1 and 100')
        from record_primitives import safe_id

        by_id = {}
        workspace_pub_dir = self.paths.workspace / 'records' / 'publications'
        if workspace_pub_dir.is_dir():
            for plan_file in sorted(workspace_pub_dir.glob('*/plan.json')):
                record = self._read('publications', plan_file.parent.name, 'plan')
                by_id[record['id']] = {
                    key: record[key]
                    for key in ('id', 'created_at', 'delivery_id', 'target', 'archive_commit')
                }
        has_workspace = bool(by_id)
        if self.paths.publications.is_dir():
            for plan_file in sorted(self.paths.publications.glob('*/plan.json')):
                try:
                    data = json.loads(plan_file.read_text())
                    pid = data.get('id')
                    if pid and pid not in by_id:
                        by_id[pid] = {
                            'id': pid,
                            'created_at': data.get('created_at'),
                            'delivery_id': data.get('delivery_id'),
                            'target': data.get('target'),
                            'archive_commit': data.get('archive_commit'),
                            'source': 'portable-publication',
                        }
                except (ValueError, OSError):
                    continue
        rows = list(by_id.values())
        rows.sort(key=lambda row: (row.get('created_at') or '', row['id']), reverse=True)
        if cursor is not None:
            cursor = safe_id(cursor)
            positions = [index for index, row in enumerate(rows) if row['id'] == cursor]
            if not positions:
                raise ValueError('Record list cursor is not a known identity')
            rows = rows[positions[0] + 1:]
        selected = rows[:limit]
        next_cursor = selected[-1]['id'] if len(rows) > limit else None
        return {
            'publications': selected,
            'next_cursor': next_cursor,
            'source': 'workspace' if has_workspace else 'portable-publication',
        }

    def _require_retrieval_proof(self, plan):
        proof = plan.get('retrieval_proof')
        from archive_policy import require_retrieval
        require_retrieval({'archivePolicy': plan.get('archive_policy')}, proof)
        if (not isinstance(proof, dict) or proof.get('retrieval_verified') is not True
                or proof.get('package_verified') is not True or proof.get('recipe_verified') is not True
                or proof.get('provenance_verified') is not True
                or proof.get('media_mode') not in ('git', 'lfs', 'external', 'local')):
            raise ValueError('Publication retrieval proof is missing or mismatched')
        if proof.get('media_mode') in ('git', 'lfs'):
            if ((proof.get('media_mode') == 'lfs' and not plan.get('archive_remote'))
                    or proof.get('remote_name') != plan.get('archive_remote')
                    or proof.get('source_scope') != ('configured-remote' if plan.get('archive_remote') else 'local-repository')
                    or any(proof.get(key) != plan.get(key) for key in ('archive_commit', 'archive_path', 'manifest_sha256'))):
                raise ValueError('Publication retrieval proof is missing or mismatched')
        elif proof.get('media_mode') == 'local':
            if any(proof.get(key) != plan.get(key) for key in ('archive_commit', 'archive_path', 'manifest_sha256')):
                raise ValueError('Publication retrieval proof is missing or mismatched')
        elif proof.get('media_mode') == 'external' and (
                proof.get('descriptor_sha256') != plan.get('descriptor_sha256')
                or proof.get('backend') != plan.get('backend')
                or proof.get('provenance_verified') is not True):
            raise ValueError('External publication retrieval proof is mismatched')

    def _archive_repository(self, name=None):
        if name is None:
            return self.paths.project
        from configuration_layers import load
        layers = load(self.paths.project, self.config_path)
        repository = (layers.local_config or {}).get('archiveRepositories', {}).get(name)
        if repository is None:
            raise ValueError('Named archive repository has no host-local access configuration')
        root = Path(repository['root'])
        if root.resolve() != root or not root.is_dir():
            raise ValueError('Archive repository is missing or symlinked')
        result = subprocess.run(['git', '-C', str(root), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
        if result.returncode or Path(result.stdout.strip()).resolve() != root:
            raise ValueError('Archive repository must be an explicit Git worktree root')
        return root

    def _generate_local_delivery(self, publication_id, delivery_id, target, manifest, package):
        import shutil
        from record_primitives import now, digest
        local_dir = self.paths.publications / publication_id / 'local_delivery'
        manifest_file = local_dir / 'manifest.json'
        receipt_file = local_dir / 'receipt.json'
        expected_manifest_sha = manifest.get('manifest_sha256') or digest(package / 'manifest.json')

        declared_files = [f for f in (manifest.get('files') or manifest.get('assets', []))
                          if f.get('path') not in ('manifest.json', 'receipt.json')]

        if manifest_file.exists() and receipt_file.exists():
            if digest(manifest_file) != expected_manifest_sha:
                raise ValueError('Existing local delivery manifest differs from sealed delivery')
            receipt_data = json.loads(receipt_file.read_text())
            if receipt_data.get('status') != 'PASS' or receipt_data.get('delivery_id') != delivery_id:
                raise ValueError('Existing local delivery receipt is invalid')
            for item in declared_files:
                rel_path = item['path']
                dst = local_dir / rel_path
                if not dst.is_file() or digest(dst) != item['sha256']:
                    raise ValueError(f'Existing local delivery file missing or corrupted: {rel_path}')
            return local_dir

        try:
            local_dir.mkdir(parents=True, exist_ok=True)
            for item in declared_files:
                rel_path = item['path']
                src = package / rel_path
                dst = local_dir / rel_path
                if src.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                    if digest(dst) != item['sha256']:
                        raise ValueError(f'Copied local delivery file failed hash verification: {rel_path}')
                else:
                    raise ValueError(f'Sealed package missing declared file: {rel_path}')

            manifest_file.write_text(json.dumps(manifest, indent=2))
            receipt = {
                'schema_version': 1,
                'publication_id': publication_id,
                'delivery_id': delivery_id,
                'manifest_sha256': expected_manifest_sha,
                'verified_at': now(),
                'status': 'PASS',
                'target': target,
                'media_mode': 'local',
                'assets_count': len(manifest.get('assets', [])),
                'files_verified': True,
                'offline_validation': {
                    'package_verified': True,
                    'recipe_verified': True,
                    'provenance_verified': True,
                }
            }
            receipt_file.write_text(json.dumps(receipt, indent=2))
            return local_dir
        except Exception:
            if local_dir.exists():
                shutil.rmtree(local_dir, ignore_errors=True)
            raise

    def plan_publication(self, delivery_id, archive_commit=None, remote_target=None, archive_remote=None,
                         *, archive_repository=None, archive_path=None, local_delivery=False, upload_method=None):
        from record_primitives import canonical, identifier
        from delivery_lifecycle import verify_archive
        with self.transaction():
            delivery = self._read('deliveries', delivery_id)
            package = self.delivery_path(delivery)
            verify_archive(package, delivery['manifest_sha256'])
            manifest = json.loads((package / 'manifest.json').read_text())
            config = json.loads((package / 'recipe/config.json').read_text())
            check_remote_target(remote_target, delivery, config)
            del_policy = delivery.get('archive_policy') or {}
            is_local = del_policy.get('mediaMode') == 'local'
            if (local_delivery or archive_commit == 'local') and not is_local:
                raise ValueError('Local delivery requires a local archive policy')
            if not is_local:
                if not archive_commit:
                    raise ValueError('Archive commit is required for git/lfs publication')
                repository = self._archive_repository(archive_repository)
                if archive_repository is not None:
                    if archive_path is None:
                        raise ValueError('Named archive repository requires an explicit archive path')
                    relative = committed_archive(repository, package, archive_commit, manifest, archive_path)
                else:
                    if archive_path is not None:
                        raise ValueError('Explicit archive path requires a named archive repository')
                    original = Path(delivery['local_path'])
                    if not original.is_relative_to(self.paths.project):
                        raise ValueError('Original Git archive location must be inside the repository')
                    relative = committed_archive(repository, package, archive_commit, manifest,
                                                 original.relative_to(self.paths.project).as_posix())
                from delivery_lifecycle import verify_git_archive
                retrieval = verify_git_archive(repository, archive_commit, relative, delivery['manifest_sha256'], archive_remote)
                from archive_policy import require_retrieval
                archive_policy = require_retrieval(config, retrieval)
                if delivery.get('archive_policy') != archive_policy:
                    raise ValueError('Delivery archive policy differs from retrieved recipe')
            else:
                commit_id = archive_commit if (isinstance(archive_commit, str) and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', archive_commit)) else 'local'
                original = Path(delivery['local_path'])
                relative = original.relative_to(self.paths.project).as_posix() if original.is_relative_to(self.paths.project) else str(original)
                archive_policy = {'schema_version': 1, 'mediaMode': 'local'}
                retrieval = {
                    **verify_archive(package, delivery['manifest_sha256']),
                    'retrieval_verified': True,
                    'archive_commit': commit_id,
                    'archive_path': relative,
                    'media_mode': 'local',
                    'manifest_sha256': delivery['manifest_sha256'],
                    'source_scope': 'local-filesystem',
                    'remote_name': None,
                    'proof': 'Local sealed delivery package verified on disk without Git tracking'
                }
                from archive_policy import require_retrieval
                require_retrieval(config, retrieval)
                archive_commit = commit_id

            rel_prefix = relative + '/' if relative and not relative.endswith('/') else relative
            assets = publication_assets(manifest, config, package, rel_prefix, remote_target)
            identity = identifier()
            body = {'id': identity, 'delivery_id': delivery_id, 'target': remote_target,
                    'archive_commit': archive_commit, 'archive_remote': archive_remote, 'manifest_sha256': delivery['manifest_sha256'],
                    'archive_policy': archive_policy,
                    'archive_path': relative, 'retrieval_proof': retrieval, 'assets': assets, 'executor': 'official-asc-plugin',
                    'remote_write': False, 'required_actions': ['Resolve and confirm version localization resources',
                        'Obtain explicit upload approval for this plan hash', 'Execute through the official ASC plugin',
                        'Record processing, media and poster observations separately'],
                    'idempotency_key': hashlib.sha256(canonical({'delivery': delivery['manifest_sha256'], 'target': remote_target})).hexdigest()}
            if archive_repository is not None:
                body['archive_repository'] = archive_repository
            guidance = asc_delivery_guidance(manifest, config, delivery.get('target'), upload_method=upload_method)
            if guidance is not None:
                body['asc_guidance'] = guidance
            result = self._record('publications', body, 'plan')
            if is_local:
                self._generate_local_delivery(identity, delivery_id, remote_target, manifest, package)
            return result

    def _verify_publication_archive(self, plan):
        from delivery_lifecycle import verify_archive, check_delivery_manifest
        self._require_retrieval_proof(plan)
        delivery = self._read('deliveries', plan['delivery_id'])
        if plan.get('archive_policy') != delivery.get('archive_policy'):
            raise ValueError('Publication archive policy differs from sealed delivery')
        check_remote_target(plan.get('target'), delivery)
        package = None
        if delivery['manifest_sha256'] != plan['manifest_sha256']:
            raise ValueError('Publication manifest differs from approved delivery')
        if plan['retrieval_proof']['media_mode'] == 'external':
            saved = self._read('external-archives', plan['external_archive_id'])
            if (saved['delivery_id'] != delivery['id'] or saved['backend'] != plan['backend']
                    or saved['descriptor_sha256'] != plan['descriptor_sha256']
                    or saved['manifest_sha256'] != plan['manifest_sha256']):
                raise ValueError('External archive identity differs from publication plan')
            result = subprocess.run(['git', '-C', str(self.paths.project), 'show',
                plan['archive_commit'] + ':' + plan['archive_path'] + '/external.json'], capture_output=True)
            if result.returncode or hashlib.sha256(result.stdout).hexdigest() != plan['descriptor_sha256']:
                raise ValueError('Committed external descriptor differs from approved archive')
            manifest_result = subprocess.run(['git', '-C', str(self.paths.project), 'show',
                plan['archive_commit'] + ':' + plan['archive_path'] + '/archive/manifest.json'], capture_output=True)
            if (manifest_result.returncode
                    or hashlib.sha256(manifest_result.stdout).hexdigest() != delivery['manifest_sha256']):
                raise ValueError('Committed external manifest differs from approved archive')
            manifest = json.loads(manifest_result.stdout)
            check_delivery_manifest(manifest, delivery)
            config_result = subprocess.run(['git', '-C', str(self.paths.project), 'show',
                plan['archive_commit'] + ':' + plan['archive_path'] + '/archive/recipe/config.json'], capture_output=True)
            config_record = next((item for item in manifest['files'] if item['path'] == 'recipe/config.json'), None)
            if (config_result.returncode or not config_record
                    or hashlib.sha256(config_result.stdout).hexdigest() != config_record['sha256']):
                raise ValueError('Committed external recipe differs from sealed archive')
            config = json.loads(config_result.stdout)
            expected_assets = publication_assets(manifest, config, target=plan["target"])
            actual_assets = plan.get('assets')
            if (not isinstance(actual_assets, list) or any(not isinstance(asset, dict)
                    or not isinstance(asset.get('source_checksum'), str)
                    or not re.fullmatch('[0-9a-f]{32}', asset['source_checksum']) for asset in actual_assets)
                    or [{key: value for key, value in asset.items() if key != 'source_checksum'}
                        for asset in actual_assets] != expected_assets):
                raise ValueError('External publication assets differ from sealed archive')
        elif plan['retrieval_proof']['media_mode'] == 'local':
            package = self.delivery_path(delivery)
            verify_archive(package, plan['manifest_sha256'])
            manifest = json.loads((package / 'manifest.json').read_text())
            config = json.loads((package / 'recipe/config.json').read_text())
            rel_prefix = plan['archive_path'] + '/' if plan['archive_path'] and not plan['archive_path'].endswith('/') else plan['archive_path']
            expected_assets = publication_assets(manifest, config, package, rel_prefix, plan["target"])
            if plan.get('assets') != expected_assets:
                raise ValueError('Publication assets differ from sealed archive')
        else:
            package = self.delivery_path(delivery)
            verify_archive(package, plan['manifest_sha256'])
            manifest = json.loads((package / 'manifest.json').read_text())
            committed_archive(self._archive_repository(plan.get('archive_repository')), package, plan['archive_commit'],
                              manifest, plan['archive_path'])
            config = json.loads((package / 'recipe/config.json').read_text())
            expected_assets = publication_assets(manifest, config, package, plan['archive_path'] + '/', plan['target'])
            if plan.get('assets') != expected_assets:
                raise ValueError('Publication assets differ from sealed archive')
        return package

    def plan_external_publication(self, external_archive_id, archive_commit, archive_path,
                                  remote_target, backend_root, archive_remote=None):
        from record_primitives import canonical, identifier
        from delivery_lifecycle import relative_name
        from external_delivery_archive import verify_external_git
        with self.transaction():
            saved = self._read('external-archives', external_archive_id)
            from external_media_store import managed_store
            backend_root = managed_store(self, saved['backend'], backend_root).root
            delivery = self._read('deliveries', saved['delivery_id'])
            relative = relative_name(archive_path)
            import tempfile
            with tempfile.TemporaryDirectory(prefix='creative-external-plan-') as directory:
                package = Path(directory).resolve() / 'package'
                retrieval = verify_external_git(self.paths.project, archive_commit, relative,
                    saved['descriptor_sha256'], saved['backend'], backend_root, archive_remote, package)
                if retrieval['manifest_sha256'] != delivery['manifest_sha256']:
                    raise ValueError('Retrieved external archive differs from approved delivery')
                manifest = json.loads((package / 'manifest.json').read_text())
                from delivery_lifecycle import check_delivery_manifest
                check_delivery_manifest(manifest, delivery)
                config = json.loads((package / 'recipe/config.json').read_text())
                check_remote_target(remote_target, delivery, config)
                from archive_policy import require_retrieval
                archive_policy = require_retrieval(config, retrieval)
                if delivery.get('archive_policy') != archive_policy:
                    raise ValueError('Delivery archive policy differs from retrieved recipe')
                assets = publication_assets(manifest, config, package, target=remote_target)
            body = {'id': identifier(), 'delivery_id': delivery['id'], 'target': remote_target,
                'archive_policy': archive_policy,
                'external_archive_id': external_archive_id, 'backend': saved['backend'],
                'descriptor_sha256': saved['descriptor_sha256'], 'archive_commit': archive_commit,
                'archive_remote': archive_remote, 'manifest_sha256': delivery['manifest_sha256'],
                'archive_path': relative, 'retrieval_proof': retrieval, 'assets': assets,
                'asset_path_base': 'hydrated-package', 'executor': 'official-asc-plugin', 'remote_write': False,
                'required_actions': ['Materialize the exact committed external archive before resolving asset paths',
                    'Resolve and confirm version localization resources', 'Obtain explicit upload approval for this plan hash',
                    'Execute through the official ASC plugin', 'Record processing, media and poster observations separately'],
                'idempotency_key': hashlib.sha256(canonical({'delivery': delivery['manifest_sha256'], 'target': remote_target})).hexdigest()}
            self._verify_publication_archive(body)
            return self._record('publications', body, 'plan')

    def _check_prepared_checksums(self, plan, package):
        import os
        import stat
        for asset in plan['assets']:
            path = package / asset['path']
            before = path.lstat()
            if path.resolve() != path or not stat.S_ISREG(before.st_mode):
                raise ValueError('Prepared media must be a regular file without symlinks')
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, 'rb') as stream:
                opened = os.fstat(stream.fileno())
                if (not stat.S_ISREG(opened.st_mode)
                        or (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino)):
                    raise ValueError('Prepared media identity changed')
                sha = hashlib.sha256()
                checksum = hashlib.md5()
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    sha.update(chunk)
                    checksum.update(chunk)
                after = os.fstat(stream.fileno())
            fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
            if (any(getattr(opened, key) != getattr(after, key) for key in fields)
                    or sha.hexdigest() != asset['sha256']
                    or checksum.hexdigest() != asset['source_checksum']):
                raise ValueError('Prepared external media checksum differs from approved plan')

    def prepare_external_publication(self, publication_id, backend_root, destination):
        from record_primitives import canonical
        from external_delivery_archive import verify_external_git
        with self.transaction():
            plan = self._read('publications', publication_id, 'plan')
            self._verify_publication_archive(plan)
            if plan['retrieval_proof']['media_mode'] != 'external':
                raise ValueError('External preparation requires an external publication plan')
            plan_hash = hashlib.sha256(canonical(plan)).hexdigest()
            approvals = [self._read('approvals', path.stem)
                for path in (self.paths.workspace / 'records/approvals').glob('*.json')]
            if not any(self._upload_approval_matches(item, plan, plan_hash) for item in approvals):
                raise ValueError('Explicit upload approval for this exact plan is required')
            from external_media_store import managed_store
            backend_root = managed_store(self, plan['backend'], backend_root).root
            proof = verify_external_git(self.paths.project, plan['archive_commit'], plan['archive_path'],
                plan['descriptor_sha256'], plan['backend'], backend_root, plan['archive_remote'], destination)
            if proof != plan['retrieval_proof']:
                raise ValueError('Prepared external retrieval proof differs from approved plan')
            package = Path(destination)
            self._check_prepared_checksums(plan, package)
            from record_primitives import identifier
            return self._record('publication-preparations', {'id': identifier(),
                'publication_id': publication_id, 'plan_sha256': plan_hash, 'remote_write': False,
                'uploaded': False, 'executor': 'official-asc-plugin', 'retrieval_proof': proof,
                'asset_path_base': str(package),
                'assets': [{**asset, 'path': str(package / asset['path'])} for asset in plan['assets']]})

    def external_preparation_status(self, preparation_id):
        from record_primitives import safe_id
        safe_id(preparation_id)
        from record_primitives import canonical
        from delivery_lifecycle import verify_archive
        from operation_history import read_lock
        with read_lock(self):
            verified = False
            publication_id = None
            try:
                saved = self._read('publication-preparations', preparation_id)
                plan = self._read('publications', saved['publication_id'], 'plan')
                publication_id = plan['id']
                self._verify_publication_archive(plan)
                if saved['plan_sha256'] != hashlib.sha256(canonical(plan)).hexdigest():
                    raise ValueError('Preparation is bound to another plan')
                if saved['retrieval_proof'] != plan['retrieval_proof']:
                    raise ValueError('Preparation retrieval proof differs from plan')
                package = Path(saved['asset_path_base'])
                verify_archive(package, plan['manifest_sha256'])
                self._check_prepared_checksums(plan, package)
                expected = [{**asset, 'path': str(package / asset['path'])} for asset in plan['assets']]
                if saved['assets'] != expected:
                    raise ValueError('Preparation assets differ from approved plan')
                verified = True
            except (ValueError, OSError):
                pass
            return {'preparation_id': preparation_id, 'publication_id': publication_id,
                'status': 'PASS' if verified else 'FAIL', 'files_verified': verified,
                'uploaded': False, 'remote_write': False, 'remote_verified': False}

    def _upload_approval_matches(self, approval, plan, plan_hash):
        from artifact_lifecycle import require_human_authorization
        try:
            require_human_authorization(approval.get('actor'), approval.get('authorization_reference'))
        except ValueError:
            return False
        return (approval.get('stage') == 'upload' and approval.get('publication_id') == plan['id']
                and approval.get('plan_sha256') == plan_hash and approval.get('target') == plan['target'])

    def approve_upload(self, publication_id, actor, authorization_reference):
        from record_primitives import canonical, identifier
        from artifact_lifecycle import require_human_authorization
        require_human_authorization(actor, authorization_reference)
        with self.transaction():
            plan = self._read('publications', publication_id, 'plan')
            self._require_retrieval_proof(plan)
            self._verify_publication_archive(plan)
            return self._record('approvals', {'id': identifier(), 'stage': 'upload', 'actor': actor,
                'authorization_reference': authorization_reference, 'publication_id': publication_id,
                'plan_sha256': hashlib.sha256(canonical(plan)).hexdigest(), 'target': plan['target']})

    def publication_status(self, publication_id, max_age_seconds=86400):
        return self._publication_state(publication_id, max_age_seconds)

    def export_publication(self, publication_id, write=False):
        from record_primitives import canonical
        from delivery_lifecycle import verify_archive
        with self.transaction():
            plan = self._read('publications', publication_id, 'plan')
            self._require_retrieval_proof(plan)
            self._verify_publication_archive(plan)
            plan_hash = hashlib.sha256(canonical(plan)).hexdigest()
            approvals = ([(self._read('approvals', path.stem), [])
                          for path in (self.paths.workspace / 'records/approvals').glob('*.json')]
                         if write else self._approval_status_records())
            approved = any(not errors and self._upload_approval_matches(item, plan, plan_hash)
                           for item, errors in approvals)
            result = {'publication_id': publication_id, 'uploaded': False, 'remote_write': False,
                      'executor': 'official-asc-plugin', 'plan_sha256': plan_hash,
                      'upload_approval': 'approved' if approved else 'pending', 'handoff': plan,
                      'approval_errors': [{'id': item['id'], 'errors': errors}
                                          for item, errors in approvals if errors]}
            if write:
                # Refuse damaged observation evidence before creating any export files.
                for observation_path in (self.paths.workspace / 'records/remote-observations').glob('*.json'):
                    self._read('remote-observations', observation_path.stem)
                self._observation_evidence_exports(publication_id, plan_hash)
                target = self.paths.publications / publication_id / 'plan.json'
                if target.resolve() != target:
                    raise ValueError('Publication path is symlinked')
                if target.exists():
                    if target.read_bytes() != canonical(plan):
                        raise ValueError('Existing immutable handoff differs from publication plan')
                else:
                    self._write_path(target, plan)
                result['handoff_path'] = str(target)
                result['observations_exported'] = self._export_observation_records(publication_id, plan_hash)
                if plan.get('archive_policy', {}).get('mediaMode') == 'local' or plan.get('retrieval_proof', {}).get('media_mode') == 'local':
                    local_dir = self.paths.publications / publication_id / 'local_delivery'
                    if not (local_dir / 'manifest.json').exists():
                        delivery = self._read('deliveries', plan['delivery_id'])
                        pkg = self.delivery_path(delivery)
                        mf = json.loads((pkg / 'manifest.json').read_text())
                        self._generate_local_delivery(publication_id, plan['delivery_id'], plan['target'], mf, pkg)
                    result['local_delivery_path'] = str(local_dir)
            return result
