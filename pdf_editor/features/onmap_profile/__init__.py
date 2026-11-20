from __future__ import annotations

from .layer_config_hash import OnMapProfileLayerConfigHashMixin
from .classification_prepare import OnMapProfileClassificationPrepareMixin
from .async_layer_scan import OnMapProfileAsyncLayerScanMixin
from .snapshot_writer import OnMapProfileSnapshotWriterMixin
from .layer_atlas import OnMapProfileLayerAtlasMixin


class OnMapProfileOpsMixin(
    OnMapProfileLayerConfigHashMixin,
    OnMapProfileClassificationPrepareMixin,
    OnMapProfileAsyncLayerScanMixin,
    OnMapProfileSnapshotWriterMixin,
    OnMapProfileLayerAtlasMixin,
):
    """온맵 문서 프로필/레이어 스캔/snapshot/atlas 흐름을 책임별 mixin으로 분할한 패키지."""

    pass

__all__ = ["OnMapProfileOpsMixin"]
