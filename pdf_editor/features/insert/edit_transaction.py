from __future__ import annotations

"""Snapshot-identity transactions for user-owned PDF insert and markup edits."""

from dataclasses import dataclass


@dataclass(frozen=True)
class InsertEditTransaction:
    document_id: int
    snapshot: object
    redo_entries: tuple
    dirty_before: bool | None


def begin_insert_edit_transaction(owner) -> InsertEditTransaction:
    """Fail closed when a new recoverable undo snapshot cannot be captured.

    ``save_snapshot`` can silently skip large PDFs and trims the bounded stack.
    Checking only the stack length is therefore incorrect: a full stack stays
    the same length after a successful push.  The actual snapshot identity is
    the only safe rollback token for this edit operation.
    """
    doc = owner.active_doc()
    if doc is None:
        raise RuntimeError("열린 PDF가 없습니다.")
    before = doc.undo_stack[-1] if doc.undo_stack else None
    # save_snapshot clears Redo. Preserve it when a no-op or failed operation
    # is rolled back, rather than silently losing the user's earlier work.
    redo_entries = tuple(getattr(doc, "redo_stack", ()))
    dirty_before = getattr(doc, "dirty", None)
    owner.save_snapshot()
    if not doc.undo_stack or doc.undo_stack[-1] is before:
        if hasattr(doc, "redo_stack"):
            doc.redo_stack[:] = redo_entries
        if hasattr(owner, "_update_actions"):
            owner._update_actions()
        raise RuntimeError(
            "복구용 실행 취소 스냅샷을 확보하지 못해 편집을 시작하지 않았습니다. "
            "PDF 크기와 사용 가능한 메모리를 확인하세요."
        )
    return InsertEditTransaction(id(doc), doc.undo_stack[-1], redo_entries, dirty_before)


def rollback_insert_edit_transaction(owner, token: InsertEditTransaction, message: str) -> bool:
    """Never consume a previous undo or a snapshot from a different operation."""
    doc = owner.active_doc()
    if doc is None or id(doc) != token.document_id:
        return False
    if not doc.undo_stack or doc.undo_stack[-1] is not token.snapshot:
        return False
    restored = bool(owner.restore_last_snapshot_for_safety(message))
    if restored:
        if hasattr(doc, "redo_stack"):
            doc.redo_stack[:] = token.redo_entries
        if token.dirty_before is not None:
            owner._set_dirty(bool(token.dirty_before))
        if hasattr(owner, "_update_actions"):
            owner._update_actions()
    return restored


def discard_empty_insert_edit_transaction(owner, token: InsertEditTransaction) -> bool:
    """Drop an unused snapshot after a no-op; never affect preceding undo."""
    doc = owner.active_doc()
    if doc is None or id(doc) != token.document_id:
        return False
    if not doc.undo_stack or doc.undo_stack[-1] is not token.snapshot:
        return False
    doc.undo_stack.pop()
    if hasattr(doc, "redo_stack"):
        doc.redo_stack[:] = token.redo_entries
    if hasattr(owner, "_update_actions"):
        owner._update_actions()
    return True


__all__ = [
    "InsertEditTransaction", "begin_insert_edit_transaction",
    "rollback_insert_edit_transaction", "discard_empty_insert_edit_transaction",
]
