"""Private local SQLite journals; callers must use a trusted parent directory."""
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import stat


@contextmanager
def private_db(directory: Path, filename: str):
    directory = directory.absolute()
    if any(part.is_symlink() for part in (directory, *directory.parents)):
        raise ValueError("Journal path must not contain symlinks")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Journal directory must be private and owned by this user")
    path = directory / filename
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise ValueError("Journal file must be private and owned by this user")
    finally:
        os.close(fd)
    db = sqlite3.connect(path, timeout=0.2)
    try:
        db.execute("PRAGMA synchronous=FULL")
        yield db
    finally:
        db.close()
