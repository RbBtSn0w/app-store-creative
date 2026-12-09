"""Extract a selected preview frame under the shared artifact lifecycle."""
import json
import math
import re
from pathlib import Path
import subprocess
from record_primitives import canonical


def timestamp_from_time_code(value, fps):
    if (not isinstance(value, str) or not re.fullmatch(r'\d{2}:\d{2}:\d{2}:\d{2}', value)
            or isinstance(fps, bool) or not isinstance(fps, (int, float))
            or not math.isfinite(fps) or not 0 < fps <= 30):
        raise ValueError('Poster requires an HH:MM:SS:FF time code and valid preview fps')
    hours, minutes, seconds, frames = map(int, value.split(':'))
    if minutes >= 60 or seconds >= 60 or frames >= fps:
        raise ValueError('Poster time code is outside the preview frame rate')
    return hours * 3600 + minutes * 60 + seconds + frames / fps


def extract(source, output, timestamp, *, frame=None, source_sha=None, cache_root=None):
    from media_tool_identity import MediaTools
    from fractions import Fraction
    import preview_render_cache as cache
    tools = MediaTools()
    probe = json.loads(subprocess.run([tools.paths['ffprobe'], '-v', 'error', '-show_streams',
        '-show_format', '-of', 'json', str(source)], check=True, capture_output=True,
        text=True, timeout=30).stdout)
    videos = [item for item in probe['streams'] if item.get('codec_type') == 'video']
    duration = float(probe['format']['duration'])
    if len(videos) != 1 or not math.isfinite(duration) or timestamp >= duration:
        raise ValueError('Poster timestamp must address a single finite video stream')
    video = videos[0]
    if frame is None:
        selection = ['-ss', str(timestamp)]
    else:
        fps = Fraction(video['r_frame_rate'])
        if (type(frame) is not int or frame < 0 or not fps
                or abs(timestamp - float(frame / fps)) > 0.000001):
            raise ValueError('Poster frame disagrees with the final video frame rate')
        selection = ['-vf', f'select=eq(n\\,{frame})']
    key = cache.fingerprint([source_sha, frame, timestamp, tools.evidence, 'poster-v2'])
    with cache.entry(cache_root, 'poster', key) as cached:
        outputs = {'poster.png': output}
        reused = cache.restore(cached, outputs)
        if not reused:
            subprocess.run([tools.paths['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin', '-i', str(source),
                *selection, '-frames:v', '1', '-an', '-n', str(output)],
                check=True, capture_output=True, timeout=60)
        verify_frame(output, video, tools)
        if source_sha is not None:
            from record_primitives import digest
            if digest(source) != source_sha:
                raise ValueError('Preview changed during poster extraction')
        tools.verify()
        if not reused:
            cache.remember(cached, outputs)
    return {'tools': tools.evidence, 'width': video['width'], 'height': video['height'],
            'duration': duration, 'fps': video['r_frame_rate'], 'time_base': video['time_base'],
            'frame_index': frame, 'reused': reused}


def verify_frame(output, video, tools):
    subprocess.run([tools.paths['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-xerror', '-i',
        str(output), '-f', 'null', '-'], check=True, capture_output=True, timeout=30)
    frame = json.loads(subprocess.run([tools.paths['ffprobe'], '-v', 'error', '-show_streams',
        '-of', 'json', str(output)], check=True, capture_output=True, text=True,
        timeout=30).stdout)['streams']
    if (len(frame) != 1 or frame[0]['codec_name'] != 'png'
            or frame[0]['width'] != video['width'] or frame[0]['height'] != video['height']):
        raise ValueError('Poster frame is not a decodable PNG matching the video')


def produce(core, run_id, preview_id, timestamp, owner, retry_of=None, *, frame=None, cache_root=None):
    if isinstance(timestamp, bool) or not math.isfinite(timestamp) or timestamp < 0:
        raise ValueError('Poster timestamp must be finite and nonnegative')
    source = core.verify_artifact(preview_id)
    outcome = core._path('attempts', source['attempt_id'], 'outcome')
    if (source['role'] != 'preview' or source['partial'] or not outcome.exists()
            or core._read('attempts', source['attempt_id'], 'outcome')['status'] != 'succeeded'):
        raise ValueError('Poster requires a completed preview artifact')
    if retry_of:
        previous = core._read('attempts', retry_of, 'started')
        outcome_path = core._path('attempts', retry_of, 'outcome')
        if (previous['run_id'] != run_id or previous['stage'] != 'poster' or not outcome_path.exists()
                or core._read('attempts', retry_of, 'outcome')['status'] not in ('failed', 'cancelled', 'interrupted')):
            raise ValueError('Poster retry requires an unsuccessful terminal poster attempt in the same run')
    attempt = core.start_attempt(run_id, 'poster', owner, retry_of=retry_of)
    work = Path(attempt['work_path']); output = work / 'poster.png'
    dependencies = [preview_id]
    source_logical = source.get('logical_path') or 'preview/app_preview.mp4'
    preview_dir = Path(source_logical).parent.as_posix()
    logical_poster = f'{preview_dir}/poster.png' if preview_dir != '.' else 'preview/poster.png'
    evidence_prefix = f'evidence/{preview_dir}' if preview_dir != 'preview' else 'evidence'
    logical_plan = f'{evidence_prefix}/poster-plan.json'
    logical_receipt = f'{evidence_prefix}/poster-receipt.json'
    try:
        with core.keep_lease(attempt['id']):
            plan_path = work / 'poster-plan.json'
            plan_path.write_bytes(canonical({'schema_version':1, 'kind':'preview-poster-plan',
                'source_artifact_id':preview_id, 'source_sha256':source['sha256'],
                'timestamp_seconds':timestamp, 'output':f'media/{logical_poster}'}))
            plan = core.register(attempt['id'], plan_path, 'source', inputs=[preview_id],
                                 logical_path=logical_plan, experiment_provenance=source.get('experiment_provenance'))
            dependencies.append(plan['id'])
            options = {'frame': frame, 'source_sha': source['sha256'], 'cache_root': cache_root} if frame is not None else {}
            media = extract(core.object_path(source['sha256']), output, timestamp, **options)
            receipt_path = work / 'poster-receipt.json'
            receipt_path.write_bytes(canonical({'schema_version':1, 'kind':'preview-poster',
                'source_artifact_id':preview_id, 'source_sha256':source['sha256'],
                'timestamp_seconds':timestamp, 'media':media, 'output':f'media/{logical_poster}',
                'uploaded':False, 'visual_approval_granted':False}))
            receipt = core.register(attempt['id'], receipt_path, 'producer-evidence',
                inputs=dependencies, logical_path=logical_receipt, experiment_provenance=source.get('experiment_provenance'))
            poster = core.register(attempt['id'], output, 'poster',
                inputs=dependencies + [receipt['id']], logical_path=logical_poster, experiment_provenance=source.get('experiment_provenance'))
            core.finish_attempt(attempt['id'], 'succeeded')
            return {'run_id':run_id, 'attempt_id':attempt['id'], 'status':'succeeded',
                    'poster_artifact_id':poster['id'], 'evidence_artifact_id':receipt['id'],
                    'approval_granted':False, 'reused':media.get('reused', False)}
    except BaseException as error:
        try:
            if output.is_file():
                core.register(attempt['id'], output, 'poster', partial=True,
                    inputs=dependencies, logical_path=logical_poster, experiment_provenance=source.get('experiment_provenance'))
            core.finish_attempt(attempt['id'], 'cancelled' if isinstance(error, KeyboardInterrupt)
                                else 'failed', str(error) or type(error).__name__)
        except Exception as evidence_error:
            error.add_note('Could not finish poster evidence: ' + str(evidence_error))
        raise
