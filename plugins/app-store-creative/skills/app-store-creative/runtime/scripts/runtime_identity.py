"""Portable fingerprint of the producer source payload observed at initialization."""
import hashlib
import json
from pathlib import Path
import re
import stat
import threading

_CACHE_LOCK = threading.Lock()
_DEFAULT_SNAPSHOT_CACHE: tuple[tuple, dict] | None = None


def validate(value):
    if (not isinstance(value, dict) or set(value) != {'scheme', 'sha256', 'file_count'}
            or value['scheme'] != 'source-payload-sha256-v1'
            or not isinstance(value['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', value['sha256'])
            or type(value['file_count']) is not int or value['file_count'] < 1):
        raise ValueError('Invalid producer implementation identity')
    return value


def snapshot(directory=None):
    global _DEFAULT_SNAPSHOT_CACHE
    use_cache = directory is None
    root = Path(directory).resolve() if directory is not None else Path(__file__).resolve().parent
    files = []
    signatures = []
    for path in sorted(root.iterdir(), key=lambda item: item.name):
        if path.suffix not in ('.py', '.swift'):
            continue
        info = path.lstat()
        if path.resolve() != path or stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ValueError('Producer payload identity requires regular source files')
        files.append(path)
        signatures.append((path.name, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    cache_key = (str(root), tuple(signatures))
    if use_cache:
        with _CACHE_LOCK:
            if _DEFAULT_SNAPSHOT_CACHE is not None and _DEFAULT_SNAPSHOT_CACHE[0] == cache_key:
                return dict(_DEFAULT_SNAPSHOT_CACHE[1])
    entries = [[path.name, hashlib.sha256(path.read_bytes()).hexdigest()] for path in files]
    payload = json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    result = validate({'scheme': 'source-payload-sha256-v1',
                       'sha256': hashlib.sha256(payload).hexdigest(), 'file_count': len(entries)})
    if use_cache:
        with _CACHE_LOCK:
            _DEFAULT_SNAPSHOT_CACHE = (cache_key, dict(result))
    return result
