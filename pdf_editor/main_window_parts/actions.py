from __future__ import annotations

from .action_parts import (
    MainWindowActionFactoryMixin,
    MainWindowActionDefinitionsMixin,
    MainWindowActionRibbonLayoutMixin,
)


class MainWindowActionsMixin(
    MainWindowActionFactoryMixin,
    MainWindowActionDefinitionsMixin,
    MainWindowActionRibbonLayoutMixin,
):
    """Main-window command composition split by creation, definition, and ribbon layout."""


__all__ = ["MainWindowActionsMixin"]
