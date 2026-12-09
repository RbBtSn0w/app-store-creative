"""Shared production orchestration for CLI and Studio."""
from __future__ import annotations

import json
from pathlib import Path
import shutil

from record_primitives import canonical, digest
from artifact_lifecycle import Lifecycle
from delivery_lifecycle import relative_name
import export_engine
import studio_contract as contract
import video_engine


def produce(root, config_path=None, targets=None, locales=None, with_video=False,
            progress=None, expected_revision=None, experiment_provenance=None,
            require_declared_video=False, expected_screenshots=None, platform=None):
    from configuration_layers import discover_config_path
    root = Path(root).resolve(); cfg = discover_config_path(root, config_path)
    core = Lifecycle.from_configuration(root, cfg)
    raw = core._configuration_layers.project_bytes
    if expected_revision is not None and expected_revision != '"' + core._configuration_layers.revision + '"':
        raise ValueError('Project changed after review; save and export again')
    config = contract.check_config(core.config)
    resolved_platform, active_targets, version, _ = contract.resolve_platform_scope(
        config, platform=platform, targets=targets
    )
    preview_entries = video_engine.resolve_preview_entries(config, targets=active_targets, locales=locales)
    effective_pvs = [entry['config'] for entry in preview_entries]
    story_plans = {}
    if require_declared_video and effective_pvs and not with_video:
        raise ValueError(f'{cfg.name} enables previewVideo; rerun export with --with-video '
                         '(or set previewVideo.enabled to false) so the declared preview is produced')
    if with_video:
        from managed_poster import timestamp_from_time_code
        from preview_story import plan_for_entry
        for entry in preview_entries:
            epv = entry['config']
            plan = plan_for_entry(config, entry)
            if plan:
                story_plans[entry['logical_path']] = plan
            elif epv.get('posterRequired'):
                timestamp_from_time_code(epv.get('posterFrameTimeCode'), epv.get('fps', 30))
    project_locales = list(config.get('project', {}).get('locales', ['en-US']))
    if locales is not None:
        unknown_locales = [loc for loc in locales if loc not in project_locales]
        if unknown_locales:
            raise ValueError('Unknown project locale(s): ' + ', '.join(unknown_locales))
    sources, input_errors = contract.input_hashes(root, config, active_targets, locales)
    if with_video:
        pv_sources = []
        from preview_take import source_hashes
        for entry in preview_entries:
            epv = entry['config']
            src = epv.get('source')
            plan = story_plans.get(entry['logical_path'])
            if plan:
                sources.update(source_hashes(root, plan))
            elif not src:
                input_errors.append('Preview source must be a managed local regular file')
            else:
                pv_sources.append(src)
            if epv.get('audioSource') or epv.get('audio_source'):
                pv_sources.append(epv.get('audioSource') or epv.get('audio_source'))

        for src in set(pv_sources):
            name = relative_name(src)
            current = root
            has_symlink = False
            for part in Path(name).parts:
                current = current / part
                if current.is_symlink():
                    has_symlink = True
                    break
            path = root / name
            if has_symlink or not path.is_file() or not path.resolve().is_relative_to(root):
                input_errors.append('Preview source must be a managed local regular file')
            else:
                sources[name] = digest(path)
    run_target = {'platform': resolved_platform, 'version': version}
    if active_targets != config.get('targets', ['iphone_6_9']):
        run_target['targets'] = list(active_targets)
    if locales is not None and set(locales) != set(project_locales):
        run_target['locales'] = list(locales)
    run = core.start_run(run_target, source_hashes=sources)
    attempt = core.start_attempt(run['id'], 'export', 'creative-producer')
    work = core.work_path(attempt['id']); input_root = work / 'inputs'; outputs = work / 'outputs'
    source_ids = []; original_hashes = {}; source_artifacts = {}
    try:
        input_root.mkdir(); outputs.mkdir()
        with core.keep_lease(attempt['id']):
            if input_errors:
                raise ValueError('; '.join(input_errors))
            from input_lifecycle import imported_identity, write_snapshot_index
            for name, sha in sources.items():
                path = contract.local_asset(root, name, config)
                parents = [core.resolve_import(name)[0]['artifact_id']] if imported_identity(name) else []
                artifact = core.register(attempt['id'], path, 'source', logical_path=name,
                                         inputs=parents, experiment_provenance=experiment_provenance)
                if artifact['sha256'] != sha:
                    raise ValueError('Source changed while preparing production')
                destination = input_root / name; destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(core.object_path(artifact['sha256']), destination)
                source_ids.append(artifact['id']); original_hashes[name] = sha
                source_artifacts[name] = artifact['id']
            # Text-only compositions still bind their output to the reviewed recipe.
            recipe = json.loads(canonical(config)); recipe.pop('storage', None)
            recipe_source = work / 'reviewed-recipe.json'; recipe_source.write_bytes(canonical(recipe))
            recipe_artifact = core.register(attempt['id'], recipe_source, 'source',
                                            logical_path='reviewed-recipe.json',
                                            experiment_provenance=experiment_provenance)
            source_ids.append(recipe_artifact['id'])
            (input_root / 'reviewed-recipe.json').write_bytes(recipe_source.read_bytes())
            write_snapshot_index(input_root, sources)
            input_cfg = input_root / 'creative.config.json'; input_cfg.write_bytes(canonical(config))
            result = export_engine.run_export(input_root, input_cfg, output_dir=outputs,
                                             targets=active_targets, locales=locales, progress=progress)
            if result.get('status') != 'PASS':
                raise ValueError('; '.join(result.get('errors', [])) or 'Rendering failed')
            video = None
            if with_video:
                video_options = {'cache_root': core.paths.cache} if story_plans else {}
                video = video_engine.produce_preview_from_config(
                    input_root, input_cfg, output_dir=outputs, locales=locales, targets=active_targets,
                    **video_options,
                )
            core._live_configuration()
            if cfg.read_bytes() != raw or any(digest(contract.local_asset(root, name, config)) != sha for name, sha in original_hashes.items()):
                raise ValueError('Inputs changed during production; review the current project and retry')
            selected = []
            evidence = outputs / '.export-evidence.json'
            evidence_id = None
            if evidence.is_file():
                evidence_id = core.register(attempt['id'], evidence, 'render-evidence', inputs=source_ids,
                                            logical_path='.export-evidence.json',
                                            experiment_provenance=experiment_provenance)['id']
            dependencies = source_ids + ([evidence_id] if evidence_id else [])
            registered_screenshots = {}
            for output in result['artifacts']:
                artifact = core.register(attempt['id'], Path(output['path']), 'screenshot',
                                         inputs=dependencies, logical_path=output['name'],
                                         experiment_provenance=experiment_provenance)
                selected.append(artifact['id'])
                registered_screenshots[output['name']] = artifact['sha256']
            if expected_screenshots is not None and registered_screenshots != expected_screenshots:
                changed = sorted(name for name in registered_screenshots.keys() | expected_screenshots.keys()
                                 if registered_screenshots.get(name) != expected_screenshots.get(name))
                raise ValueError('Reproduction differs from measured screenshots: ' + ', '.join(changed))
            if video:
                from managed_preview import portable_receipt
                video_items = video['videos'].values() if 'videos' in video else [video]
                entries_by_path = {entry['logical_path']: entry for entry in preview_entries}
                for v in video_items:
                    logical_preview = v.get('logical_path', 'preview/app_preview.mp4')
                    render_dependencies = list(source_ids)
                    if logical_preview in story_plans:
                        plan = story_plans[logical_preview]
                        names = {take['source'] for take in plan['takes'].values()}
                        variant_config = entries_by_path[logical_preview]['config']
                        audio = variant_config.get('audioSource') or variant_config.get('audio_source')
                        if audio:
                            names.add(audio)
                        render_dependencies = [recipe_artifact['id'], *(source_artifacts[name] for name in sorted(names))]
                    for name in v.get('render_inputs', []):
                        render_dependencies.append(core.register(
                            attempt['id'], input_root / name, 'source', logical_path=name,
                            experiment_provenance=experiment_provenance)['id'])
                    preview_path = Path(v['path'])
                    receipt_path = Path(v['receipt_path'])
                    frames_path = Path(v['frames_path'])
                    preview_dir = Path(logical_preview).parent.as_posix()
                    evidence_prefix = f'evidence/{preview_dir}' if preview_dir != 'preview' else 'evidence'
                    logical_receipt = f'{evidence_prefix}/preview-receipt.json'
                    logical_frames = f'{evidence_prefix}/preview-frames.png'
                    video_outputs = [(preview_path, 'preview', logical_preview),
                                     (receipt_path, 'producer-evidence', logical_receipt),
                                     (frames_path, 'producer-evidence', logical_frames)]
                    receipt_path.write_bytes(canonical(portable_receipt(
                        json.loads(receipt_path.read_bytes()), input_root, video_outputs, input_prefix='')))
                    frames = core.register(attempt['id'], frames_path, 'producer-evidence', inputs=render_dependencies,
                                           logical_path=logical_frames,
                                           experiment_provenance=experiment_provenance)
                    receipt = core.register(attempt['id'], receipt_path, 'producer-evidence',
                                            inputs=render_dependencies + [frames['id']], logical_path=logical_receipt,
                                            experiment_provenance=experiment_provenance)
                    selected.append(core.register(attempt['id'], preview_path, 'preview',
                                                  inputs=render_dependencies + [receipt['id']],
                                                  logical_path=logical_preview,
                                                  experiment_provenance=experiment_provenance)['id'])
        core.finish_attempt(attempt['id'], 'succeeded')
        if with_video:
            from managed_poster import produce as produce_poster, timestamp_from_time_code
            preview_ids = [item for item in selected if core._read('artifacts', item)['role'] == 'preview']
            preview_configs = {entry['logical_path']: entry['config'] for entry in preview_entries}
            has_posters = False
            for p_id in preview_ids:
                art = core._read('artifacts', p_id)
                log_path = art.get('logical_path', '')
                target_cfg = preview_configs.get(log_path, dict(config.get('previewVideo', {})))
                plan = story_plans.get(log_path)
                if plan or (target_cfg.get('enabled') and target_cfg.get('posterRequired')):
                    ts = plan['posterSeconds'] if plan else timestamp_from_time_code(
                        target_cfg.get('posterFrameTimeCode'), target_cfg.get('fps', 30))
                    options = {'frame': plan['posterFrame'], 'cache_root': core.paths.cache} if plan else {}
                    poster = produce_poster(core, run['id'], p_id, ts, 'creative-producer', **options)
                    selected.append(poster['poster_artifact_id'])
                    has_posters = True
            if has_posters:
                core._live_configuration()
                if cfg.read_bytes() != raw or any(digest(contract.local_asset(root, name, config)) != sha
                                                 for name, sha in original_hashes.items()):
                    raise ValueError('Inputs changed during poster production; review and retry')
        candidate = core.select(run['id'], selected)
        validation = core.validate_candidate(candidate['id'])
        return {'status': validation['status'], 'run_id': run['id'], 'attempt_id': attempt['id'],
                'candidate_id': candidate['id'], 'validation': validation, 'export': result,
                'artifacts_dir': str(outputs), 'remote_write': False}
    except BaseException as error:
        outcome = core._path('attempts', attempt['id'], 'outcome')
        if not outcome.exists():
            terminal = ('cancelled' if isinstance(error, KeyboardInterrupt) else
                        'interrupted' if isinstance(error, SystemExit) else 'failed')
            try:
                diagnostic_path = work / 'export-failure.json'
                diagnostic_path.write_bytes(canonical({'schema_version': 1, 'run_id': run['id'],
                    'attempt_id': attempt['id'], 'stage': 'export', 'status': terminal,
                    'failure_type': type(error).__name__}))
                core.register(attempt['id'], diagnostic_path, 'diagnostic', partial=True,
                              inputs=source_ids, logical_path='diagnostics/export-failure.json',
                              experiment_provenance=experiment_provenance)
            except Exception as diagnostic_error:
                error.add_note('Could not register export diagnostic: ' + str(diagnostic_error))
            partial_media = []
            if outputs.is_dir():
                for path in sorted(outputs.rglob('app_preview.mp4')):
                    rel = path.relative_to(outputs).as_posix()
                    partial_media.append((path, 'preview', rel))
                for path in sorted(outputs.rglob('app_preview.frames.png')):
                    rel_dir = path.relative_to(outputs).parent.as_posix()
                    logical = 'evidence/preview-frames.png' if rel_dir == 'preview' else f'evidence/{rel_dir}/preview-frames.png'
                    partial_media.append((path, 'producer-evidence', logical))
            for path, role, logical in partial_media:
                try:
                    if path.is_file():
                        core.register(attempt['id'], path, role, partial=True,
                                      inputs=source_ids, logical_path=logical,
                                      experiment_provenance=experiment_provenance)
                except Exception as partial_error:
                    error.add_note('Could not register partial export: ' + str(partial_error))
            try:
                core.finish_attempt(attempt['id'], terminal,
                                    reason=str(error) or type(error).__name__)
            except ValueError as lease_error:
                error.add_note('Outcome could not be committed: ' + str(lease_error))
        raise


def _candidate_status_entry(core, candidate, run, validations):
    validation = max((item for item in validations if item['candidate_id'] == candidate['id']),
                     key=lambda item: item['created_at'], default=None)
    if validation:
        try:
            core._candidate(candidate['id'])
        except ValueError as error:
            validation = {**validation, 'status': 'STALE', 'errors': [str(error)]}
    run_target = run.get('target', {}) if isinstance(run.get('target'), dict) else {}
    run_targets = run_target.get('targets')
    run_locales = run_target.get('locales')
    project_locales = list(core.config.get('project', {}).get('locales', ['en-US']))
    partial_locales = isinstance(run_locales, list) and set(run_locales) != set(project_locales)
    partial_targets = False
    if isinstance(run_targets, list):
        plat = run_target.get('platform')
        full_targets = list(core.config.get('targets', ['iphone_6_9']))
        if plat and (core.config.get('publishing', {}).get('platforms') or {}):
            try:
                _, full_targets, _, _ = contract.resolve_platform_scope(core.config, platform=plat)
            except ValueError:
                pass
        partial_targets = set(run_targets) != set(full_targets)
    scoped_export = partial_locales or partial_targets
    entry = {
        'candidate_id': candidate['id'],
        'run_id': candidate['run_id'],
        'platform': run_target.get('platform'),
        'validation': validation,
        'remote_verified': False,
        'scoped_export': scoped_export,
    }
    if run_targets is not None or run_locales is not None:
        entry['scope'] = {k: v for k, v in (('targets', run_targets), ('locales', run_locales)) if v is not None}
    return entry


def latest(root, config_path=None, platform=None):
    """Read the current candidate without writing new validations on every poll."""
    from configuration_layers import discover_config_path
    root = Path(root).resolve(); cfg = discover_config_path(root, config_path)
    core = Lifecycle.from_configuration(root, cfg)
    from artifact_lifecycle import configuration_identity
    wanted = configuration_identity(core.config)
    all_candidates = []
    for path in (core.paths.workspace / 'records/candidates').glob('*.json'):
        candidate = core._read('candidates', path.stem)
        if core._path('candidate-dispositions', candidate['id']).exists():
            continue
        run = core._run(candidate['run_id'])
        if run['config_sha256'] == wanted:
            all_candidates.append((candidate, run))
    validations = [core._read('validations', p.stem)
                   for p in (core.paths.workspace / 'records/validations').glob('*.json')]
    by_platform = {}
    for candidate, run in all_candidates:
        plat = str(run.get('target', {}).get('platform') or '').upper()
        if not plat:
            continue
        prev = by_platform.get(plat)
        if prev is None or candidate['created_at'] > prev[0]['created_at']:
            by_platform[plat] = (candidate, run)
    candidates_by_platform = {
        plat: _candidate_status_entry(core, cand, run, validations)
        for plat, (cand, run) in sorted(by_platform.items())
    }
    if platform is not None:
        norm_plat = platform.upper()
        filtered = [item for item in all_candidates if str(item[1].get('target', {}).get('platform') or '').upper() == norm_plat]
    else:
        filtered = all_candidates
    is_multi_platform = len(candidates_by_platform) > 1 or len(core.config.get('publishing', {}).get('platforms', {}) or {}) > 1
    if not filtered:
        empty = {'candidate_id': None, 'validation': None, 'remote_verified': False}
        if is_multi_platform:
            empty['candidates_by_platform'] = candidates_by_platform
        return empty
    candidate, run = max(filtered, key=lambda item: item[0]['created_at'])
    entry = _candidate_status_entry(core, candidate, run, validations)
    result = {'candidate_id': entry['candidate_id'], 'run_id': entry['run_id'],
              'platform': entry.get('platform'),
              'validation': entry['validation'], 'remote_verified': False,
              'scoped_export': entry['scoped_export']}
    if 'scope' in entry:
        result['scope'] = entry['scope']
    if is_multi_platform:
        result['candidates_by_platform'] = candidates_by_platform
    return result
