"""Recording adapter registers real executor evidence without UI test side effects."""
import hashlib
import json
from unittest.mock import patch
import unittest
import test_artifact_lifecycle as fixtures


def fixture_execution_identity():
    return {'compiler': {'name': 'swiftc', 'version': 'fixture-test', 'executable_sha256': 'a' * 64,
                         'sdk_version': '0.0', 'target': 'arm64-apple-macosx15.0'},
            'recorder_executable_sha256': 'b' * 64,
            'probe_tools': [{'name': 'ffprobe', 'version': 'fixture-test', 'executable_sha256': 'c' * 64}],
            'environment': {'os': 'fixture', 'os_version': 'fixture', 'architecture': 'fixture'}}


class ManagedRecordingTests(unittest.TestCase):
    setUp = fixtures.ArtifactLifecycleTests.setUp

    def test_same_native_window_is_busy_across_independent_projects(self):
        from managed_recording import record
        from artifact_lifecycle import Lifecycle

        second = Lifecycle(self.root / 'second', {**self.cfg, 'project': {'id': 'second'}})
        first_run = self.store.start_run({})['id']
        second_run = second.start_run({})['id']
        called = []

        def recorder(plan, output, receipt):
            called.append(plan['window_id'])
            if len(called) == 1:
                with self.assertRaisesRegex(ValueError, 'already recording'):
                    record(second, second_run, 'test.app.dev', 421553, 15, 1920, 1080, 30, 'source.mov', 'studio')
            raise ValueError('Synthetic recording stopped')

        with patch('managed_recording.run_recorder', side_effect=recorder):
            with self.assertRaisesRegex(ValueError, 'Synthetic recording stopped'):
                record(self.store, first_run, 'test.app.dev', 421553, 15, 1920, 1080, 30, 'source.mov', 'cli')
        self.assertEqual(called, [421553])
        self.assertEqual(second.status(second_run)['attempts'], [])

    def test_failed_short_trial_stops_before_the_capture_driver(self):
        import preview_capture

        plan = {'story': 'scoped-copy', 'variant': 'en-US/mac_16_10', 'sourceRevision': 'build-1',
                'application': {'bundleId': 'test.app.dev', 'width': 1920, 'height': 1080, 'fps': 30}}
        task = {'shot': 'copy', 'ready': 'preview', 'outcome': 'copied', 'leadMs': 250, 'holdMs': 650,
                'tailMs': 250, 'actionTimeoutMs': 5000, 'status': 'capture', 'fingerprint': 'f' * 64, 'sourceInputs': {}}
        observed = {}

        def trial(plan, output, receipt):
            self.assertLessEqual(plan['duration'], 2)
            output.write_bytes(b'failed trial')

        with (patch.object(preview_capture, 'windows', return_value=[
                  {'window_id': 42, 'bundle_id': 'test.app.dev', 'owner_pid': 123, 'width': 960, 'height': 540}]),
              patch('managed_recording.run_recorder', side_effect=trial),
              patch('preview_take.trial_clip', return_value={'blackIntervals': [[0, 1.2]], 'status': 'blank'}),
              patch('recording_session.record', side_effect=AssertionError('Full driver ran before the trial passed'))):
            with self.assertRaisesRegex(ValueError, 'trial.*blank'):
                preview_capture.record_shot(self.store, plan, task, 42, 'preview', 'studio',
                                            notify=lambda event, **details: observed.update({event: details}))
        attempt = self.store.status(observed['attempt']['runId'])['attempts'][0]
        self.assertEqual(attempt['outcome']['status'], 'failed')
        self.assertEqual(observed['preflight']['status'], 'failed')

    def test_verified_take_can_be_bound_to_a_later_release_with_unchanged_inputs(self):
        import preview_capture
        from record_primitives import digest

        journey = self.root / 'journey.json'
        journey.write_text('{"fixture": "copy"}')
        task = {'shot': 'copy', 'outcome': 'copied', 'fingerprint': 'f' * 64, 'sourceInputs': {'journey.json': digest(journey)}}
        plan = {'story': 'copy', 'variant': 'en-US/mac_16_10', 'sourceRevision': 'build-1',
                'application': {'bundleId': 'test.app.dev', 'width': 1920, 'height': 1080, 'fps': 30}}
        run = self.store.start_run(preview_capture._target(plan, task), source_hashes=task['sourceInputs'])
        attempt = self.store.start_attempt(run['id'], 'capture-video', 'test')
        work = self.store.work_path(attempt['id'])
        video, receipt = work / 'take.mov', work / 'receipt.json'
        video.write_bytes(b'verified take from the first build')
        receipt.write_text(json.dumps({'kind': 'managed-window-recording', 'completion': {'stop_reason': 'requested'},
                                       'plan': {'bundle_id': 'test.app.dev', 'width': 1920, 'height': 1080, 'fps': 30,
                                                'adapter': 'ScreenCaptureKit', 'capture_scope': 'window'},
                                       'output': {'sha256': digest(video)}, 'session': {'outcome': 'copied'}}))
        evidence = self.store.register(attempt['id'], receipt, 'producer-evidence')
        take = self.store.register(attempt['id'], video, 'capture', logical_path='takes/copy.mov', inputs=[evidence['id']])
        self.store.finish_attempt(attempt['id'], 'succeeded')

        current = {**plan, 'sourceRevision': 'build-2'}
        reuse = preview_capture.materialize_with_evidence(self.store, current, task, take['id'])
        self.assertEqual(reuse['capturedRevision'], 'build-1')
        self.assertEqual(reuse['requestedRevision'], 'build-2')
        self.assertEqual(digest(self.root / reuse['source']), take['sha256'])
        with self.assertRaisesRegex(ValueError, 'input fingerprint'):
            preview_capture.materialize_with_evidence(self.store, current, {**task, 'sourceInputs': {}}, take['id'])
        journey.write_text('{"fixture": "changed"}')
        with self.assertRaisesRegex(ValueError, 'task input changed'):
            preview_capture.materialize_with_evidence(self.store, current, task, take['id'])

    def test_capture_and_portable_receipt_are_linked(self):
        from managed_recording import record
        run = self.store.start_run({})
        def recorder(plan, output, receipt):
            output.write_bytes(b'recording fixture')
            native = output.with_name(output.stem + '.native.mov'); native.write_bytes(b'native fixture')
            native_sha = hashlib.sha256(native.read_bytes()).hexdigest()
            output_sha = hashlib.sha256(output.read_bytes()).hexdigest()
            native_probe = {'format': {'filename':str(native),'duration':'15',
                'tags': {'comment': 'synthetic-private-native-comment'}}, 'streams':[{
                'codec_type':'video','codec_name':'h264','width':1920,'height':1080,'avg_frame_rate':'24/1'}]}
            receipt.write_text(json.dumps({'plan':plan,'command':['/tmp/helper'],
                'execution_identity':fixture_execution_identity(),
                'native_output':{'path':str(native),'sha256':native_sha},
                'normalization':{'native_sha256':native_sha,'output_sha256':output_sha,
                    'native_probe':native_probe,'command':['/tmp/ffmpeg','-i',str(native),str(output)],
                    'tools':[{'name':'ffmpeg','version':'fixture-test','executable_sha256':'d'*64},
                             {'name':'ffprobe','version':'fixture-test','executable_sha256':'c'*64}]},
                'compile_command':['xcrun','swiftc','/tmp/source.swift'], 'recorder_source_sha256':'a'*64,
                'output':{'path':str(output),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
                    'probe':{'format':{'filename':str(output),'duration':'15'}, 'streams':[{'codec_type':'video','codec_name':'h264','width':1920,'height':1080,'avg_frame_rate':'30/1'}]}}}))
        with patch('managed_recording.run_recorder', side_effect=recorder):
            result = record(self.store,run['id'],'test.app.dev',42,15,1920,1080,30,'sources/take.mov','agent')
        capture = self.store.verify_artifact(result['capture_artifact_id'])
        self.assertEqual(capture['role'],'capture'); self.assertEqual(len(capture['inputs']),1)
        evidence = self.store.verify_artifact(capture['inputs'][0])
        data = self.store.object_path(evidence['sha256']).read_text()
        self.assertNotIn(str(self.root),data); self.assertNotIn('/tmp/helper',data)
        self.assertNotIn('synthetic-private-native-comment', data)
        self.assertEqual(len(evidence['inputs']), 1)
        native = self.store.verify_artifact(evidence['inputs'][0])
        self.assertTrue(native['logical_path'].endswith('.native.mov'))
        self.assertEqual(self.store.object_path(native['sha256']).read_bytes(), b'native fixture')

    def test_recording_failure_preserves_partial_capture_and_reason(self):
        from managed_recording import record
        run = self.store.start_run({})
        def recorder(plan, output, receipt):
            output.write_bytes(b'partial'); raise ValueError('Screen capture unavailable')
        with patch('managed_recording.run_recorder', side_effect=recorder):
            with self.assertRaisesRegex(ValueError,'Screen capture unavailable'):
                record(self.store,run['id'],'test.app.dev',42,15,1920,1080,30,'sources/take.mov','agent')
        self.assertEqual(self.store.status(run['id'])['attempts'][0]['outcome']['status'],'failed')
        artifacts=[self.store._read('artifacts',path.stem) for path in (self.store.paths.workspace/'records/artifacts').glob('*.json')]
        self.assertTrue(any(item['partial'] and item['role']=='capture' for item in artifacts))

    def test_failed_normalization_keeps_native_take_as_partial(self):
        from managed_recording import record
        run = self.store.start_run({})
        def recorder(plan, output, receipt):
            output.with_name(output.stem + '.native.mov').write_bytes(b'native acquisition')
            raise ValueError('Normalization failed')
        with patch('managed_recording.run_recorder', side_effect=recorder):
            with self.assertRaisesRegex(ValueError, 'Normalization failed'):
                record(self.store,run['id'],'test.app.dev',42,15,1920,1080,30,
                       'sources/take.mov','agent')
        artifacts = [self.store._read('artifacts', path.stem) for path in
                     (self.store.paths.workspace/'records/artifacts').glob('*.json')]
        native = next(a for a in artifacts if a['logical_path'] == 'sources/take.native.mov')
        self.assertTrue(native['partial'])
        self.assertEqual(self.store.object_path(native['sha256']).read_bytes(), b'native acquisition')
        self.assertEqual(self.store.status(run['id'])['attempts'][0]['outcome']['status'], 'failed')
