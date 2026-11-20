from __future__ import annotations

from .low_res_preview import PageWorkerLowResPreviewMixin
from .worker_result_utils import PageWorkerResultUtilsMixin
from .submission import PageWorkerSubmissionMixin
from .result_handlers import PageWorkerResultHandlersMixin


class PageWorkerPreviewOpsMixin(
    PageWorkerLowResPreviewMixin,
    PageWorkerResultUtilsMixin,
    PageWorkerSubmissionMixin,
    PageWorkerResultHandlersMixin,
):
    pass

__all__ = ["PageWorkerPreviewOpsMixin"]
