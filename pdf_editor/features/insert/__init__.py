from __future__ import annotations

from .geometry_guard import InsertGeometryGuardMixin
from .table_model_store import InsertTableModelStoreMixin
from .text_note_stamp import InsertTextNoteStampMixin
from .table_create import InsertTableCreateMixin
from .selection_move import InsertSelectionMoveMixin
from .keyboard_move import InsertKeyboardMoveMixin
from .mouse_edit_delete import InsertMouseEditDeleteMixin
from .vector_item_state import InsertVectorItemStateMixin
from .vector_item_edit import InsertVectorItemEditMixin
from .table_item_edit import InsertTableItemEditMixin
from .item_edit import InsertItemEditMixin
from .watermark_redact import InsertWatermarkRedactMixin


class InsertOpsMixin(
    InsertGeometryGuardMixin,
    InsertTableModelStoreMixin,
    InsertTextNoteStampMixin,
    InsertTableCreateMixin,
    InsertSelectionMoveMixin,
    InsertKeyboardMoveMixin,
    InsertMouseEditDeleteMixin,
    InsertVectorItemStateMixin,
    InsertVectorItemEditMixin,
    InsertTableItemEditMixin,
    InsertItemEditMixin,
    InsertWatermarkRedactMixin,
):
    """Modular insert, edit, move, delete, table, watermark, and redaction facade."""

    pass


__all__ = ["InsertOpsMixin"]
