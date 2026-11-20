from __future__ import annotations

from .panel_summary import OnMapLayerPanelSummaryMixin
from .auto_preview import OnMapLayerAutoPreviewMixin
from .dirty_commit import OnMapLayerDirtyCommitMixin
from .preview_visibility import OnMapLayerPreviewVisibilityMixin
from .preset_state import OnMapLayerPresetStateMixin


class OnMapLayerOpsMixin(
    OnMapLayerPanelSummaryMixin,
    OnMapLayerAutoPreviewMixin,
    OnMapLayerDirtyCommitMixin,
    OnMapLayerPreviewVisibilityMixin,
    OnMapLayerPresetStateMixin,
):
    """온맵 레이어 패널/자동미리보기/배치커밋/프리셋 상태를 세부 mixin으로 분할한 패키지."""

    pass

__all__ = ["OnMapLayerOpsMixin"]
