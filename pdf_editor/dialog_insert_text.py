from __future__ import annotations

"""Stable facade for modular insert dialogs."""

from .dialog_insert_item_manage import InsertItemManageDialog, InsertItemRef
from .dialog_styled_text import StyledTextDialog, StyledTextPreviewWidget
from .dialog_table_insert import TableInsertDialog

__all__ = [
    "InsertItemRef",
    "InsertItemManageDialog",
    "StyledTextPreviewWidget",
    "StyledTextDialog",
    "TableInsertDialog",
]
