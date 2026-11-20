from __future__ import annotations

from .review_security_parts import (
    ReviewSecurityHelperMixin, ReviewSearchMetadataMixin, ReviewSecurityReportMixin, ReviewCompareMixin, ReviewDocumentTransformMixin,
)


class ReviewSecurityOpsMixin(
    ReviewSecurityHelperMixin,
    ReviewSearchMetadataMixin,
    ReviewSecurityReportMixin,
    ReviewCompareMixin,
    ReviewDocumentTransformMixin,
):
    """Composition facade for responsibility-split operations."""


__all__ = ["ReviewSecurityOpsMixin"]
