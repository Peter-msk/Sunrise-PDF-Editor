from __future__ import annotations

from ._imports import *
from .storage import _incremental_write_snapshot


class SnapshotWriteWorker(QObject):
    finished = Signal(object)
    failed = Signal(object)

    def __init__(
        self,
        token: str,
        doc_token: str,
        generation: int,
        source_path: str,
        base_path: str,
        base_sig: str,
        incr_count: int,
        target_states: dict,
        configs: list,
        layer_hash: str,
        cache_dir: str,
        doc_label: str = "",
        output_key: str = "",
        source_descriptor: dict | None = None,
    ) -> None:
        super().__init__()
        self.token = str(token)
        self.doc_token = str(doc_token)
        self.generation = int(generation)
        self.source_path = str(source_path)
        self.base_path = str(base_path or "")
        self.base_sig = str(base_sig or "")
        self.incr_count = int(incr_count or 0)
        self.target_states = {int(k): bool(v) for k, v in dict(target_states or {}).items()}
        self.configs = [dict(x) for x in list(configs or [])]
        self.layer_hash = str(layer_hash or "")
        self.cache_dir = str(cache_dir or "")
        self.doc_label = str(doc_label or "")
        self.output_key = str(output_key or "")
        self.source_descriptor = dict(source_descriptor or {})

    @Slot()
    def run(self) -> None:
        started = time.monotonic()
        try:
            if (
                bool(SECURE_MEMORY_SNAPSHOT_ENABLED)
                and str(self.source_descriptor.get("document_transport", "") or "") == DOCUMENT_TRANSPORT_SHARED_MEMORY
            ):
                document_buffer = build_secure_memory_snapshot(
                    self.source_descriptor,
                    self.configs,
                    self.target_states,
                    generation=self.generation,
                    identity_seed=self.output_key or self.layer_hash or self.doc_token,
                    doc_label=self.doc_label,
                )
                self.finished.emit({
                    "token": self.token,
                    "doc_token": self.doc_token,
                    "generation": self.generation,
                    "base_path": "",
                    "base_sig": "",
                    "incr_count": 0,
                    "output_path": "",
                    "output_key": self.output_key or ("secure_" + str(document_buffer.identity)[:24]),
                    "document_buffer": document_buffer,
                    "secure_memory_snapshot": True,
                    "snapshot_bytes": int(document_buffer.size),
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                })
                return
            base_path, base_sig, reset = ensure_snapshot_base_standalone(
                self.source_path, self.base_path, self.base_sig, self.incr_count, self.cache_dir
            )
            new_incr_count = 0 if reset else int(self.incr_count)
            _incremental_write_snapshot(base_path, self.configs, self.target_states, doc_label=self.doc_label)
            new_incr_count += 1
            output_key = self.output_key or _snapshot_output_key(base_path, self.generation, self.layer_hash)
            self.finished.emit({
                "token": self.token,
                "doc_token": self.doc_token,
                "generation": self.generation,
                "base_path": base_path,
                "base_sig": base_sig,
                "incr_count": int(new_incr_count),
                "output_path": base_path,
                "output_key": output_key,
                "elapsed_ms": int((time.monotonic() - started) * 1000),
            })
        except Exception as exc:
            self.failed.emit({
                "token": self.token,
                "doc_token": self.doc_token,
                "generation": self.generation,
                "error": str(exc),
                "traceback": traceback.format_exc(limit=8),
            })
