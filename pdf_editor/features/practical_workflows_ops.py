"""Connect the offline practical workflows to the existing Windows ribbon."""
from __future__ import annotations


class PracticalWorkflowsOpsMixin:
    def open_practical_workflows(self, operation: str = "word") -> None:
        from ..dialog_practical_workflows import PracticalWorkflowsDialog
        dialog = PracticalWorkflowsDialog(self, initial_operation=operation)
        # A dirty in-memory tab must never be silently replaced by its old
        # disk path. The workbench requires explicit, file-based inputs.
        dialog.exec()
