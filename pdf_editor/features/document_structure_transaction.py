"""Lossless, fail-closed operations for PDF bookmarks, links and embedded files.

These workflows use the same proven undo snapshot engine as insert/markup,
without altering G06's implementation or any global document state.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from .insert.edit_transaction import (
    begin_insert_edit_transaction, rollback_insert_edit_transaction,
)


@contextmanager
def structure_edit_transaction(owner):
    """Only mutate after a new snapshot is available; rollback on any error."""
    token = begin_insert_edit_transaction(owner)
    try:
        yield
    except Exception as exc:
        if not rollback_insert_edit_transaction(owner, token, "문서 구조 편집 실패 복원"):
            raise RuntimeError("편집에 실패했고 이전 PDF 상태를 자동 복원하지 못했습니다. 작업본을 확인하세요.") from exc
        raise


def simple_toc_for_rebuild(pdf_doc):
    """Fail closed if rebuilding TOC would discard rich destinations or styles.

    PyMuPDF's set_toc(simple_rows) reconstructs existing outline objects. For
    rich/linked/zoomed/styled bookmarks, avoid silently replacing them. Rename
    can use set_toc_item instead and is allowed for these rich destinations.
    """
    rows = pdf_doc.get_toc(simple=True) or []
    detailed = pdf_doc.get_toc(simple=False) or []
    if len(rows) != len(detailed):
        raise RuntimeError("북마크 상세 정보가 일치하지 않아 구조 변경을 중단했습니다.")
    for simple, full in zip(rows, detailed):
        if len(full) < 4 or int(simple[2]) < 1:
            raise RuntimeError("외부/특수 북마크의 목적지 손실을 막기 위해 구조 변경을 제한합니다.")
        detail = full[3] or {}
        if not isinstance(detail, dict) or int(detail.get("kind", 0)) != 1:
            raise RuntimeError("외부/특수 북마크의 목적지 손실을 막기 위해 구조 변경을 제한합니다.")
        if any(key in detail for key in ("color", "bold", "italic", "uri", "file", "nameddest")):
            raise RuntimeError("서식 있는 북마크의 정보 손실을 막기 위해 구조 변경을 제한합니다.")
        if float(detail.get("zoom", 0) or 0) != 0:
            raise RuntimeError("확대율이 지정된 북마크의 목적지 손실을 막기 위해 구조 변경을 제한합니다.")
        p = detail.get("to")
        if p is not None and (abs(float(p.x) - 72.0) > 0.01 or abs(float(p.y) - 36.0) > 0.01):
            raise RuntimeError("특수 좌표 북마크의 목적지 손실을 막기 위해 구조 변경을 제한합니다.")
    return [list(row[:3]) for row in rows]


def write_new_attachment_file(path: Path, data: bytes) -> None:
    """Do not overwrite another output; remove a partial newly-created file."""
    created = False
    try:
        with path.open("xb") as handle:
            created = True
            handle.write(data)
    except Exception:
        if created:
            try:
                path.unlink()
            except OSError:
                pass
        raise


def safe_attachment_basename(raw: str, index: int) -> str:
    """Portable basename for untrusted embedded filename metadata."""
    import re
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", str(raw)).strip(" .")
    name = name[:180].rstrip(" .")
    if not name:
        name = f"embedded_{index + 1}"
    if name.split(".", 1)[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        name = "embedded_" + name
    return name
