#!/usr/bin/env python3
"""Plan or execute bounded ScreenCaptureKit recording without launching an app."""
import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from recording_adapters import controlled_recording_plan, macos_recording_plan


def compile_recorder(source, binary):
    """Compile a pinned source and retain portable compiler/binary identities."""
    import re
    from media_tool_identity import MediaTools
    xcrun = shutil.which('xcrun')
    if xcrun is None:
        raise ValueError('Xcode Command Line Tools with Swift are required')
    resolved = subprocess.run([xcrun, '--find', 'swiftc'], check=True, capture_output=True,
                              text=True, timeout=10).stdout.strip()
    compiler = Path(resolved)
    if not compiler.is_absolute() or not compiler.is_file():
        raise ValueError('Swift compiler locator returned an invalid executable')
    compiler_sha = MediaTools.digest(compiler)
    version = subprocess.run([str(compiler), '--version'], check=True, capture_output=True,
                             text=True, timeout=10).stdout
    match = re.match(r'(?:Apple )?Swift version ([A-Za-z0-9_.+-]{1,80})', version)
    if not match:
        raise ValueError('Swift compiler version evidence is invalid')
    source_sha = MediaTools.digest(source)
    sdk = subprocess.run([xcrun, '--sdk', 'macosx', '--show-sdk-path'], check=True,
                         capture_output=True, text=True, timeout=10).stdout.strip()
    sdk_version = subprocess.run([xcrun, '--sdk', 'macosx', '--show-sdk-version'], check=True,
                                 capture_output=True, text=True, timeout=10).stdout.strip()
    architecture = platform.machine()
    if architecture not in ('arm64', 'x86_64') or not Path(sdk).is_absolute() or not Path(sdk).is_dir():
        raise ValueError('Recorder requires a supported architecture and macOS SDK')
    if not re.fullmatch(r'[0-9.]{1,32}', sdk_version):
        raise ValueError('Recorder SDK version evidence is invalid')
    target = architecture + '-apple-macosx15.0'
    command = [str(compiler), '-sdk', sdk, '-target', target, str(source), '-o', str(binary)]
    subprocess.run(command, check=True, capture_output=True, timeout=120)
    if MediaTools.digest(source) != source_sha or MediaTools.digest(compiler) != compiler_sha:
        raise ValueError('Recorder source or compiler changed during compilation')
    return command, {'name': 'swiftc', 'version': match[1], 'executable_sha256': compiler_sha,
                     'sdk_version': sdk_version, 'target': target}, source_sha


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle-id', required=True)
    parser.add_argument('--list-windows', action='store_true')
    parser.add_argument('--window-id', type=int)
    parser.add_argument('--owner-pid', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--duration', type=float, default=30)
    parser.add_argument('--width', type=int, default=1920)
    parser.add_argument('--height', type=int, default=1080)
    parser.add_argument('--fps', type=int, default=30)
    parser.add_argument('--capture-audio', dest='capture_audio', action='store_true', default=True)
    parser.add_argument('--no-capture-audio', dest='capture_audio', action='store_false')
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--stop-file', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--frame-cues', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.list_windows:
            plan = {'operation': 'list-windows', 'bundle_id': args.bundle_id}
        else:
            if args.output is None or args.window_id is None:
                raise ValueError('--output and --window-id are required for recording')
            plan = macos_recording_plan(bundle_id=args.bundle_id, window_id=args.window_id,
                                        output=args.output.resolve(), duration=args.duration,
                                        width=args.width, height=args.height, fps=args.fps,
                                        capture_audio=args.capture_audio, owner_pid=args.owner_pid)
        if not args.execute:
            print(json.dumps({'executed': False, 'plan': plan})); return 0
        if platform.system() != 'Darwin' or int(platform.mac_ver()[0].split('.')[0]) < 15:
            raise ValueError('native recording requires macOS 15 or newer')
        if not shutil.which('xcrun'):
            raise ValueError('Xcode Command Line Tools with Swift are required')
        receipt = None
        stop_file = None
        if args.stop_file is not None:
            stop_file = args.stop_file
            if (args.list_windows or stop_file != stop_file.resolve() or stop_file.exists()
                    or stop_file.parent != args.output.parent.resolve()
                    or stop_file.name != 'capture.stop'):
                raise ValueError('The capture stop signal must be a new sibling of the recording')
        cues = None
        if args.frame_cues is not None:
            from capture_frame_cues import validate_recorder_cues
            from configuration_layers import _read_regular
            if (stop_file is None or args.frame_cues.parent != stop_file.parent
                    or args.frame_cues.name != "capture-frame-cues.json"):
                raise ValueError("Frame cues require a controlled take and a sibling cue plan")
            cues = json.loads(_read_regular(args.frame_cues))
            validate_recorder_cues(cues, args.width, args.height)
        if not args.list_windows:
            if not shutil.which('ffprobe') or not shutil.which('ffmpeg'):
                raise ValueError('ffmpeg and ffprobe are required to normalize the recording')
            receipt = (args.receipt or args.output.with_suffix('.receipt.json')).resolve()
            if receipt.resolve() == args.output.resolve(): raise ValueError('receipt and output must be distinct')
            native_output = args.output.with_name(args.output.stem + ".native.mov")
            for path in (args.output, native_output, receipt):
                if path.exists(): raise ValueError(f'refusing to overwrite existing artifact: {path}')
                path.parent.mkdir(parents=True, exist_ok=True)
        helper_source = Path(__file__).with_suffix('.swift')
        with tempfile.TemporaryDirectory(prefix='creative-record-') as scratch:
            binary = Path(scratch) / 'record-app-window'
            compile_command, compiler_identity, source_sha = compile_recorder(helper_source, binary)
            from media_tool_identity import MediaTools
            binary_sha = MediaTools.digest(binary)
            if args.list_windows:
                subprocess.run([str(binary), '--list', args.bundle_id], check=True)
                return 0
            contract_path = Path(scratch) / 'plan.json'
            contract = {**plan, "output": str(native_output.resolve())}
            if cues:
                contract["frame_cues"] = cues
            contract_path.write_text(json.dumps(contract))
            tools = MediaTools()
            command = [str(binary), '--record', str(contract_path)]
            from recording_resources import native_options
            ownership = native_options()
            completion = None
            # Stream recording-start signal so a caller can begin its app-specific journey.
            if stop_file is None:
                subprocess.run(command, check=True, timeout=args.duration + 60, **ownership)
                effective_plan = plan
            else:
                command.append(str(stop_file))
                acquired = subprocess.run(command, check=True, timeout=args.duration + 60, text=True,
                                          stdout=subprocess.PIPE, **ownership)
                completion = json.loads(acquired.stdout)
                effective_plan = controlled_recording_plan(plan, completion)
            from recording_normalization import normalize
            normalization = normalize(effective_plan, native_output, args.output, tools)
            media = normalization['probe']
            sha = normalization['output_sha256']
            if MediaTools.digest(binary) != binary_sha or MediaTools.digest(helper_source) != source_sha:
                raise ValueError('Recorder implementation changed during execution')
            result = {'schema_version': 1, 'producer': 'app-store-creative', 'kind': 'window-recording',
                      'plan': plan, 'command': command, 'compile_command': compile_command,
                      'recorder_source_sha256': source_sha,
                      'execution_identity': {'compiler': compiler_identity, 'recorder_executable_sha256': binary_sha,
                          'probe_tools': [item for item in tools.evidence if item['name'] == 'ffprobe'], 'environment': {'os': platform.system(),
                              'os_version': platform.mac_ver()[0], 'architecture': platform.machine()}},
                      'native_output': {'path': str(native_output.resolve()), 'sha256': normalization['native_sha256']},
                      'normalization': normalization,
                      'output': {'path': str(args.output.resolve()), 'sha256': sha, 'probe': media}, 'uploaded': False}
            if completion is not None:
                result['completion'] = completion
            from safe_staging import staged_file
            with staged_file(receipt.parent) as staged:
                staged.stream.write((json.dumps(result, indent=2) + '\n').encode('utf-8'))
                staged.sync()
                staged.publish(receipt)
            print(json.dumps({'executed': True, 'receipt': str(receipt.resolve())})); return 0
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.decode() if isinstance(error.stderr, bytes) else error.stderr, file=sys.stderr)
        print('No success receipt was written. Preserve any partial recording for diagnosis and retry with a new output path.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
