"""Host-specific source access and publication. Archive paths always use '/'."""
from __future__ import annotations

import ntpath
import os
from pathlib import Path
import stat


def filesystem_path(path: Path) -> Path:
    """Use extended absolute drive paths for deep Windows staging directories."""
    if os.name == "nt" and path.is_absolute() and len(path.drive) == 2 and path.drive.endswith(":"):
        return Path("\\\\?\\" + str(path))
    return path


def is_reserved(name: str) -> bool:
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    from pathlib import PureWindowsPath
    return PureWindowsPath(name).is_reserved() or name.endswith((" ", "."))


def is_link(path: Path) -> bool:
    # Include Windows junctions and other name-surrogate reparse points.
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_reparse_tag", 0) & 0x20000000)


def open_source(path: Path) -> int:
    """Return an owned, binary descriptor without following the final link."""
    if os.name != "nt":
        return os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)

    import ctypes as c
    from ctypes import wintypes as w
    import msvcrt

    kernel = c.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT
    handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        attrs = (w.DWORD * 2)()  # FILE_ATTRIBUTE_TAG_INFO
        if not kernel.GetFileInformationByHandleEx(w.HANDLE(handle), 9, c.byref(attrs), c.sizeof(attrs)):
            raise c.WinError(c.get_last_error())
        if attrs[0] & stat.FILE_ATTRIBUTE_DIRECTORY or attrs[1] & 0x20000000:
            raise ValueError(f"unsupported link or directory: {path}")
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        kernel.CloseHandle(w.HANDLE(handle))
        raise


def publish(temporary: Path, output: Path, *, overwrite: bool) -> None:
    """Publish a validated archive from staging on the same volume."""
    with temporary.open("r+b") as stream:
        os.fsync(stream.fileno())
    if overwrite:
        os.replace(temporary, output)
    elif os.name == "nt":
        os.rename(temporary, output)  # fails if the destination exists
    else:
        os.link(temporary, output)
    if os.name != "nt":
        directory = os.open(output.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
