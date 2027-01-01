"""User-selected local Windows path validation; no network access or downloads."""
import os
import sys
import stat
from pathlib import Path

MAX_BYTES=300*1024*1024

def local_path(value,*,kind):
    if sys.platform!="win32":raise ValueError("Windows local selection only")
    import ctypes
    p=Path(value)
    if (not p.is_absolute() or len(p.drive)!=2 or not p.drive[0].isalpha()
            or p.drive[1]!=":" or ":" in str(p)[2:]):
        raise ValueError("Local drive path required")
    get_drive_type=ctypes.windll.kernel32.GetDriveTypeW
    get_drive_type.argtypes=[ctypes.c_wchar_p]
    get_drive_type.restype=ctypes.c_uint
    if get_drive_type(str(p.anchor)) not in (2,3,6):
        raise ValueError("Local drive path required")
    if ".." in p.parts:raise ValueError("Local canonical path required")
    existing=p.parent if kind=="output" else p
    # lstat each component from drive root, before resolution follows a
    # junction/symlink to any other filesystem. Fail closed on reparse tags.
    for component in reversed((existing,*existing.parents)):
        meta=component.lstat()
        if (getattr(meta,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)) or stat.S_ISLNK(meta.st_mode):
            raise ValueError("Local path must not contain a reparse point")
    if kind=="file":
        if p.resolve(strict=True)!=p or not p.is_file() or p.suffix.lower()!=".pdf":
            raise ValueError("Local PDF file required")
    elif kind=="model":
        if p.resolve(strict=True)!=p or not p.is_file() or p.suffix.lower()!=".onnx":
            raise ValueError("Local ONNX file required")
    elif kind=="directory":
        if p.resolve(strict=True)!=p or not p.is_dir():raise ValueError("Local directory required")
    elif kind=="output":
        if (p.parent.resolve(strict=True)!=p.parent or not p.parent.is_dir()
                or p.suffix.lower()!=".xlsx" or os.path.lexists(p)):
            raise ValueError("New local XLSX path required")
    else:raise ValueError("Unknown local path role")
    return p

def read_local_pdf(path):
    """Read the selected local file once; the caller hashes these immutable bytes."""
    p=local_path(path,kind="file")
    with p.open("rb") as f:
        before=os.fstat(f.fileno())
        if not 0<before.st_size<=MAX_BYTES:raise ValueError("PDF size exceeds local conversion limit")
        data=f.read(MAX_BYTES+1)
        after=os.fstat(f.fileno())
    if (len(data)!=before.st_size or len(data)>MAX_BYTES
            or (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns)):
        raise ValueError("PDF changed while reading")
    return data
