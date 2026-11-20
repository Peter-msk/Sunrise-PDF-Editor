from __future__ import annotations

from .core_helpers import AdvancedReviewCoreHelpersMixin
from .reports_security import AdvancedReviewReportsSecurityMixin
from .links_attachments_bookmarks import AdvancedReviewLinksAttachmentsBookmarksMixin
from .visual_page_marks import AdvancedReviewVisualPageMarksMixin
from .session_diagnostics import AdvancedReviewSessionDiagnosticsMixin


class AdvancedReviewOpsMixin(
    AdvancedReviewCoreHelpersMixin,
    AdvancedReviewReportsSecurityMixin,
    AdvancedReviewLinksAttachmentsBookmarksMixin,
    AdvancedReviewVisualPageMarksMixin,
    AdvancedReviewSessionDiagnosticsMixin,
):
    """고급 검토/보안/배포/세션 진단 기능을 세부 책임별 mixin으로 분할한 패키지."""

    pass

__all__ = ["AdvancedReviewOpsMixin"]
