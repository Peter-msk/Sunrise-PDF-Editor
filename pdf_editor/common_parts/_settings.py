from __future__ import annotations

from ._imports import *
from ._constants import *
import tempfile
from sunrise_group_paths import ensure_product_data_dir
from ._native_qpdf import app_base_dir

def app_data_dir() -> Path:
    """Return a writable per-user data directory for logs/settings/cache files."""
    return ensure_product_data_dir()


_MISSING_SETTING = object()


class JsonSettings:
    """Small Qt-style JSON settings store.

    Sunrise security policy:
    - runtime settings are stored in %LOCALAPPDATA%/Sunrise Group/Sunrise PDF Editor/settings.json;
    - the app does not write settings to the Windows Registry;
    - the app does not invoke PowerShell for update, notice, settings, or runtime behavior;
    - updates preserve this JSON file because it is outside the installation folder.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else app_data_dir() / "settings.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        try:
            if self.path.exists():
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    settings = payload.get("settings", payload)
                    if isinstance(settings, dict):
                        self._data = dict(settings)
        except Exception as exc:
            logging.exception("settings.json load failed: %s", exc)
            self._data = {}

    def _encode(self, value: Any) -> Any:
        try:
            if isinstance(value, QByteArray):
                return {"__sunrise_type__": "QByteArray", "base64": base64.b64encode(bytes(value)).decode("ascii")}
            if isinstance(value, (bytes, bytearray)):
                return {"__sunrise_type__": "bytes", "base64": base64.b64encode(bytes(value)).decode("ascii")}
            if isinstance(value, Path):
                return str(value)
            if isinstance(value, (str, int, float, bool)) or value is None:
                return value
            return str(value)
        except Exception:
            return str(value)

    def _decode(self, value: Any) -> Any:
        try:
            if isinstance(value, dict) and value.get("__sunrise_type__") == "QByteArray":
                return QByteArray(base64.b64decode(str(value.get("base64", "")).encode("ascii")))
            if isinstance(value, dict) and value.get("__sunrise_type__") == "bytes":
                return base64.b64decode(str(value.get("base64", "")).encode("ascii"))
        except Exception:
            return None
        return value

    def value(self, key: str, default: Any = None, type: Any = None) -> Any:  # noqa: A002 - Qt compatibility name
        raw = self._data.get(str(key), default)
        val = self._decode(raw)
        if val is None and raw is not None:
            val = raw
        if val is None:
            val = default
        if type is None or val is None:
            return val
        try:
            if type is bool:
                if isinstance(val, bool):
                    return val
                if isinstance(val, str):
                    return val.strip().lower() in {"1", "true", "yes", "y", "on"}
                return bool(val)
            if type is int:
                return int(val)
            if type is float:
                return float(val)
            if type is str:
                return str(val)
            return type(val)
        except Exception:
            return default

    def setValue(self, key: str, value: Any) -> None:
        key = str(key)
        encoded = self._encode(value)
        if self._data.get(key) == encoded:
            return
        old = self._data.get(key, _MISSING_SETTING)
        self._data[key] = encoded
        try:
            self.sync()
        except Exception:
            if old is _MISSING_SETTING:
                self._data.pop(key, None)
            else:
                self._data[key] = old
            raise

    def setValues(self, values: dict[str, Any]) -> None:
        """Store multiple settings with one atomic JSON write.

        Repeated ``setValue`` calls are intentionally kept compatible, while
        dialogs and grouped preference updates can avoid rewriting settings.json
        several times in the same user action.
        """
        if not isinstance(values, dict) or not values:
            return
        snapshot = dict(self._data)
        changed = False
        for key, value in values.items():
            key = str(key)
            encoded = self._encode(value)
            if self._data.get(key) == encoded:
                continue
            self._data[key] = encoded
            changed = True
        if changed:
            try:
                self.sync()
            except Exception:
                self._data = snapshot
                raise

    def remove(self, key: str) -> None:
        snapshot = dict(self._data)
        self._data.pop(str(key), None)
        try:
            self.sync()
        except Exception:
            self._data = snapshot
            raise

    def clear(self) -> None:
        snapshot = dict(self._data)
        self._data.clear()
        try:
            self.sync()
        except Exception:
            self._data = snapshot
            raise

    def allKeys(self) -> list[str]:
        return sorted(str(k) for k in self._data.keys())

    def sync(self) -> None:
        payload = {
            "app": APP_NAME,
            "product_id": APP_PRODUCT_ID,
            "security_profile": APP_SECURITY_PROFILE,
            "runtime_policy": APP_RUNTIME_POLICY,
            "settings_backend": APP_SETTINGS_BACKEND,
            "version": APP_VERSION,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "settings": self._data,
        }
        # A unique sibling prevents simultaneous writers sharing a fixed .tmp
        # name.  Publish only after a complete, flushed JSON write.  A failed
        # replace leaves the previously committed settings file untouched.
        data = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
        fd, temp_name = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def fileName(self) -> str:
        return str(self.path)

__all__ = [name for name in globals() if not name.startswith('_')]
