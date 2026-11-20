from __future__ import annotations

from .update_parts import (
    NoticeOpsMixin,
    UpdateManifestMixin,
    UpdateNetworkMixin,
    UpdaterLaunchMixin,
)


class UpdateOpsMixin(
    UpdateNetworkMixin,
    NoticeOpsMixin,
    UpdateManifestMixin,
    UpdaterLaunchMixin,
):
    """Composed update UI workflow; implementation lives in update_parts."""

    pass
