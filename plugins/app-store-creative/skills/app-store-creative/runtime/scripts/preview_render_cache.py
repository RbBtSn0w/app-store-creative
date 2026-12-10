"""Regenerable byte cache for locally verified encoder products."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

from record_primitives import canonical, digest
from safe_staging import clone_or_copy, staged_file


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


@contextmanager
def entry(root, stage, key, *, wait=True):
    if root is None:
        yield None
        return
    root = Path(root)
    directory = root / "preview" / stage / key
    if directory.resolve() != directory:
        raise ValueError("Preview cache cannot contain directory aliases")
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / "lock"
    descriptor = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(descriptor) as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise ValueError("A recording is already running for this window") from None
        fd = os.fstat(stream.fileno())
        if (not stat.S_ISREG(fd.st_mode) or directory.resolve() != directory
                or not os.path.samestat(lock.lstat(), fd)):
            raise ValueError("Preview cache lease changed")
        yield directory


def restore(directory, outputs):
    if directory is None:
        return False
    try:
        from configuration_layers import _read_regular
        manifest = json.loads(_read_regular(directory / "hashes.json"))
        if not isinstance(manifest, dict) or set(manifest) != set(outputs):
            return False
        for name in outputs:
            path = directory / name
            if path.resolve() != path or not path.is_file() or digest(path) != manifest[name]:
                return False
        copied = []
        try:
            for name, destination in outputs.items():
                clone_or_copy(directory / name, destination)
                copied.append(destination)
                if digest(destination) != manifest[name]:
                    raise ValueError("Cached preview bytes changed")
        except (OSError, ValueError):
            for path in copied:
                path.unlink()
            return False
        return True
    except (OSError, ValueError):
        return False


def remember(directory, outputs):
    if directory is None:
        return
    hashes = {}
    for name, source in outputs.items():
        with staged_file(directory) as staged:
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, staged.stream)
            hashes[name] = staged.inspect()[0]
            staged.replace(directory / name)
    with staged_file(directory) as staged:
        staged.stream.write(canonical(hashes))
        staged.replace(directory / "hashes.json")
