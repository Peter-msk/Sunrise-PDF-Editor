from __future__ import annotations

from ..common import *

GENERAL_IMAGE_LAST_DIR_KEY = "export/general_image/last_dir"
GENERAL_IMAGE_DPI_KEY = "export/general_image/dpi"
GENERAL_IMAGE_FORMAT_KEY = "export/general_image/format"
MERGE_INPUT_DIR_KEY = "merge/last_input_dir"
MERGE_OUTPUT_DIR_KEY = "merge/last_output_dir"


def _parent_settings(parent: QWidget | None):
    return getattr(parent, "settings", None) if parent is not None else None


def _settings_values(settings, values: dict[str, Any]) -> None:
    if settings is None or not values:
        return
    try:
        setter = getattr(settings, "setValues", None)
        if callable(setter):
            setter(values)
        else:
            for key, value in values.items():
                settings.setValue(key, value)
    except Exception:
        logging.exception("dialog settings save failed")
