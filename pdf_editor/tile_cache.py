from __future__ import annotations

import hashlib
import json
import math
import os
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtGui import QPixmap

from .viewport.onmap_render_plan import reusable_zoom_tile


@dataclass
class TileCacheEntry:
    pixmap: QPixmap
    tile_rect: tuple[int, int, int, int]
    canvas_width: int
    canvas_height: int
    page_index: int
    zoom: float
    nbytes: int
    meta: dict[str, Any]


class TileLRUCache:
    """Small byte-budget LRU cache for viewport PDF tiles.

    The cache lives only in the GUI process and stores QPixmap instances that are
    ready to paint. It is keyed by document/page/zoom/layer-hash/tile-rect, so
    stale layer states cannot be reused after OCG changes.
    """

    def __init__(self, max_bytes: int, max_items: int = 96) -> None:
        self.max_bytes = max(0, int(max_bytes))
        self.max_items = max(1, int(max_items))
        self.current_bytes = 0
        self._items: OrderedDict[str, TileCacheEntry] = OrderedDict()

    def __len__(self) -> int:
        return len(self._items)

    def clear(self) -> None:
        self._items.clear()
        self.current_bytes = 0

    def get(self, key: str) -> TileCacheEntry | None:
        if not key:
            return None
        entry = self._items.get(str(key))
        if entry is None:
            return None
        self._items.move_to_end(str(key))
        return entry


    def find_covering(
        self,
        prefix: str,
        visible_rect: tuple[int, int, int, int],
        *,
        page_index: int,
        zoom: float,
        canvas_width: int,
        canvas_height: int,
        zoom_tolerance: float = 0.0015,
    ) -> tuple[str, TileCacheEntry] | None:
        """Return the newest cached tile that covers the current visible viewport.

        This is intentionally conservative: document/layer/backend identity is
        still encoded in ``prefix`` by the caller.  We only reuse a tile when it
        belongs to the same page/canvas/zoom bucket and fully contains the
        visible rectangle.
        """
        if not prefix or not self._items:
            return None
        ix0, iy0, ix1, iy1 = tuple(int(v) for v in visible_rect)
        for key in reversed(self._items):
            if not str(key).startswith(str(prefix) + "|tile:"):
                continue
            entry = self._items.get(key)
            if entry is None:
                continue
            try:
                if int(entry.page_index) != int(page_index):
                    continue
                if int(entry.canvas_width) != int(canvas_width) or int(entry.canvas_height) != int(canvas_height):
                    continue
                if abs(float(entry.zoom) - float(zoom)) > float(zoom_tolerance):
                    continue
                ox0, oy0, ox1, oy1 = tuple(int(v) for v in entry.tile_rect)
                if ox0 <= ix0 and oy0 <= iy0 and ox1 >= ix1 and oy1 >= iy1:
                    self._items.move_to_end(str(key))
                    return str(key), entry
            except Exception:
                continue
        return None

    def find_nearest_zoom(
        self,
        reuse_scope: str,
        target_visible_rect: tuple[int, int, int, int],
        *,
        page_index: int,
        target_zoom: float,
        min_scale: float = 0.70,
        max_scale: float = 1.40,
    ) -> tuple[str, TileCacheEntry, tuple[int, int, int, int], float] | None:
        """Find the newest closest-zoom tile that covers the target viewport.

        The result is for transient display only.  Exact rendering still runs
        after the interaction settles, so export and final preview fidelity are
        unchanged.
        """
        scope = str(reuse_scope or "")
        if not scope or not self._items:
            return None
        candidates: list[tuple[float, int, str, TileCacheEntry, tuple[int, int, int, int], float]] = []
        for order, key in enumerate(reversed(self._items)):
            entry = self._items.get(key)
            if entry is None:
                continue
            try:
                if str((entry.meta or {}).get("reuse_scope", "")) != scope:
                    continue
                if int(entry.page_index) != int(page_index):
                    continue
                reusable = reusable_zoom_tile(
                    source_zoom=float(entry.zoom),
                    target_zoom=float(target_zoom),
                    source_tile_rect=tuple(int(v) for v in entry.tile_rect),
                    target_visible_rect=tuple(int(v) for v in target_visible_rect),
                    min_scale=float(min_scale),
                    max_scale=float(max_scale),
                )
                if reusable is None:
                    continue
                scale, mapped_rect = reusable
                candidates.append((abs(float(entry.zoom) - float(target_zoom)), order, str(key), entry, mapped_rect, float(scale)))
            except Exception:
                continue
        if not candidates:
            return None
        _, _, key, entry, mapped_rect, scale = min(candidates, key=lambda item: (item[0], item[1]))
        self._items.move_to_end(key)
        return key, entry, mapped_rect, scale

    def put(self, key: str, entry: TileCacheEntry) -> None:
        if not key or self.max_bytes <= 0:
            return
        key = str(key)
        try:
            if key in self._items:
                old = self._items.pop(key)
                self.current_bytes = max(0, self.current_bytes - int(old.nbytes))
            self._items[key] = entry
            self._items.move_to_end(key)
            self.current_bytes += max(0, int(entry.nbytes))
            self._evict()
        except Exception:
            # Cache failure must never affect the viewer.
            try:
                self.clear()
            except Exception:
                pass


    def _evict(self) -> None:
        while self._items and (self.current_bytes > self.max_bytes or len(self._items) > self.max_items):
            _, entry = self._items.popitem(last=False)
            self.current_bytes = max(0, self.current_bytes - int(entry.nbytes))


class TileDiskCache:
    """Persistent PNG tile cache for On-Map viewport tiles.

    This cache is intentionally conservative: it stores complete viewport tile
    pixmaps keyed by a stable hash, plus small JSON metadata.  It does not change
    rendering correctness; it only avoids re-rasterizing the same document / page
    / layer-state / zoom / tile rectangle.
    """

    def __init__(self, root: str | Path, max_bytes: int, max_items: int = 4096) -> None:
        self.root = Path(root)
        self.max_bytes = max(0, int(max_bytes))
        self.max_items = max(1, int(max_items))
        self._last_pruned_second = -1
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def _hash_key(self, key: str) -> str:
        return hashlib.sha256(str(key or "").encode("utf-8", errors="ignore")).hexdigest()

    def _paths(self, key: str) -> tuple[Path, Path]:
        h = self._hash_key(key)
        d = self.root / h[:2] / h[2:4]
        return d / f"{h}.png", d / f"{h}.json"

    def get(self, key: str) -> TileCacheEntry | None:
        if not key or self.max_bytes <= 0:
            return None
        img_path, meta_path = self._paths(key)
        try:
            if not img_path.is_file() or not meta_path.is_file():
                return None
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            # A tile and its metadata are a single cache record. Reject old,
            # interrupted or cross-written pairs rather than showing a tile
            # from the wrong page/OCG state (a miss triggers normal rendering).
            if not isinstance(meta, dict) or meta.get("key_hash") != self._hash_key(key):
                return None
            expected_hash = str(meta.get("image_sha256", ""))
            if len(expected_hash) != 64:
                return None
            image_bytes = img_path.read_bytes()
            if not image_bytes or len(image_bytes) > self.max_bytes:
                return None
            if hashlib.sha256(image_bytes).hexdigest() != expected_hash:
                return None
            rect_raw = meta["tile_rect"]
            if not isinstance(rect_raw, list) or len(rect_raw) != 4:
                return None
            rect = tuple(int(v) for v in rect_raw)
            canvas_width = int(meta["canvas_width"])
            canvas_height = int(meta["canvas_height"])
            page_index = int(meta["page_index"])
            zoom = float(meta["zoom"])
            if not (canvas_width > 0 and canvas_height > 0 and page_index >= 0
                    and math.isfinite(zoom) and zoom > 0
                    and 0 <= rect[0] < rect[2] <= canvas_width
                    and 0 <= rect[1] < rect[3] <= canvas_height):
                return None
            # The PNG bytes are already in memory for SHA-256 verification.
            # Decode from the verified bytes instead of reopening the same file.
            pixmap = QPixmap()
            if not pixmap.loadFromData(image_bytes, b"PNG") or pixmap.isNull():
                return None
            try:
                now = time.time()
                os.utime(img_path, (now, now))
                os.utime(meta_path, (now, now))
            except OSError:
                pass
            return TileCacheEntry(
                pixmap=pixmap,
                tile_rect=rect,
                canvas_width=canvas_width,
                canvas_height=canvas_height,
                page_index=page_index,
                zoom=zoom,
                nbytes=len(image_bytes),
                meta=dict(meta.get("meta", {}) or {}),
            )
        except Exception:
            return None

    def put(self, key: str, entry: TileCacheEntry) -> bool:
        if not key or self.max_bytes <= 0 or entry.pixmap.isNull():
            return False
        img_path, meta_path = self._paths(key)
        tmp_img: Path | None = None
        tmp_meta: Path | None = None
        try:
            rect = tuple(int(v) for v in entry.tile_rect)
            canvas_width = int(entry.canvas_width)
            canvas_height = int(entry.canvas_height)
            zoom = float(entry.zoom)
            if not (len(rect) == 4 and canvas_width > 0 and canvas_height > 0
                    and int(entry.page_index) >= 0 and math.isfinite(zoom) and zoom > 0
                    and 0 <= rect[0] < rect[2] <= canvas_width
                    and 0 <= rect[1] < rect[3] <= canvas_height):
                return False
            img_path.parent.mkdir(parents=True, exist_ok=True)
            # Distinct staging paths prevent concurrent tile writes from
            # clobbering one another's temporary image or metadata.
            token = uuid.uuid4().hex
            tmp_img = img_path.with_name(f"{img_path.stem}.{token}.tmp.png")
            tmp_meta = meta_path.with_name(f"{meta_path.stem}.{token}.tmp.json")
            if not entry.pixmap.save(str(tmp_img), "PNG"):
                return False
            nbytes = int(tmp_img.stat().st_size)
            if nbytes <= 0 or nbytes > self.max_bytes:
                return False
            meta = {
                "key_hash": self._hash_key(key),
                "image_sha256": hashlib.sha256(tmp_img.read_bytes()).hexdigest(),
                "tile_rect": list(rect),
                "canvas_width": canvas_width,
                "canvas_height": canvas_height,
                "page_index": int(entry.page_index),
                "zoom": zoom,
                "nbytes": nbytes,
                "meta": dict(entry.meta or {}),
                "stored_at": int(time.time()),
            }
            tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            # Publish metadata last; a reader can never trust a half-written
            # pair because the image hash is checked on every cache hit.
            tmp_img.replace(img_path)
            tmp_meta.replace(meta_path)
            self._prune_lazily()
            return True
        except Exception:
            return False
        finally:
            for candidate in (tmp_img, tmp_meta):
                if candidate is not None:
                    try:
                        candidate.unlink(missing_ok=True)
                    except OSError:
                        pass

    def _prune_lazily(self) -> None:
        """Prune with a small probability to keep normal tile writes cheap."""
        try:
            # Throttle by wall-clock *and* by the last completed scan. Previously
            # every tile stored during the same 1/17-second bucket triggered a
            # full directory scan, stalling busy pan/zoom bursts repeatedly.
            second = int(time.time())
            if second % 17 != 0 or self._last_pruned_second == second:
                return
            self._last_pruned_second = second
            records: list[tuple[float, int, Path, Path]] = []
            total = 0
            for img in self.root.glob("*/*/*.png"):
                # A concurrent writer owns unique staging PNGs until publish.
                if img.name.endswith(".tmp.png"):
                    continue
                try:
                    meta = img.with_suffix(".json")
                    size = int(img.stat().st_size)
                    total += size
                    mtime = float(img.stat().st_mtime)
                    records.append((mtime, size, img, meta))
                except Exception:
                    continue
            records.sort(key=lambda x: x[0])
            while records and (total > self.max_bytes or len(records) > self.max_items):
                _, size, img, meta = records.pop(0)
                try:
                    img.unlink(missing_ok=True)
                    meta.unlink(missing_ok=True)
                except Exception:
                    pass
                total = max(0, total - int(size))
        except Exception:
            pass
