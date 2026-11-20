from __future__ import annotations

from pathlib import Path
from typing import Any


def collect_document_health(doc: object) -> dict[str, Any]:
    if doc is None:
        return {}
    return {
        "file_name": str(getattr(doc, "file_name", "") or ""),
        "page_count": int(getattr(doc, "page_count", 0) or 0),
        "current_page": int(getattr(doc, "current_page", 0) or 0) + 1,
        "dirty": bool(getattr(doc, "dirty", False)),
        "document_profile": str(getattr(doc, "document_profile", "standard") or "standard"),
        "standard_pdf_guard": bool(getattr(doc, "standard_pdf_guard", False)),
        "onmap_mode": bool(getattr(doc, "onmap_mode", False)),
        "heavy_layer_mode": bool(getattr(doc, "heavy_layer_mode", False)),
        "viewport_render_enabled": bool(getattr(doc, "viewport_render_enabled", True)),
        "worker_render_inflight": bool(getattr(doc, "worker_render_inflight", False)),
        "worker_render_fail_count": int(getattr(doc, "worker_render_fail_count", 0) or 0),
        "last_transport_mode": str(getattr(doc, "onmap_last_transport_mode", "") or ""),
        "last_cache_result": str(getattr(doc, "onmap_last_cache_result", "") or ""),
        "snapshot_key": str(getattr(doc, "worker_preview_key", "") or ""),
        "layer_state_hash": str(getattr(doc, "layer_state_hash", "") or ""),
    }


def collect_runtime_health(window: object) -> dict[str, Any]:
    docs = list(getattr(window, "work_docs", []) or [])
    active_doc = None
    try:
        active_doc = window.active_doc() if hasattr(window, "active_doc") else None
    except Exception:
        active_doc = None
    tile_cache = getattr(window, "_onmap_tile_cache", None)
    disk_cache = getattr(window, "_onmap_disk_tile_cache", None)
    worker = getattr(window, "_onmap_render_worker", None)
    return {
        "active_document": collect_document_health(active_doc),
        "documents": [collect_document_health(doc) for doc in docs],
        "open_document_count": len(docs),
        "dirty_document_count": len([d for d in docs if bool(getattr(d, "dirty", False))]),
        "onmap_document_count": len([d for d in docs if bool(getattr(d, "onmap_mode", False))]),
        "heavy_layer_document_count": len([d for d in docs if bool(getattr(d, "heavy_layer_mode", False))]),
        "tile_cache_items": len(tile_cache) if tile_cache is not None and hasattr(tile_cache, "__len__") else None,
        "disk_tile_cache_available": disk_cache is not None,
        "render_worker_available": worker is not None,
        "export_jobs_running": len(getattr(window, "_onmap_export_jobs", []) or []),
    }


def format_runtime_health_report(health: dict[str, Any]) -> list[str]:
    active = dict(health.get("active_document") or {})
    lines = [
        "[온맵/렌더링 Health]",
        f"열린 문서 수: {health.get('open_document_count', 0)}",
        f"변경 문서 수: {health.get('dirty_document_count', 0)}",
        f"온맵 문서 수: {health.get('onmap_document_count', 0)}",
        f"대용량 레이어 문서 수: {health.get('heavy_layer_document_count', 0)}",
        f"렌더 worker: {'사용 가능' if health.get('render_worker_available') else '없음'}",
        f"메모리 tile cache: {health.get('tile_cache_items') if health.get('tile_cache_items') is not None else '-'}",
        f"디스크 tile cache: {'사용 가능' if health.get('disk_tile_cache_available') else '없음'}",
        f"실행 중 export job: {health.get('export_jobs_running', 0)}",
    ]
    if active:
        lines.extend([
            "",
            "[활성 문서 Health]",
            f"파일: {active.get('file_name', '')}",
            f"프로파일: {active.get('document_profile', '')}",
            f"일반 PDF 보호: {active.get('standard_pdf_guard')}",
            f"온맵 모드: {active.get('onmap_mode')}",
            f"대용량 레이어 모드: {active.get('heavy_layer_mode')}",
            f"viewport 렌더: {active.get('viewport_render_enabled')}",
            f"worker 진행 중: {active.get('worker_render_inflight')}",
            f"worker 실패 수: {active.get('worker_render_fail_count')}",
            f"최근 transport: {active.get('last_transport_mode', '') or '-'}",
            f"최근 cache: {active.get('last_cache_result', '') or '-'}",
            f"snapshot key: {active.get('snapshot_key', '') or '-'}",
            f"layer hash: {active.get('layer_state_hash', '') or '-'}",
        ])
    return lines
