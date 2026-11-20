from __future__ import annotations

from .csv_helpers import WorkspaceCsvHelpersMixin
from .review_bookmarks import WorkspaceReviewBookmarksMixin
from .search_workflow import WorkspaceSearchWorkflowMixin
from .recent_history import WorkspaceRecentHistoryMixin
from .recovery_settings import WorkspaceRecoverySettingsMixin


class WorkspaceWorkflowOpsMixin(
    WorkspaceCsvHelpersMixin,
    WorkspaceReviewBookmarksMixin,
    WorkspaceSearchWorkflowMixin,
    WorkspaceRecentHistoryMixin,
    WorkspaceRecoverySettingsMixin,
):
    """Workspace search, recent-file, recovery, bookmark, and settings workflows."""

    pass

__all__ = ["WorkspaceWorkflowOpsMixin"]
