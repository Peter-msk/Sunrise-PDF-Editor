"""G08 report/output safety primitives (no Qt dependency).

Publication is no-clobber: a late file-name collision must never replace a
user's existing report or PDF. The source document is always left untouched.
"""
from __future__ import annotations

import os
from pathlib import Path


def write_new_report(path: Path, content: str, *, encoding: str = 'utf-8') -> None:
    """Write a new report exclusively; remove a partial newly created file."""
    path = Path(path)
    created = False
    try:
        with path.open('x', encoding=encoding, newline='') as out:
            created = True
            out.write(content)
    except Exception:
        if created:
            try:
                path.unlink()
            except OSError:
                pass
        raise


def write_new_report_rows(path: Path, rows, *, encoding: str = 'utf-8-sig') -> None:
    """Create a UTF-8 CSV without clobbering a previous file."""
    import csv
    path = Path(path)
    created = False
    try:
        with path.open('x', encoding=encoding, newline='') as out:
            created = True
            writer = csv.writer(out)
            for row in rows:
                writer.writerow(row)
    except Exception:
        if created:
            try:
                path.unlink()
            except OSError:
                pass
        raise


def publish_pdf_no_overwrite(temp_path: Path, out_path: Path) -> None:
    """Atomically create output using same-directory hard link; fail closed.

    Unlike os.replace(), hard-link publication never replaces a concurrently
    created destination. This deliberately fails on unsupported filesystems.
    """
    os.link(temp_path, out_path)
