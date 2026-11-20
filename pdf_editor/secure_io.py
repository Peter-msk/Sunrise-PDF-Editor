from __future__ import annotations

"""Stable secure-document I/O facade.

Implementation is separated by responsibility under :mod:`secure_io_parts`;
callers keep the existing public import surface.
"""

from .secure_io_parts import *
from .secure_io_parts import __all__
