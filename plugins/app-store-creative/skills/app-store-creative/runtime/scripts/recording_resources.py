"""Serialize capture and foreground input across Creative projects on one host."""
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
import fcntl
import os
from pathlib import Path
import stat


_descriptors = ContextVar("recording_descriptors", default=())
_inherited = "CREATIVE_RECORDING_DESCRIPTORS"


def _identity(info):
    return info.st_dev, info.st_ino


def _owner_only(info):
    return info.st_uid == os.geteuid() and not (info.st_mode & 0o077)


@contextmanager
def window(window_id, *, foreground=False):
    if type(window_id) is not int or not 0 < window_id < 2**32:
        raise ValueError("Capture requires a valid native window ID")
    root = Path("/tmp").resolve() / f"app-store-creative-recording-{os.geteuid()}"
    root.mkdir(mode=0o700, exist_ok=True)
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        directory_identity = os.fstat(directory)
        if not _owner_only(directory_identity) or _identity(root.lstat()) != _identity(directory_identity):
            raise ValueError("Recording lock directory must belong to this system user")
        resources = [f"window-{window_id}"]
        if foreground:
            resources.insert(0, "foreground")
        with ExitStack() as stack:
            descriptors = []
            for resource in resources:
                fd = os.open(resource, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                             0o600, dir_fd=directory)
                stack.callback(os.close, fd)
                info = os.fstat(fd)
                if not _owner_only(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("Recording lock must be a regular file owned by this system user")
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError(f"Creative is already recording {resource}. Wait for it to finish, then retry.") from None
                current = os.stat(resource, dir_fd=directory, follow_symlinks=False)
                if (_identity(current) != _identity(info)
                        or _identity(root.lstat()) != _identity(directory_identity)):
                    raise ValueError("Recording lock identity changed while acquiring it")
                descriptors.append(fd)
            token = _descriptors.set(tuple(descriptors))
            try:
                yield
            finally:
                _descriptors.reset(token)
                # Keep the kernel lease until the last inherited descriptor closes.
    finally:
        os.close(directory)


def recorder_options():
    descriptors = _descriptors.get()
    if not descriptors:
        return {}
    return {"pass_fds": descriptors, "env": {**os.environ, _inherited: ",".join(map(str, descriptors))}}


def native_options():
    value = os.environ.get(_inherited)
    if not value:
        return {}
    descriptors = tuple(map(int, value.split(",")))
    if (len(descriptors) > 2 or any(fd < 3 for fd in descriptors)
            or any(not stat.S_ISREG(os.fstat(fd).st_mode) or not _owner_only(os.fstat(fd)) for fd in descriptors)):
        raise ValueError("Native recorder received invalid capture ownership")
    return {"pass_fds": descriptors}
