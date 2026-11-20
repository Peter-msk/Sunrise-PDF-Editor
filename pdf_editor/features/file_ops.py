from __future__ import annotations

from .file_ops_parts import (
    FilePathPolicyMixin, FileOpenCloseMixin, FileSaveMixin, FileMergeMixin,
)


class FileOpsMixin(
    FilePathPolicyMixin,
    FileOpenCloseMixin,
    FileSaveMixin,
    FileMergeMixin,
):
    """File workflow composition with path, open/close, save, and merge ownership split."""


__all__ = ["FileOpsMixin"]
