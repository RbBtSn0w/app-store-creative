"""Bound executor observations and conservative remote completion gates."""
from datetime import datetime, timedelta, timezone
import hashlib
import re


FACTS = {
    'upload': {'found', 'source_checksum'},
    'processing': {'processing_state'},
    'media': {'media_verified', 'image_width', 'image_height'},
    'playback': {'media_verified'},
    'poster': {'poster_verified', 'poster_frame_time_code', 'poster_width', 'poster_height'},
}
SOURCES = {'asc-api', 'asc-cli', 'browser', 'media-probe', 'human-review'}

STORED_OBSERVATION_REQUIRED = {
    'schema_version', 'created_at', 'id', 'publication_id', 'plan_sha256', 'target',
    'artifact_id', 'remote_id', 'gate', 'source', 'observed_at',
    'evidence_reference', 'evidence_sha256', 'facts', 'supersedes', 'verdict',
}
STORED_OBSERVATION_OPTIONAL = {'_commit_event_id'}
EXPORTED_APPROVAL_FIELDS = {
    'schema_version', 'created_at', 'id', 'stage', 'actor',
    'publication_id', 'plan_sha256', 'target', 'authorization_reference_sha256',
}


def validate_observation_facts(gate, facts):
    if not isinstance(facts, dict) or set(facts) - FACTS[gate]:
        raise ValueError('Unknown or sensitive observation facts')
    for key, value in facts.items():
        if key in ('found', 'media_verified', 'poster_verified') and not isinstance(value, bool):
            raise ValueError('Observation facts require boolean verification values')
        if key in ('poster_width', 'poster_height', 'image_width', 'image_height') and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            raise ValueError('Invalid poster or image dimensions')
        if key == 'source_checksum' and (not isinstance(value, str) or not re.fullmatch('[0-9a-f]{32}', value)):
            raise ValueError('Invalid source checksum')
        if key == 'processing_state' and value not in ('COMPLETE', 'FAILED', 'PROCESSING', 'UPLOADING', 'UNKNOWN'):
            raise ValueError('Unknown processing state')
        if key == 'poster_frame_time_code' and (not isinstance(value, str) or not re.fullmatch(r'[0-9:.]{1,32}', value)):
            raise ValueError('Invalid poster time code')


def observation_summary(observation):
    return {'schema_version': 1, **{key: observation[key] for key in (
        'id', 'publication_id', 'plan_sha256', 'artifact_id', 'gate', 'source',
        'observed_at', 'evidence_sha256', 'facts')}, 'observation_id': observation['id']}


def requirements(asset):
    # ASC derives a poster from the preview; the reference PNG is not uploaded.
    if asset['role'] == 'poster':
        return ['media']
    return ['upload', 'processing', 'playback', 'poster'] if asset['role'] == 'preview' else ['upload', 'processing', 'media']


def gate_result(asset, gate, facts, source):
    if gate in ('upload', 'processing') and source not in {'asc-api', 'asc-cli'}:
        return 'UNKNOWN'
    if gate == 'upload':
        if facts.get('found') is False:
            return 'FAIL'
        if facts.get('found') is True and facts.get('source_checksum'):
            return 'PASS' if facts['source_checksum'] == asset['source_checksum'] else 'FAIL'
    elif gate == 'processing':
        return {'COMPLETE': 'PASS', 'FAILED': 'FAIL'}.get(facts.get('processing_state'), 'UNKNOWN')
    elif gate in ('media', 'playback'):
        if facts.get('media_verified') is False:
            return 'FAIL'
        if source not in {'browser', 'media-probe', 'human-review'}:
            return 'UNKNOWN'
        return 'PASS' if facts.get('media_verified') is True else 'UNKNOWN'
    elif gate == 'poster':
        if facts.get('poster_verified') is False:
            return 'FAIL'
        expected = asset.get('poster_frame_time_code')
        actual = facts.get('poster_frame_time_code')
        if expected and actual and actual != expected:
            return 'FAIL'
        if (source in {'browser', 'media-probe', 'human-review'} and facts.get('poster_verified') is True
                and facts.get('poster_width', 0) > 0 and facts.get('poster_height', 0) > 0
                and expected and actual == expected):
            return 'PASS'
    return 'UNKNOWN'


def retrieve_observation_evidence(path, expected_sha256, backend_root, destination):
    from configuration_layers import _read_regular
    from external_media_store import FileSystemMediaStore
    import json
    payload = _read_regular(path)
    if (not isinstance(expected_sha256, str) or not re.fullmatch('[0-9a-f]{64}', expected_sha256)
            or hashlib.sha256(payload).hexdigest() != expected_sha256):
        raise ValueError('Observation evidence locator differs from trusted hash')
    locator = json.loads(payload)
    fields = {'schema_version', 'id', 'observation_id', 'publication_id', 'plan_sha256', 'evidence_sha256', 'reference', 'summary', 'summary_sha256'}
    if (not isinstance(locator, dict) or set(locator) != fields
            or type(locator.get('schema_version')) is not int or locator['schema_version'] != 1
            or any(not isinstance(locator[key], str) or not re.fullmatch('[0-9a-f]{32}', locator[key])
                   for key in ('id', 'observation_id', 'publication_id'))
            or any(not isinstance(locator[key], str) or not re.fullmatch('[0-9a-f]{64}', locator[key])
                   for key in ('plan_sha256', 'evidence_sha256'))
            or not isinstance(locator['reference'], dict)
            or locator['reference'].get('sha256') != locator['evidence_sha256']):
        raise ValueError('Invalid portable observation evidence locator')
    from record_primitives import canonical
    summary = locator['summary']
    summary_fields = {'schema_version', 'id', 'publication_id', 'plan_sha256', 'artifact_id',
        'gate', 'source', 'observed_at', 'evidence_sha256', 'facts', 'observation_id'}
    if (not isinstance(summary, dict) or set(summary) != summary_fields
            or type(summary.get('schema_version')) is not int or summary['schema_version'] != 1
            or summary['id'] != locator['observation_id'] or summary['observation_id'] != locator['observation_id']
            or summary['publication_id'] != locator['publication_id']
            or summary['plan_sha256'] != locator['plan_sha256']
            or summary['evidence_sha256'] != locator['evidence_sha256']
            or not isinstance(summary['gate'], str) or summary['gate'] not in FACTS
            or not isinstance(summary['source'], str) or summary['source'] not in SOURCES
            or not isinstance(summary['facts'], dict) or set(summary['facts']) - FACTS[summary['gate']]
            or not isinstance(locator['summary_sha256'], str)
            or hashlib.sha256(canonical(summary)).hexdigest() != locator['summary_sha256']):
        raise ValueError('Invalid portable observation evidence summary')
    if (not isinstance(summary['artifact_id'], str)
            or not re.fullmatch('[0-9a-f]{32}', summary['artifact_id'])
            or not isinstance(summary['observed_at'], str)):
        raise ValueError('Invalid portable observation evidence summary values')
    try:
        observed = datetime.fromisoformat(summary['observed_at'])
    except ValueError as error:
        raise ValueError('Invalid portable observation evidence summary time') from error
    if observed.tzinfo is None:
        raise ValueError('Invalid portable observation evidence summary time')
    validate_observation_facts(summary['gate'], summary['facts'])
    store = FileSystemMediaStore(locator['reference'].get('backend'), backend_root)
    result = store.retrieve(locator['reference'], destination)
    return {**result, 'observation_id': locator['observation_id'],
            'publication_id': locator['publication_id'], 'locator_sha256': expected_sha256,
            'remote_verified': False, 'summary': summary, 'summary_sha256': locator['summary_sha256']}


def evaluate_publication_gates(assets, active_observations, max_age_seconds=86400):
    """Reduce active bound observations across assets into per-gate status, freshness, and gaps."""
    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or max_age_seconds <= 0:
        raise ValueError('Observation freshness must be positive seconds')
    gates = []
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max_age_seconds)
    for asset in assets:
        scoped = [o for o in active_observations if o.get('artifact_id') == asset['artifact_id']]
        remote_ids = {o.get('remote_id') for o in scoped if o.get('remote_id')}
        for gate in requirements(asset):
            matching = sorted([o for o in scoped if o.get('gate') == gate],
                              key=lambda item: datetime.fromisoformat(item['observed_at']))
            verdicts = {
                gate_result(asset, gate, o['facts'], o['source'])
                if datetime.fromisoformat(o['observed_at']) >= cutoff else 'UNKNOWN'
                for o in matching
            }
            latest = matching[-1] if matching else None
            fresh = (datetime.fromisoformat(latest['observed_at']) >= cutoff) if latest else None
            if len(remote_ids) > 1 or {'PASS', 'FAIL'} <= verdicts:
                verdict = 'CONFLICT'
            elif 'FAIL' in verdicts:
                verdict = 'FAIL'
            elif verdicts == {'PASS'}:
                verdict = 'PASS'
            else:
                verdict = 'UNKNOWN'
            if verdict == 'UNKNOWN':
                if not matching:
                    missing_evidence = ['No observation recorded for gate']
                elif fresh is False:
                    missing_evidence = ['Latest observation is stale']
                elif gate in ('media', 'playback', 'poster'):
                    missing_evidence = ['Independent visual/playback verification evidence required']
                else:
                    missing_evidence = ['Incomplete observation facts']
            else:
                missing_evidence = []
            gates.append({'artifact_id': asset['artifact_id'], 'gate': gate, 'status': verdict,
                          'observations': [o['id'] for o in matching],
                          'latest_observed_at': latest['observed_at'] if latest else None,
                          'fresh': fresh,
                          'latest_facts': latest['facts'] if latest else None,
                          'missing_evidence': missing_evidence})
    return gates


def validate_observation_payload(observation, plan, plan_hash, *, now_utc=None):
    """Validate observation fields against its publication plan and return (asset, observed_dt, supersedes)."""
    if not isinstance(observation, dict):
        raise ValueError('Invalid observation fields')
    if observation.get('plan_sha256') != plan_hash:
        raise ValueError('Observation scope differs from publication plan')
    if observation.get('target') != plan.get('target'):
        raise ValueError('Observation scope differs: target differs from publication plan')
    assets = plan.get('assets')
    asset = (
        next((a for a in assets if isinstance(a, dict) and a.get('artifact_id') == observation.get('artifact_id')), None)
        if isinstance(assets, list) else None
    )
    gate = observation.get('gate')
    source = observation.get('source')
    if (not asset or not isinstance(gate, str) or gate not in requirements(asset)
            or not isinstance(source, str) or source not in SOURCES):
        raise ValueError('Observation artifact, gate or source is outside scope')
    for key in ('remote_id', 'evidence_reference'):
        value = observation.get(key)
        if (not isinstance(value, str)
                or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,256}', value)
                or value.lower().startswith(('/', 'file:', 'http:', 'https:'))):
            raise ValueError('Observation references must be sanitized executor identities')
    evidence_sha = observation.get('evidence_sha256')
    if not isinstance(evidence_sha, str) or not re.fullmatch('[0-9a-f]{64}', evidence_sha):
        raise ValueError('Missing or invalid observation evidence SHA-256')
    try:
        validate_observation_facts(gate, observation.get('facts'))
    except ValueError as err:
        raise ValueError(f'Observation has invalid facts: {err}') from err
    observed_at = observation.get('observed_at')
    if not isinstance(observed_at, str):
        raise ValueError('Observation time must be an ISO-8601 string')
    try:
        observed = datetime.fromisoformat(observed_at)
    except ValueError as err:
        raise ValueError('Observation time must be an ISO-8601 string') from err
    reference_now = now_utc or datetime.now(timezone.utc)
    if observed.tzinfo is None or observed > reference_now + timedelta(minutes=5):
        raise ValueError('Observation time must be timezone-aware and not in the future')
    supersedes = observation.get('supersedes', [])
    if (not isinstance(supersedes, list)
            or any(not isinstance(identity, str) or not identity for identity in supersedes)
            or len(set(supersedes)) != len(supersedes)):
        raise ValueError('Supersession requires unique observation identities')
    return asset, observed, supersedes


def validate_exported_observation(expected_id, observation, plan, plan_hash, *, now_utc=None):
    """Validate an exported observation JSON document against the full stored record contract."""
    if not isinstance(observation, dict):
        raise ValueError('Invalid exported observation schema')
    keys = set(observation)
    if not (STORED_OBSERVATION_REQUIRED <= keys) or keys - (STORED_OBSERVATION_REQUIRED | STORED_OBSERVATION_OPTIONAL):
        raise ValueError('Invalid exported observation schema')
    if type(observation.get('schema_version')) is not int or observation['schema_version'] != 1:
        raise ValueError('Invalid exported observation schema')
    obs_id = observation.get('id')
    if not isinstance(obs_id, str) or not re.fullmatch('[0-9a-f]{32}', obs_id) or obs_id != expected_id:
        raise ValueError('Exported observation identity differs from filename')
    if observation.get('publication_id') != plan.get('id'):
        raise ValueError('Exported observation belongs to another publication')
    created_at = observation.get('created_at')
    if not isinstance(created_at, str):
        raise ValueError('Exported observation has invalid created_at')
    try:
        if datetime.fromisoformat(created_at).tzinfo is None:
            raise ValueError('Exported observation has invalid created_at')
    except ValueError as err:
        raise ValueError('Exported observation has invalid created_at') from err
    if '_commit_event_id' in observation:
        event_id = observation.get('_commit_event_id')
        if not isinstance(event_id, str) or not re.fullmatch('[0-9a-f]{32}', event_id):
            raise ValueError('Invalid exported observation schema')
    asset, observed, _ = validate_observation_payload(observation, plan, plan_hash, now_utc=now_utc)
    expected_verdict = gate_result(asset, observation['gate'], observation['facts'], observation['source'])
    if observation.get('verdict') != expected_verdict:
        raise ValueError('Exported observation verdict differs from observation facts')
    return observation, observed


def validate_exported_approval(expected_id, approval, plan, plan_hash):
    """Validate a sanitized exported upload approval record against the publication plan."""
    if not isinstance(approval, dict) or set(approval) != EXPORTED_APPROVAL_FIELDS:
        raise ValueError('Invalid exported upload approval')
    if type(approval.get('schema_version')) is not int or approval['schema_version'] != 1:
        raise ValueError('Invalid exported upload approval')
    app_id = approval.get('id')
    if not isinstance(app_id, str) or not re.fullmatch('[0-9a-f]{32}', app_id) or app_id != expected_id:
        raise ValueError('Invalid exported upload approval')
    created_at = approval.get('created_at')
    if not isinstance(created_at, str):
        raise ValueError('Invalid exported upload approval')
    try:
        if datetime.fromisoformat(created_at).tzinfo is None:
            raise ValueError('Invalid exported upload approval')
    except ValueError as err:
        raise ValueError('Invalid exported upload approval') from err
    actor = approval.get('actor')
    auth_sha = approval.get('authorization_reference_sha256')
    if (approval.get('stage') != 'upload'
            or not isinstance(actor, str) or not actor.strip()
            or approval.get('publication_id') != plan.get('id')
            or approval.get('plan_sha256') != plan_hash
            or approval.get('target') != plan.get('target')
            or not isinstance(auth_sha, str) or not re.fullmatch('[0-9a-f]{64}', auth_sha)):
        raise ValueError('Invalid exported upload approval')
    return approval


def reduce_observation_supersession(observations):
    """Resolve valid acyclic supersession edges while preserving observations whose supersession is invalid."""
    errors = []
    obs_by_id = {}
    dt_by_id = {}
    for item in observations:
        oid = item.get('id') if isinstance(item, dict) else None
        if not isinstance(oid, str) or not oid or oid in obs_by_id:
            errors.append(f"Exported observation {oid or 'observation'} has duplicate or invalid identity")
            continue
        try:
            obs_dt = datetime.fromisoformat(item['observed_at'])
        except (KeyError, TypeError, ValueError):
            errors.append(f'Exported observation {oid} has invalid observed_at')
            continue
        obs_by_id[oid] = item
        dt_by_id[oid] = obs_dt

    valid_edges = {}
    for oid, item in obs_by_id.items():
        raw_supersedes = item.get('supersedes', [])
        if (not isinstance(raw_supersedes, list)
                or any(not isinstance(sid, str) or not sid for sid in raw_supersedes)
                or len(set(raw_supersedes)) != len(raw_supersedes)):
            errors.append(f'Exported observation {oid} has invalid supersedes list')
            valid_edges[oid] = []
            continue
        edge_ok = True
        for sid in raw_supersedes:
            if sid == oid:
                errors.append(f'Exported observation {oid} supersession cannot reference itself')
                edge_ok = False
                break
            prior = obs_by_id.get(sid)
            if (prior is None
                    or prior.get('artifact_id') != item.get('artifact_id')
                    or prior.get('gate') != item.get('gate')
                    or prior.get('plan_sha256') != item.get('plan_sha256')
                    or prior.get('publication_id') != item.get('publication_id')):
                errors.append(f'Exported observation {oid} supersession crosses observation scope')
                edge_ok = False
                break
            if dt_by_id[sid] > dt_by_id[oid]:
                errors.append(f'Exported observation {oid} supersession cannot use an older observation')
                edge_ok = False
                break
        valid_edges[oid] = list(raw_supersedes) if edge_ok else []

    index_counter = 0
    indices = {}
    lowlink = {}
    on_stack = set()
    scc_stack = []
    cyclic_nodes = set()
    for start in obs_by_id:
        if start in indices:
            continue
        call_stack = [(start, iter(valid_edges.get(start, [])))]
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        scc_stack.append(start)
        on_stack.add(start)
        while call_stack:
            node, children = call_stack[-1]
            try:
                nxt = next(children)
            except StopIteration:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    if lowlink[node] < lowlink[parent]:
                        lowlink[parent] = lowlink[node]
                if lowlink[node] == indices[node]:
                    component = []
                    while True:
                        member = scc_stack.pop()
                        on_stack.remove(member)
                        component.append(member)
                        if member == node:
                            break
                    if len(component) > 1 or node in valid_edges.get(node, ()):
                        cyclic_nodes.update(component)
                continue
            if nxt not in obs_by_id:
                continue
            if nxt not in indices:
                indices[nxt] = lowlink[nxt] = index_counter
                index_counter += 1
                scc_stack.append(nxt)
                on_stack.add(nxt)
                call_stack.append((nxt, iter(valid_edges.get(nxt, []))))
            elif nxt in on_stack and indices[nxt] < lowlink[node]:
                lowlink[node] = indices[nxt]
    for cid in sorted(cyclic_nodes):
        errors.append(f'Exported observation {cid} supersession contains a cycle')

    superseded = {
        sid
        for oid, sids in valid_edges.items()
        if oid not in cyclic_nodes
        for sid in sids
    }
    return [item for item in observations if item.get('id') not in superseded], errors


class ObservationOperations:
    def _find_identical_observation(self, publication_id, observation):
        allowed = {'plan_sha256', 'target', 'artifact_id', 'remote_id', 'gate', 'source',
                   'observed_at', 'evidence_reference', 'evidence_sha256', 'facts', 'supersedes'}
        if (not isinstance(observation, dict)
                or set(observation) - allowed
                or not (allowed - {'supersedes'}) <= set(observation)):
            return None
        raw_supersedes = observation.get('supersedes', [])
        if (not isinstance(raw_supersedes, list)
                or any(not isinstance(item, str) or not item for item in raw_supersedes)
                or len(set(raw_supersedes)) != len(raw_supersedes)):
            return None
        normalized_supersedes = sorted(raw_supersedes)
        records_dir = self.paths.workspace / 'records/remote-observations'
        if not records_dir.exists():
            return None
        existing_records = [self._read('remote-observations', path.stem)
                            for path in sorted(records_dir.glob('*.json'))]
        existing_records = [r for r in existing_records if r.get('publication_id') == publication_id]
        superseded = {identity for item in existing_records for identity in item.get('supersedes', [])}
        compare_keys = (
            'plan_sha256', 'target', 'artifact_id', 'remote_id', 'gate',
            'source', 'observed_at', 'evidence_reference', 'evidence_sha256', 'facts',
        )
        for existing in existing_records:
            if existing['id'] in superseded:
                continue
            if (all(existing.get(k) == observation.get(k) for k in compare_keys)
                    and sorted(existing.get('supersedes', [])) == normalized_supersedes):
                return existing
        return None

    def record_observations_batch(self, publication_id, payload, evidence):
        items = payload.get('observations') if isinstance(payload, dict) else payload
        if not isinstance(items, list) or not items:
            raise ValueError('Batch observation requires a nonempty observations list')
        if not isinstance(evidence, bytes) or not evidence:
            raise ValueError('Observation evidence bytes must be nonempty')
        evidence_digest = hashlib.sha256(evidence).hexdigest()
        results = []
        recorded_count = duplicate_count = error_count = 0
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                error_count += 1
                results.append({'index': idx, 'artifact_id': None, 'gate': None, 'status': 'error',
                                'observation_id': None, 'verdict': None, 'error': 'Invalid observation fields'})
                continue
            existing = self._find_identical_observation(publication_id, item)
            if existing is not None and item.get('evidence_sha256') == evidence_digest:
                duplicate_count += 1
                results.append({'index': idx, 'artifact_id': existing['artifact_id'], 'gate': existing['gate'],
                                'status': 'duplicate', 'observation_id': existing['id'],
                                'verdict': existing['verdict'], 'error': None})
                continue
            try:
                saved = self.record_observation(publication_id, item, evidence)
                recorded_count += 1
                results.append({'index': idx, 'artifact_id': saved['artifact_id'], 'gate': saved['gate'],
                                'status': 'recorded', 'observation_id': saved['id'],
                                'verdict': saved['verdict'], 'error': None})
            except (ValueError, TypeError) as err:
                error_count += 1
                results.append({'index': idx, 'artifact_id': item.get('artifact_id'), 'gate': item.get('gate'),
                                'status': 'error', 'observation_id': None, 'verdict': None, 'error': str(err)})
        return {'publication_id': publication_id, 'remote_write': False, 'total': len(items),
                'recorded_count': recorded_count, 'duplicate_count': duplicate_count,
                'error_count': error_count, 'all_succeeded': error_count == 0, 'results': results}

    def record_observation(self, publication_id, observation, evidence):
        from record_primitives import canonical, identifier
        allowed = {'plan_sha256', 'target', 'artifact_id', 'remote_id', 'gate', 'source',
                   'observed_at', 'evidence_reference', 'evidence_sha256', 'facts', 'supersedes'}
        if not isinstance(observation, dict):
            raise ValueError('Invalid observation fields')
        if 'observations' in observation and isinstance(observation.get('observations'), list):
            raise ValueError(
                "Invalid observation fields: received a wrapper containing 'observations'; "
                'pass a single item from .observations[] to publication observe'
            )
        if set(observation) - allowed or not allowed - {'supersedes'} <= set(observation):
            raise ValueError('Invalid observation fields')
        if (not isinstance(evidence, bytes) or not evidence
                or not isinstance(observation['evidence_sha256'], str)
                or not re.fullmatch('[0-9a-f]{64}', observation['evidence_sha256'])
                or hashlib.sha256(evidence).hexdigest() != observation['evidence_sha256']):
            raise ValueError('Observation evidence bytes differ from evidence SHA-256')
        with self.transaction():
            plan = self._read('publications', publication_id, 'plan')
            plan_hash = hashlib.sha256(canonical(plan)).hexdigest()
            asset, observed, supersedes = validate_observation_payload(observation, plan, plan_hash)
            gate = observation['gate']; source = observation['source']; facts = observation['facts']
            for identity in supersedes:
                try:
                    prior = self._read('remote-observations', identity)
                except FileNotFoundError as error:
                    raise ValueError(f'Unknown superseded observation identity: {identity}') from error
                if any(prior[key] != observation[key] for key in ('artifact_id', 'gate', 'plan_sha256')) or prior['publication_id'] != publication_id:
                    raise ValueError('Supersession crosses observation scope')
                if datetime.fromisoformat(prior['observed_at']) > observed:
                    raise ValueError('Supersession cannot use an older observation')
            return self._record('remote-observations', {'id': identifier(), 'publication_id': publication_id,
                **observation, 'supersedes': supersedes,
                'verdict': gate_result(asset, gate, facts, source)})

    def retain_observation_evidence(self, observation_id, evidence, actor):
        from record_primitives import canonical, identifier
        from pathlib import Path
        with self.transaction():
            observation = self._read('remote-observations', observation_id)
            if (not isinstance(evidence, bytes) or not evidence
                    or hashlib.sha256(evidence).hexdigest() != observation['evidence_sha256']):
                raise ValueError('Observation evidence bytes differ from recorded hash')
            plan = self._read('publications', observation['publication_id'], 'plan')
            if (hashlib.sha256(canonical(plan)).hexdigest() != observation['plan_sha256']
                    or plan['target'] != observation['target']):
                raise ValueError('Observation scope differs from publication plan')
            self._verify_publication_archive(plan)
            delivery = self._read('deliveries', plan['delivery_id'])
            candidate = self._read('candidates', delivery['candidate_id'])
        attempt = self.start_attempt(candidate['run_id'], 'observation-evidence', actor)
        try:
            source = Path(attempt['work_path']) / 'evidence.bin'
            source.write_bytes(evidence)
            artifact = self.register(attempt['id'], source, 'observation-evidence',
                                     media_type='application/octet-stream', inputs=[observation['artifact_id']])
            summary_path = Path(attempt['work_path']) / 'summary.json'
            summary_path.write_bytes(canonical(observation_summary(observation)))
            summary = self.register(attempt['id'], summary_path, 'observation-summary',
                                    media_type='application/json', inputs=[artifact['id']])
            with self.transaction():
                current = self._read('remote-observations', observation_id)
                if current != observation:
                    raise ValueError('Observation changed during evidence retention')
                binding = self._record('observation-evidence', {'id': identifier(), 'observation_id': observation_id,
                    'publication_id': observation['publication_id'], 'artifact_id': artifact['id'],
                    'evidence_sha256': observation['evidence_sha256'], 'actor': actor,
                    'summary_artifact_id': summary['id'], 'summary_sha256': summary['sha256']})
            self.finish_attempt(attempt['id'], 'succeeded')
            return binding
        except (KeyboardInterrupt, SystemExit):
            self.finish_attempt(attempt['id'], 'cancelled', reason='Observation evidence retention cancelled')
            raise
        except Exception:
            self.finish_attempt(attempt['id'], 'failed', reason='Observation evidence retention failed')
            raise

    def _verify_observation_summary(self, binding, observation):
        from record_primitives import canonical
        if (not isinstance(binding.get('summary_artifact_id'), str)
                or not re.fullmatch('[0-9a-f]{32}', binding['summary_artifact_id'])
                or not isinstance(binding.get('summary_sha256'), str)
                or not re.fullmatch('[0-9a-f]{64}', binding['summary_sha256'])):
            raise ValueError('Missing or invalid observation summary binding')
        summary = self.verify_artifact(binding['summary_artifact_id'])
        expected = canonical(observation_summary(observation))
        if (summary['role'] != 'observation-summary'
                or summary['inputs'] != [binding['artifact_id']]
                or summary['sha256'] != binding['summary_sha256']
                or self.object_path(summary['sha256']).read_bytes() != expected):
            raise ValueError('Observation summary differs from evidence binding')
        errors = self.source_eligibility_errors(summary['id'])
        if errors:
            raise ValueError('Observation evidence producer is incomplete: ' + '; '.join(errors))
        return summary

    def persist_observation_evidence(self, evidence_id, backend, backend_root=None):
        from external_media_store import persist_managed
        with self.transaction():
            binding = self._read('observation-evidence', evidence_id)
            observation = self._read('remote-observations', binding['observation_id'])
            artifact = self.verify_artifact(binding['artifact_id'])
            self._verify_observation_summary(binding, observation)
            errors = self.source_eligibility_errors(artifact['id'])
            if errors:
                raise ValueError('Observation evidence producer is incomplete: ' + '; '.join(errors))
            if (binding['publication_id'] != observation['publication_id']
                    or artifact['role'] != 'observation-evidence'
                    or artifact['sha256'] != observation['evidence_sha256']
                    or binding['evidence_sha256'] != observation['evidence_sha256']):
                raise ValueError('Observation evidence binding differs from managed artifact')
        return persist_managed(self, artifact['id'], backend, backend_root)

    def _publication_state(self, publication_id, max_age_seconds=86400):
        from record_primitives import safe_id
        safe_id(publication_id)
        from record_primitives import canonical
        if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or max_age_seconds <= 0:
            raise ValueError('Observation freshness must be positive seconds')
        try:
            plan = self._read('publications', publication_id, 'plan')
        except FileNotFoundError:
            portable_dir = self.paths.publications / publication_id
            plan_file = portable_dir / 'plan.json'
            if plan_file.is_file() or plan_file.is_symlink():
                import json
                from configuration_layers import _read_regular
                from publication_lifecycle import inspect_portable_publication
                archive_root = self.paths.project
                archive_root_error = None
                try:
                    exported_plan = json.loads(_read_regular(plan_file))
                    if isinstance(exported_plan, dict) and exported_plan.get('archive_repository') is not None:
                        try:
                            archive_root = self._archive_repository(exported_plan['archive_repository'])
                        except (ValueError, OSError) as err:
                            archive_root_error = str(err)
                    return inspect_portable_publication(
                        archive_root,
                        portable_dir,
                        max_age_seconds=max_age_seconds,
                        archive_root_error=archive_root_error,
                        expected_publication_id=publication_id,
                    )
                except (ValueError, OSError):
                    pass
            return {'publication_id': publication_id, 'delivery_id': None, 'status': 'FAIL',
                    'remote_verified': False, 'remote_write': False, 'gates': [],
                    'evidence_custody': {'records': [], 'versions': [],
                        'errors': ['Publication plan could not be verified.'], 'writes_performed': False},
                    'remote_media_verified': False, 'archive_verified': False,
                    'retrieval_verified': False, 'upload_approval': 'pending',
                    'max_age_seconds': max_age_seconds, 'approval_errors': [],
                    'reason': 'Publication plan could not be verified. Inspect saved records before retrying.'}
        except (ValueError, OSError):
            # An unreadable plan cannot supply trusted delivery or media identities.
            return {'publication_id': publication_id, 'delivery_id': None, 'status': 'FAIL',
                    'remote_verified': False, 'remote_write': False, 'gates': [],
                    'evidence_custody': {'records': [], 'versions': [],
                        'errors': ['Publication plan could not be verified.'], 'writes_performed': False},
                    'remote_media_verified': False, 'archive_verified': False,
                    'retrieval_verified': False, 'upload_approval': 'pending',
                    'max_age_seconds': max_age_seconds, 'approval_errors': [],
                    'reason': 'Publication plan could not be verified. Inspect saved records before retrying.'}
        plan_hash = hashlib.sha256(canonical(plan)).hexdigest()
        observations = [self._read('remote-observations', path.stem)
                        for path in (self.paths.workspace / 'records/remote-observations').glob('*.json')]
        observations = [o for o in observations if o['publication_id'] == publication_id]
        active, sup_errors = reduce_observation_supersession(observations)
        gates = evaluate_publication_gates(plan['assets'], active, max_age_seconds=max_age_seconds)
        approvals = self._approval_status_records()
        approved = any(not errors and self._upload_approval_matches(a, plan, plan_hash) for a, errors in approvals)
        from pathlib import Path
        from delivery_lifecycle import verify_archive
        from publication_lifecycle import committed_archive
        import json
        try:
            self._require_retrieval_proof(plan)
            retrieval_verified = True
        except ValueError:
            retrieval_verified = False
        archive_verified = False
        try:
            self._verify_publication_archive(plan)
            archive_verified = True
        except (ValueError, OSError):
            pass
        statuses = {item['status'] for item in gates}
        status = ('CONFLICT' if 'CONFLICT' in statuses
                  else 'FAIL' if 'FAIL' in statuses or not archive_verified or not retrieval_verified or sup_errors
                  else 'PASS' if statuses == {'PASS'} and approved else 'UNKNOWN')
        return {'publication_id': publication_id, 'delivery_id': plan['delivery_id'], 'status': status,
                'remote_verified': status == 'PASS', 'remote_write': False, 'gates': gates,
                'evidence_custody': self._evidence_custody(publication_id, hashlib.sha256(canonical(plan)).hexdigest()),
                'remote_media_verified': statuses == {'PASS'}, 'archive_verified': archive_verified,
                'retrieval_verified': retrieval_verified,
                'upload_approval': 'approved' if approved else 'pending', 'max_age_seconds': max_age_seconds,
                'approval_errors': [{'id': a['id'], 'errors': errors} for a, errors in approvals if errors],
                'reason': 'Derived from bound executor observations; missing or stale evidence remains UNKNOWN'}

    def _evidence_custody(self, publication_id, plan_hash):
        records = []
        try:
            for path in sorted((self.paths.workspace / 'records/observation-evidence').glob('*.json')):
                binding = self._read('observation-evidence', path.stem)
                if binding['publication_id'] != publication_id:
                    continue
                observation = self._read('remote-observations', binding['observation_id'])
                artifact = self.verify_artifact(binding['artifact_id'])
                self._verify_observation_summary(binding, observation)
                if (observation['publication_id'] != publication_id or observation['plan_sha256'] != plan_hash
                        or artifact['role'] != 'observation-evidence'
                        or artifact['sha256'] != observation['evidence_sha256']
                        or binding['evidence_sha256'] != observation['evidence_sha256']):
                    raise ValueError('Invalid evidence custody scope')
                records.append({'evidence_id': binding['id'], 'observation_id': observation['id'],
                    'artifact_id': artifact['id'], 'sha256': artifact['sha256'],
                    'producer_succeeded': not self.source_eligibility_errors(artifact['id'])})
            versions = self._observation_evidence_exports(publication_id, plan_hash)
            return {'records': records, 'versions': versions, 'errors': [], 'writes_performed': False}
        except (ValueError, OSError, KeyError, TypeError):
            return {'records': records, 'versions': [],
                    'errors': ['Evidence custody could not be verified. Inspect saved records before retrying.'],
                    'writes_performed': False}

    def _observation_evidence_exports(self, publication_id, plan_hash):
        exports = []
        records = self.paths.workspace / 'records'
        for path in (records / 'observation-evidence').glob('*.json'):
            binding = self._read('observation-evidence', path.stem)
            observation = self._read('remote-observations', binding['observation_id'])
            if observation['publication_id'] != publication_id or observation['plan_sha256'] != plan_hash:
                continue
            artifact = self.verify_artifact(binding['artifact_id'])
            self._verify_observation_summary(binding, observation)
            errors = self.source_eligibility_errors(artifact['id'])
            if errors:
                raise ValueError('Observation evidence producer is incomplete: ' + '; '.join(errors))
            if (binding['publication_id'] != publication_id or artifact['role'] != 'observation-evidence'
                    or binding['evidence_sha256'] != observation['evidence_sha256']
                    or artifact['sha256'] != observation['evidence_sha256']):
                raise ValueError('Observation evidence binding differs from managed artifact')
            for external_path in (records / 'external-media').glob('*.json'):
                saved = self._read('external-media', external_path.stem)
                if saved['artifact_id'] != artifact['id']:
                    continue
                reference = saved.get('reference')
                fields = {'schema_version', 'provider', 'backend', 'object_id', 'version', 'sha256', 'size_bytes'}
                if (saved.get('retrieval_verified') is not True or not isinstance(reference, dict)
                        or set(reference) != fields or type(reference.get('schema_version')) is not int
                        or reference['schema_version'] != 1 or reference['provider'] != 'filesystem'
                        or not isinstance(reference['backend'], str)
                        or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', reference['backend'])
                        or reference['sha256'] != artifact['sha256']
                        or reference['version'] != artifact['sha256']
                        or reference['object_id'] != 'sha256:' + artifact['sha256']
                        or type(reference['size_bytes']) is not int or reference['size_bytes'] != artifact['size_bytes']):
                    raise ValueError('Invalid portable observation evidence reference')
                exports.append({'schema_version': 1, 'id': saved['id'], 'observation_id': observation['id'],
                    'publication_id': publication_id, 'plan_sha256': plan_hash,
                    'evidence_sha256': observation['evidence_sha256'], 'reference': reference,
                    'summary': observation_summary(observation), 'summary_sha256': binding['summary_sha256']})
        return exports

    def _export_observation_records(self, publication_id, plan_hash):
        from record_primitives import canonical
        root = self.paths.publications / publication_id
        count = 0
        def export(category, identity, data):
            path = root / category / (identity + '.json')
            if path.resolve() != path:
                raise ValueError('Publication evidence path is symlinked')
            if path.exists():
                if path.read_bytes() != canonical(data):
                    raise ValueError('Existing immutable publication evidence differs')
            else:
                self._write_path(path, data)
        for path in (self.paths.workspace / 'records/remote-observations').glob('*.json'):
            observation = self._read('remote-observations', path.stem)
            if observation['publication_id'] == publication_id and observation['plan_sha256'] == plan_hash:
                export('observations', observation['id'], observation)
                count += 1
        for evidence in self._observation_evidence_exports(publication_id, plan_hash):
            export('evidence', evidence['id'], evidence)
        plan = self._read('publications', publication_id, 'plan')
        exported_approvals = []
        for path in (self.paths.workspace / 'records/approvals').glob('*.json'):
            approval = self._read('approvals', path.stem)
            if self._upload_approval_matches(approval, plan, plan_hash):
                sanitized = {key: approval[key] for key in ('schema_version', 'created_at', 'id', 'stage', 'actor',
                    'publication_id', 'plan_sha256', 'target')}
                sanitized['authorization_reference_sha256'] = hashlib.sha256(approval['authorization_reference'].encode()).hexdigest()
                export('approvals', approval['id'], sanitized)
                exported_approvals.append(sanitized)
        state = self._publication_state(publication_id)
        gates_by_asset = {}
        for g in state.get('gates', []):
            gates_by_asset.setdefault(g['artifact_id'], []).append({
                'gate': g['gate'],
                'status': g['status'],
                'latest_observed_at': g.get('latest_observed_at'),
                'fresh': g.get('fresh'),
                'missing_evidence': g.get('missing_evidence', []),
            })
        ev_refs = sorted(
            {(obs['evidence_reference'], obs['evidence_sha256'])
             for p in (self.paths.workspace / 'records/remote-observations').glob('*.json')
             for obs in [self._read('remote-observations', p.stem)]
             if obs['publication_id'] == publication_id and obs['plan_sha256'] == plan_hash}
        )
        summary = {
            'schema_version': 1,
            'publication_id': publication_id,
            'delivery_id': plan.get('delivery_id'),
            'plan_sha256': plan_hash,
            'manifest_sha256': plan.get('manifest_sha256'),
            'target': plan.get('target'),
            'archive_policy': plan.get('archive_policy'),
            'asc_guidance': plan.get('asc_guidance'),
            'upload_approvals': sorted(exported_approvals, key=lambda item: item['id']),
            'assets': [
                {
                    'artifact_id': asset['artifact_id'],
                    'path': asset['path'],
                    'role': asset['role'],
                    **({'surface': asset['surface']} if 'surface' in asset else {}),
                    'sha256': asset['sha256'],
                    **({'source_checksum': asset['source_checksum']} if 'source_checksum' in asset else {}),
                    'gates': gates_by_asset.get(asset['artifact_id'], []),
                }
                for asset in plan.get('assets', [])
            ],
            'evidence_references': [{'evidence_reference': ref, 'evidence_sha256': sha} for ref, sha in ev_refs],
            'remote_write': False,
        }
        summary_path = root / 'handoff-summary.json'
        if summary_path.is_symlink():
            raise ValueError('Publication handoff summary path is symlinked')
        summary_bytes = canonical(summary)
        if not summary_path.exists() or summary_path.read_bytes() != summary_bytes:
            from safe_staging import staged_file
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            with staged_file(summary_path.parent) as staged:
                staged.stream.write(summary_bytes)
                staged.sync()
                staged.replace(summary_path)
        return count
