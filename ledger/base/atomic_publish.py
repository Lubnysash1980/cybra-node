"""Publish a staged regular file without ever replacing a destination."""
import ctypes
import errno
import os


def publish_noreplace(source, destination):
    """Consume the staged path on success; fail closed if unsupported."""
    link = getattr(os, "link", None)
    if link is not None:
        link(source, destination, follow_symlinks=False)
        os.unlink(source)
        return

    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise OSError(errno.ENOSYS, "atomic no-replace publication unavailable")
    rename.argtypes = [
        ctypes.c_int, ctypes.c_char_p,
        ctypes.c_int, ctypes.c_char_p,
        ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    src, dst = os.fsencode(source), os.fsencode(destination)
    ctypes.set_errno(0)
    if rename(-100, src, -100, dst, 1) != 0:
        code = ctypes.get_errno() or errno.EIO
        raise OSError(code, os.strerror(code), os.fspath(destination))
