from __future__ import annotations

from ._imports import Qt


def selected_row_data(table, column: int = 0) -> dict | None:
    row = table.currentRow()
    if row < 0:
        return None
    item = table.item(row, column)
    data = item.data(Qt.ItemDataRole.UserRole) if item else None
    return data if isinstance(data, dict) else None


def all_row_data(table, column: int = 0) -> list[dict]:
    rows: list[dict] = []
    for row in range(table.rowCount()):
        item = table.item(row, column)
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(data, dict):
            rows.append(data)
    return rows
