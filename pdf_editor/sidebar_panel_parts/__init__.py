"""Sidebar panel implementation package.

``pdf_editor.sidebar_panels`` remains the stable public facade.
"""
from __future__ import annotations

from .bookmarks import BookmarksPanel
from .comments import CommentsPanel
from .attachments import AttachmentsPanel
from .search_results import SearchResultsPanel
from .links import LinkPanel
from .recent_files import RecentFilesPanel
from .history import HistoryPanel

__all__ = ['BookmarksPanel', 'CommentsPanel', 'AttachmentsPanel', 'SearchResultsPanel', 'LinkPanel', 'RecentFilesPanel', 'HistoryPanel']
