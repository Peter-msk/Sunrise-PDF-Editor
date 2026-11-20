from __future__ import annotations

"""Sunrise Group Windows folder contract (no registry/PowerShell dependency).

Files under the old %LOCALAPPDATA%/Sunrise/Sunrise PDF Editor are copied once,
without deleting or overwriting them. A failed migration is retried and must
never prevent application launch. The installer folder is NOT a data folder.
"""

import os
from pathlib import Path
import shutil
import tempfile
import uuid

GROUP_FOLDER = "Sunrise Group"
PRODUCT_FOLDER = "Sunrise PDF Editor"
MIGRATION_MARKER = ".sunrise_group_migration_v1.ok"


def local_root() -> Path:
    value = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if value:
        return Path(value)
    return Path.home() / ".local" / "share"


def product_data_path() -> Path:
    return local_root() / GROUP_FOLDER / PRODUCT_FOLDER


def legacy_data_paths() -> tuple[Path, ...]:
    value = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if value:
        return (Path(value) / "Sunrise" / PRODUCT_FOLDER,)
    return (Path.home() / ".sunrise_pdf_editor",)


def portable_install_path() -> Path:
    """Default portable distribution target, writable without elevation."""
    return local_root() / "Programs" / GROUP_FOLDER / PRODUCT_FOLDER


def _copy_legacy_without_overwrite(source: Path, target: Path) -> bool:
    """Only regular files, no links; source is always left intact.

    Existing destination files win. Same-volume temporary sibling files prevent
    interrupted copies from exposing partial settings or Control cache data.
    """
    try:
        if not source.is_dir() or source.is_symlink():
            return True
        if target.is_symlink():
            return False
        for directory, dirs, files in os.walk(source, followlinks=False):
            current = Path(directory)
            if current.is_symlink():
                continue
            dirs[:] = [name for name in dirs if not (current / name).is_symlink()]
            rel = current.relative_to(source)
            dst_dir = target / rel
            if dst_dir.is_symlink():
                return False
            dst_dir.mkdir(parents=True, exist_ok=True)
            for filename in files:
                old = current / filename
                new = dst_dir / filename
                if old.is_symlink() or not old.is_file():
                    continue
                if new.exists() or new.is_symlink():
                    continue
                fd, temp = tempfile.mkstemp(prefix=".sunrise-migrate-", suffix=".part", dir=str(dst_dir))
                try:
                    with os.fdopen(fd,"wb") as output, old.open("rb") as input_file:
                        shutil.copyfileobj(input_file, output, length=1024 * 1024)
                        output.flush()
                        os.fsync(output.fileno())
                    # Do not overwrite an existing target in a concurrent launch.
                    # Hard linking a fully staged sibling is exclusive on both Windows and POSIX.
                    try:
                        os.link(temp, new)
                    except FileExistsError:
                        pass
                    except OSError:
                        # A filesystem can prohibit hard links; preserve originals
                        # rather than replacing any concurrently created file.
                        if new.exists():
                            continue
                        raise
                finally:
                    Path(temp).unlink(missing_ok=True)
        return True
    except (OSError, ValueError):
        return False


def ensure_product_data_dir() -> Path:
    target = product_data_path()
    target.mkdir(parents=True, exist_ok=True)
    marker = target / MIGRATION_MARKER
    if not marker.is_file():
        ok = True
        for old in legacy_data_paths():
            if old != target and old.exists():
                ok = _copy_legacy_without_overwrite(old, target) and ok
        if ok:
            try:
                fd, name = tempfile.mkstemp(prefix=".migration-ok-", dir=str(target))
                with os.fdopen(fd,"w",encoding="utf-8") as handle:
                    handle.write("Legacy data retained in original location; no overwrite performed.\n")
                os.replace(name, marker)
            except OSError:
                pass
    return target
