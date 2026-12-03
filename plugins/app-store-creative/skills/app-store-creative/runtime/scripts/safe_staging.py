"""Descriptor-bound staging that never cleans substituted owner files."""
from contextlib import contextmanager
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import stat
import sys


def identity(info):
    return info.st_dev, info.st_ino


def clone_or_copy(source, destination) -> str:
    """Create a write-isolated APFS CoW clone on macOS when supported, else copy bytes."""
    src = Path(source)
    dst = Path(destination)
    src_info = src.lstat()
    if stat.S_ISLNK(src_info.st_mode) or not stat.S_ISREG(src_info.st_mode) or src.resolve() != src:
        raise ValueError('Clone source must be a regular file without symlinks')
    if dst.is_symlink() or dst.exists():
        raise ValueError('Clone destination must not already exist or be a symlink')
    if sys.platform == 'darwin':
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            clonefile = libc.clonefile
            clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
            clonefile.restype = ctypes.c_int
            rc = clonefile(os.fsencode(src), os.fsencode(dst), 1)  # CLONE_NOFOLLOW
            if rc == 0:
                return 'clonefile'
            err = ctypes.get_errno()
            if err not in (errno.EXDEV, errno.ENOTSUP, errno.EPERM, errno.ENOSYS, errno.EOPNOTSUPP):
                raise OSError(err, os.strerror(err))
        except AttributeError:
            pass
    shutil.copyfile(src, dst)
    return 'copy'


class StagedFile:
    def __init__(self, directory, descriptor, name, stream):
        self.directory = directory
        self.descriptor = descriptor
        self.name = name
        self.stream = stream
        self.directory_identity = identity(os.fstat(descriptor))
        self.file_identity = identity(os.fstat(stream.fileno()))

    def check_directory(self):
        if (self.directory.resolve() != self.directory
                or identity(self.directory.lstat()) != self.directory_identity):
            raise ValueError('Staging directory identity changed')

    def sync(self):
        self.stream.flush()
        os.fsync(self.stream.fileno())

    def inspect(self):
        self.check_directory()
        self.sync()
        self.stream.seek(0)
        digest = hashlib.sha256()
        for chunk in iter(lambda: self.stream.read(1024 * 1024), b''):
            digest.update(chunk)
        sha = digest.hexdigest()
        return sha, os.fstat(self.stream.fileno()).st_size

    def publish(self, destination):
        destination = Path(destination)
        self.check_directory()
        self.sync()
        current = os.stat(self.name, dir_fd=self.descriptor, follow_symlinks=False)
        if not stat.S_ISREG(current.st_mode) or identity(current) != self.file_identity:
            raise ValueError('Staged file identity changed')
        if not destination.is_absolute() or destination.resolve() != destination:
            raise ValueError('Staged destination contains aliases')
        parent = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if (destination.parent.resolve() != destination.parent
                    or identity(destination.parent.lstat()) != identity(os.fstat(parent))):
                raise ValueError('Staged destination parent changed')
            os.link(self.name, destination.name, src_dir_fd=self.descriptor,
                    dst_dir_fd=parent, follow_symlinks=False)
            os.fsync(parent)
        finally:
            os.close(parent)

    def replace(self, destination):
        """Atomically replace a regular file destination with this descriptor-bound staged file."""
        destination = Path(destination)
        self.check_directory()
        self.sync()
        current = os.stat(self.name, dir_fd=self.descriptor, follow_symlinks=False)
        if not stat.S_ISREG(current.st_mode) or identity(current) != self.file_identity:
            raise ValueError('Staged file identity changed')
        if not destination.is_absolute():
            raise ValueError('Staged destination must be absolute')
        if destination.is_symlink():
            raise ValueError('Staged destination is symlinked')
        if destination.parent.resolve() != destination.parent:
            raise ValueError('Staged destination parent contains aliases')
        parent = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if (destination.parent.resolve() != destination.parent
                    or identity(destination.parent.lstat()) != identity(os.fstat(parent))):
                raise ValueError('Staged destination parent changed')
            try:
                existing = os.stat(destination.name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                if stat.S_ISLNK(existing.st_mode) or not stat.S_ISREG(existing.st_mode):
                    raise ValueError('Staged destination must be a regular file')
            os.replace(self.name, destination.name, src_dir_fd=self.descriptor, dst_dir_fd=parent)
            os.fsync(parent)
        finally:
            os.close(parent)


@contextmanager
def staged_file(directory):
    directory = Path(directory)
    if not directory.is_absolute() or directory.resolve() != directory:
        raise ValueError('Staging directory contains aliases')
    parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    name = '.creative-object-' + secrets.token_hex(16)
    stream = None
    expected = None
    try:
        if directory.resolve() != directory or identity(directory.lstat()) != identity(os.fstat(parent)):
            raise ValueError('Staging directory identity changed')
        descriptor = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=parent)
        stream = os.fdopen(descriptor, 'w+b')
        expected = identity(os.fstat(stream.fileno()))
        yield StagedFile(directory, parent, name, stream)
    finally:
        try:
            if stream is not None:
                stream.close()
            if expected is not None:
                try:
                    current = os.stat(name, dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    if identity(current) == expected:
                        os.unlink(name, dir_fd=parent)
        finally:
            os.close(parent)
