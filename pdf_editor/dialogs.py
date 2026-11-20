from __future__ import annotations

# Stable modular dialog facade. Existing `from pdf_editor.dialogs import *`
# imports stay stable while large dialog groups live in purpose-specific files.
from .dialog_general import HelpDialog, ShortcutSettingsDialog
from .dialog_page_workbench import (
    PagePasteLocationDialog, ImageToPdfDialog, BlankPageInsertDialog,
    OddEvenExtractDialog, PageRangeInsertDialog, BlankPageCleanupDialog,
    PageSizeNormalizeDialog,
)
from .dialog_merge_export import MergePdfDialog, CurrentPageImageExportDialog, PageImageExportDialog, PageExtractDialog
from .dialog_insert_text import InsertItemRef, InsertItemManageDialog, StyledTextDialog, TableInsertDialog

__all__ = [
    "HelpDialog", "ShortcutSettingsDialog",
    "PagePasteLocationDialog", "ImageToPdfDialog", "BlankPageInsertDialog",
    "OddEvenExtractDialog", "PageRangeInsertDialog", "BlankPageCleanupDialog",
    "PageSizeNormalizeDialog",
    "MergePdfDialog", "CurrentPageImageExportDialog", "PageImageExportDialog", "PageExtractDialog",
    "InsertItemRef", "InsertItemManageDialog", "StyledTextDialog", "TableInsertDialog",
]
