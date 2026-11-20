from __future__ import annotations

from ._imports import *


def _default_normalize(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "").strip().lower())

def build_layer_ui_number_to_ocg_xref_map(
    doc: "fitz.Document",
    configs: list[dict] | None = None,
    normalize_fn=None,
) -> dict[int, int]:
    """Map layer_ui_configs() 'number' values to real OCG xrefs for `doc`.

    Pure function: operates on the passed document only, so it is safe to call
    on a background-thread document (the base snapshot copy) as well as on the
    live GUI document.
    """
    normalize = normalize_fn or _default_normalize
    try:
        configs = list(configs or [])
        ocgs = doc.get_ocgs() if hasattr(doc, "get_ocgs") else {}
        if not configs or not ocgs:
            return {}
        ordered_ocgs = [(int(xref), dict(info or {})) for xref, info in ocgs.items()]

        by_name: dict[str, list[int]] = {}
        for xref, info in ordered_ocgs:
            key = normalize(str(info.get("name", "")))
            if key:
                by_name.setdefault(key, []).append(int(xref))

        ordered_xrefs = [int(xref) for xref, _ in ordered_ocgs]
        result: dict[int, int] = {}
        used: set[int] = set()
        for idx, cfg in enumerate(configs):
            try:
                number = int(cfg.get("number"))
            except Exception:
                continue
            name_key = normalize(str(cfg.get("text", "")))
            xref = None
            bucket = by_name.get(name_key) or []
            while bucket and bucket[0] in used:
                bucket.pop(0)
            if bucket:
                xref = int(bucket.pop(0))
            elif idx < len(ordered_xrefs):
                candidate = int(ordered_xrefs[idx])
                if candidate not in used:
                    xref = candidate
            if xref is not None:
                result[number] = int(xref)
                used.add(int(xref))
        return result
    except Exception as exc:
        logging.exception("build layer xref map (pure) failed: %s", exc)
        return {}

def sync_persistent_ocg_state_on_target(
    target_doc: "fitz.Document",
    configs: list[dict] | None,
    target_states: dict[int, bool] | None = None,
    normalize_fn=None,
    doc_label: str | None = None,
) -> bool:
    """Write current layer states into `target_doc`'s default OCG config.

    Pure: mutates only `target_doc`.  `configs` must be provided when the target
    is a background-thread copy (its own layer_ui_configs() may be queried, but
    the caller normally passes the GUI-committed configs to guarantee identical
    state).
    """
    try:
        setter = getattr(target_doc, "set_layer", None)
        get_ocgs = getattr(target_doc, "get_ocgs", None)
        if not callable(setter) or not callable(get_ocgs):
            diag_event("layer_persistent_sync_not_supported", doc=doc_label)
            return False
        if configs is None:
            getter = getattr(target_doc, "layer_ui_configs", None)
            configs = [dict(x) for x in list(getter() or [])] if callable(getter) else []
        ocgs = dict(get_ocgs() or {})
        if not configs or not ocgs:
            diag_event("layer_persistent_sync_skip", doc=doc_label, reason="no_configs_or_ocgs")
            return False
        target_states = {int(k): bool(v) for k, v in (target_states or {}).items()}
        number_to_xref = build_layer_ui_number_to_ocg_xref_map(target_doc, configs, normalize_fn=normalize_fn)
        if not number_to_xref:
            diag_event("layer_persistent_sync_skip", doc=doc_label, reason="no_xref_map")
            return False

        on_xrefs: list[int] = []
        off_xrefs: list[int] = []
        mapped_xrefs: set[int] = set()
        for cfg in configs:
            try:
                number = int(cfg.get("number"))
            except Exception:
                continue
            xref = number_to_xref.get(number)
            if xref is None:
                continue
            mapped_xrefs.add(int(xref))
            visible = target_states.get(number, int(cfg.get("on", 0) or 0) == 1)
            (on_xrefs if visible else off_xrefs).append(int(xref))

        # Preserve OCGs not represented in the layer UI by their current state.
        for xref, info in ocgs.items():
            ix = int(xref)
            if ix in mapped_xrefs:
                continue
            (on_xrefs if bool(dict(info or {}).get("on", True)) else off_xrefs).append(ix)

        diag_event("layer_persistent_sync_begin", doc=doc_label, on=len(on_xrefs), off=len(off_xrefs), targets=len(target_states))
        setter(-1, on=on_xrefs, off=off_xrefs)
        diag_event("layer_persistent_sync_done", doc=doc_label, on=len(on_xrefs), off=len(off_xrefs))
        return True
    except Exception as exc:
        logging.exception("persistent OCG sync (pure) failed: %s", exc)
        diag_event("layer_persistent_sync_exception", doc=doc_label, error=str(exc))
        return False
