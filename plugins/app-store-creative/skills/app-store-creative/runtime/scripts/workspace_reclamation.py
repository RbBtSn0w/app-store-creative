"""Grouped cache/attempt inventory and safe reclamation for workspace footprints."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import stat


def _is_protected_path(path: Path, protected_roots: tuple[Path, ...]) -> bool:
    return any(path == prot or path.is_relative_to(prot) for prot in protected_roots)


def _dir_files(root: Path, *, exclude_roots: tuple[Path, ...] = ()):
    """Collect regular files inside *root* strictly without following symlinks."""
    if _is_protected_path(root, exclude_roots):
        return []
    if root.is_symlink():
        raise ValueError(f'Symlinked workspace directory refused: {root}')
    if not root.exists():
        return []
    files = []
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        kept_dirs = []
        for name in dirs:
            p = base / name
            if _is_protected_path(p, exclude_roots):
                continue
            if p.is_symlink():
                raise ValueError(f'Symlinked workspace directory refused: {p}')
            kept_dirs.append(name)
        dirs[:] = kept_dirs
        for name in names:
            p = base / name
            if _is_protected_path(p, exclude_roots):
                continue
            info = p.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise ValueError(f'Symlinked workspace file refused: {p}')
            if stat.S_ISREG(info.st_mode):
                files.append((p, info.st_size))
    return files


def _cache_inventory(core):
    cache_root = core.paths.cache
    groups = {}
    for path, size in _dir_files(cache_root, exclude_roots=(core.paths.objects,)):
        rel = path.relative_to(cache_root)
        if rel.as_posix() == '.gitignore':
            continue
        group_name = rel.parts[0] if len(rel.parts) > 1 else '<root>'
        bucket = groups.setdefault(group_name, {
            'group': group_name,
            'files': 0,
            'bytes': 0,
            'paths': [],
            'eligible': True,
            'classification': 'regenerable_cache',
        })
        bucket['files'] += 1
        bucket['bytes'] += size
        bucket['paths'].append(path)
    return sorted(groups.values(), key=lambda g: (-g['bytes'], g['group']))


def _attempt_inventory(core, *, keep_failed_diagnostics: bool = True, diagnostic_retention_days: int | None = None):
    if diagnostic_retention_days is None:
        diagnostic_retention_days = core.artifact_policy['diagnosticRetentionDays']
    if isinstance(diagnostic_retention_days, bool) or not isinstance(diagnostic_retention_days, int) or diagnostic_retention_days < 0:
        raise ValueError('Diagnostic retention days must be a nonnegative integer')
    cutoff = datetime.now(timezone.utc) - timedelta(days=diagnostic_retention_days)
    records = core.paths.workspace / 'records'
    artifacts_by_attempt = {}
    if (records / 'artifacts').is_dir():
        for p in sorted((records / 'artifacts').glob('*.json')):
            art = core._read('artifacts', p.stem)
            artifacts_by_attempt.setdefault(art['attempt_id'], []).append(art)

    work_root = core.paths.workspace / 'work'
    entries = []
    if not work_root.exists():
        return entries
    if work_root.is_symlink():
        raise ValueError('Symlinked work directory refused')

    for item in sorted(work_root.iterdir()):
        if item.is_symlink():
            raise ValueError(f'Symlinked attempt work directory refused: {item}')
        if not item.is_dir():
            continue
        attempt_id = item.name
        files = _dir_files(item)
        total_bytes = sum(sz for _, sz in files)
        started_path = core._path('attempts', attempt_id, 'started')
        outcome_path = core._path('attempts', attempt_id, 'outcome')

        if not started_path.exists():
            entries.append({
                'attempt_id': attempt_id,
                'stage': None,
                'status': 'unregistered',
                'classification': 'protected_unregistered',
                'eligible': False,
                'files': len(files),
                'bytes': total_bytes,
                'reason': 'Work directory has no attempt record',
                'paths': [p for p, _ in files],
            })
            continue

        started = core._read('attempts', attempt_id, 'started')
        if not outcome_path.exists():
            entries.append({
                'attempt_id': attempt_id,
                'stage': started.get('stage'),
                'status': 'active',
                'classification': 'protected_active',
                'eligible': False,
                'files': len(files),
                'bytes': total_bytes,
                'reason': 'Active attempt without terminal outcome',
                'paths': [p for p, _ in files],
            })
            continue

        outcome = core._read('attempts', attempt_id, 'outcome')
        status = outcome.get('status')
        if status == 'interrupted':
            entries.append({
                'attempt_id': attempt_id,
                'stage': started.get('stage'),
                'status': status,
                'classification': 'protected_interrupted',
                'eligible': False,
                'files': len(files),
                'bytes': total_bytes,
                'reason': 'Interrupted attempt retained for explicit recovery',
                'paths': [p for p, _ in files],
            })
            continue

        if status in ('failed', 'cancelled'):
            ended_at = datetime.fromisoformat(outcome['created_at'])
            expired = (not keep_failed_diagnostics) and (ended_at <= cutoff)
            entries.append({
                'attempt_id': attempt_id,
                'stage': started.get('stage'),
                'status': status,
                'classification': 'failed_diagnostic_eligible' if expired else 'failed_diagnostic_retained',
                'eligible': expired,
                'files': len(files),
                'bytes': total_bytes,
                'reason': 'Expired diagnostic' if expired else 'Retained failed-attempt diagnostics',
                'paths': [p for p, _ in files],
            })
            continue

        # Succeeded attempt: eligible only if every registered artifact from this attempt is intact in CAS.
        attempt_artifacts = artifacts_by_attempt.get(attempt_id, [])
        cas_ok = True
        cas_reason = 'Succeeded attempt payloads backed by verified CAS objects'
        for art in attempt_artifacts:
            try:
                core.verify_artifact(art['id'])
            except (ValueError, OSError) as err:
                cas_ok = False
                cas_reason = f'CAS verification failed: {err}'
                break
        if not attempt_artifacts and files:
            cas_ok = False
            cas_reason = 'Work directory contains unregistered files with no CAS artifact'
        entries.append({
            'attempt_id': attempt_id,
            'stage': started.get('stage'),
            'status': status,
            'classification': 'completed_attempt_eligible' if cas_ok else 'protected_unbacked',
            'eligible': cas_ok,
            'files': len(files),
            'bytes': total_bytes,
            'reason': cas_reason,
            'paths': [p for p, _ in files],
        })
    return entries


def inventory_workspace(core, *, keep_failed_diagnostics: bool = True, diagnostic_retention_days: int | None = None):
    """Inventory regenerable caches and attempt work directories without mutating files."""
    core._assert_paths()
    cache_raw = _cache_inventory(core)
    attempts_raw = _attempt_inventory(
        core,
        keep_failed_diagnostics=keep_failed_diagnostics,
        diagnostic_retention_days=diagnostic_retention_days,
    )
    planned_cache = sum(g['bytes'] for g in cache_raw if g['eligible'])
    planned_attempts = sum(a['bytes'] for a in attempts_raw if a['eligible'])
    failed_diag = sum(a['bytes'] for a in attempts_raw if a['classification'] in ('failed_diagnostic_retained', 'failed_diagnostic_eligible'))
    protected_bytes = sum(a['bytes'] for a in attempts_raw if not a['eligible'])

    return {
        'cache_groups': [
            {k: v for k, v in g.items() if k != 'paths'}
            for g in cache_raw
        ],
        'attempts': [
            {k: v for k, v in a.items() if k != 'paths'}
            for a in attempts_raw
        ],
        'planned_cache_bytes': planned_cache,
        'planned_attempt_bytes': planned_attempts,
        'planned_eligible_bytes': planned_cache + planned_attempts,
        'failed_diagnostic_bytes': failed_diag,
        'protected_bytes': protected_bytes,
        'reclamation_executed': False,
        'remote_write': False,
    }


def _prune_empty_dirs(root: Path, *, stop_at: Path, protected_roots: tuple[Path, ...] = ()):
    if not root.exists():
        return
    for current, dirs, names in os.walk(root, topdown=False, followlinks=False):
        p = Path(current)
        if p == stop_at:
            continue
        if any(p == prot or p.is_relative_to(prot) or prot.is_relative_to(p) for prot in protected_roots):
            continue
        if p.is_dir() and not p.is_symlink() and not any(p.iterdir()):
            p.rmdir()


def reclaim_workspace(
    core,
    *,
    actor: str,
    reason: str,
    include_cache: bool = True,
    include_completed_attempts: bool = True,
    include_expired_diagnostics: bool = False,
):
    """Reclaim verified cache/completed-attempt workspace files while preserving CAS & interrupted work."""
    if not isinstance(actor, str) or not actor.strip() or not isinstance(reason, str) or not reason.strip():
        raise ValueError('Workspace reclamation requires actor and reason')
    from record_primitives import identifier
    with core.transaction():
        keep_diag = not include_expired_diagnostics
        cache_raw = _cache_inventory(core)
        attempts_raw = _attempt_inventory(core, keep_failed_diagnostics=keep_diag)

        targets = []
        selected_attempt_dirs = []
        work_root = core.paths.workspace / 'work'
        if include_cache:
            for grp in cache_raw:
                if grp['eligible']:
                    targets.extend(grp['paths'])
        for att in attempts_raw:
            if not att['eligible']:
                continue
            selected = (
                (att['classification'] == 'completed_attempt_eligible' and include_completed_attempts)
                or (att['classification'] == 'failed_diagnostic_eligible' and include_expired_diagnostics)
            )
            if selected:
                targets.extend(att['paths'])
                selected_attempt_dirs.append(work_root / att['attempt_id'])

        planned_bytes = 0
        reclaimed_bytes = 0
        reclaimed_files = 0
        for file_path in targets:
            info = file_path.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                raise ValueError(f'Refusing non-regular file during reclamation: {file_path}')
            planned_bytes += info.st_size
            file_path.unlink()
            reclaimed_bytes += info.st_size
            reclaimed_files += 1

        if include_cache:
            _prune_empty_dirs(core.paths.cache, stop_at=core.paths.cache, protected_roots=(core.paths.objects,))
        for attempt_dir in selected_attempt_dirs:
            _prune_empty_dirs(attempt_dir, stop_at=work_root)

        protected_attempts = [a['attempt_id'] for a in attempts_raw if not a['eligible']]
        artifacts_dir = core.paths.workspace / 'records' / 'artifacts'
        retained_references_count = len(list(artifacts_dir.glob('*.json'))) if artifacts_dir.is_dir() else 0

        record = core._record('maintenance', {
            'id': identifier(),
            'operation': 'workspace-reclaim',
            'actor': actor,
            'reason': reason,
            'include_cache': include_cache,
            'include_completed_attempts': include_completed_attempts,
            'include_expired_diagnostics': include_expired_diagnostics,
            'planned_eligible_bytes': planned_bytes,
            'reclaimed_bytes': reclaimed_bytes,
            'reclaimed_files': reclaimed_files,
            'retained_references_count': retained_references_count,
            'protected_attempts': protected_attempts,
            'reclamation_executed': True,
        })
        return {
            'operation_id': record['id'],
            'planned_eligible_bytes': planned_bytes,
            'reclaimed_bytes': reclaimed_bytes,
            'reclaimed_files': reclaimed_files,
            'retained_references_count': retained_references_count,
            'protected_attempts': protected_attempts,
            'reclamation_executed': True,
            'remote_write': False,
        }
