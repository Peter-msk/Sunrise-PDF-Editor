"""Feature mixins for Sunrise PDF Editor.

Each file groups a major functional area so the main window stays maintainable.
"""

from .undo_ops import UndoOpsMixin
from .update_ops import UpdateOpsMixin
from .file_ops import FileOpsMixin
from .page_ops import PageOpsMixin
from .insert_ops import InsertOpsMixin
from .review_security_ops import ReviewSecurityOpsMixin
from .output_help_ops import OutputHelpOpsMixin
from .navigation_ops import NavigationOpsMixin
from .settings_session_ops import SettingsSessionOpsMixin
from .advanced_review_ops import AdvancedReviewOpsMixin
from .report_markup_ops import ReportMarkupOpsMixin
from .report_export_hub_ops import ReportExportHubOpsMixin
from .workspace_workflow_ops import WorkspaceWorkflowOpsMixin
from .onmap_ops import OnMapOpsMixin
from .review_workflow_ops import ReviewWorkflowOpsMixin

__all__ = [
    "UndoOpsMixin",
    "UpdateOpsMixin",
    "FileOpsMixin",
    "PageOpsMixin",
    "InsertOpsMixin",
    "ReviewSecurityOpsMixin",
    "OutputHelpOpsMixin",
    "NavigationOpsMixin",
    "SettingsSessionOpsMixin",
    "AdvancedReviewOpsMixin",
    "ReportMarkupOpsMixin",
    "ReportExportHubOpsMixin",
    "WorkspaceWorkflowOpsMixin",
    "OnMapOpsMixin",
    "ReviewWorkflowOpsMixin",
]
