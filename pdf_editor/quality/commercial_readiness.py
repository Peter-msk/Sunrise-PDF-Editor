from __future__ import annotations

"""Pure commercial-readiness policy for Sunrise PDF Editor.

This module intentionally has no Qt, fitz, Windows API, installer, or network
imports.  It owns only the pass/fail thresholds used by source, packaged GUI,
corpus, and upgrade/rollback certification tools.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class CommercialReadinessPolicy:
    # A sale-candidate corpus must represent more than one map producer/export.
    min_corpus_documents: int = 10
    min_heavy_onmap_documents: int = 5
    min_distinct_onmap_identities: int = 5
    min_distinct_layer_signatures: int = 3
    # Packaged GUI commercial soak is intentionally long.  Source/headless
    # regression uses the same evaluator with a lower explicit required value.
    min_packaged_soak_seconds: int = 30 * 60
    max_gui_action_latency_ms: int = 2500
    max_memory_growth_bytes: int = 768 * 1024 * 1024
    max_iteration_failure_ratio: float = 0.001
    min_field_observation_span_days: int = 30
    min_field_active_days: int = 15
    min_field_clean_sessions: int = 20
    max_field_unclean_sessions: int = 1
    min_field_uptime_seconds: int = 20 * 60 * 60


@dataclass(frozen=True)
class SoakAssessment:
    passed: bool
    reason: str


@dataclass(frozen=True)
class CorpusAssessment:
    passed: bool
    reason: str


@dataclass(frozen=True)
class UpgradeAssessment:
    passed: bool
    reason: str


@dataclass(frozen=True)
class FieldStabilityAssessment:
    passed: bool
    reason: str


def assess_soak(
    *,
    duration_seconds: float,
    iterations: int,
    failures: int,
    max_action_latency_ms: int,
    memory_growth_bytes: int,
    required_seconds: int,
    policy: CommercialReadinessPolicy | None = None,
) -> SoakAssessment:
    p = policy or CommercialReadinessPolicy()
    required = max(0, int(required_seconds))
    if required and duration_seconds < required:
        return SoakAssessment(False, "duration_below_required_threshold")
    if iterations <= 0:
        return SoakAssessment(False, "no_iterations_completed")
    failure_ratio = float(failures) / float(max(1, iterations))
    if failure_ratio > p.max_iteration_failure_ratio:
        return SoakAssessment(False, "iteration_failure_ratio_exceeded")
    if int(max_action_latency_ms) > p.max_gui_action_latency_ms:
        return SoakAssessment(False, "gui_action_latency_exceeded")
    if int(memory_growth_bytes) > p.max_memory_growth_bytes:
        return SoakAssessment(False, "memory_growth_exceeded")
    return SoakAssessment(True, "commercial_soak_thresholds_satisfied")


def assess_corpus(
    *,
    document_count: int,
    heavy_onmap_count: int,
    distinct_onmap_identities: int,
    distinct_layer_signatures: int,
    failed_documents: int,
    strict: bool,
    policy: CommercialReadinessPolicy | None = None,
) -> CorpusAssessment:
    p = policy or CommercialReadinessPolicy()
    if failed_documents:
        return CorpusAssessment(False, "one_or_more_documents_failed")
    if not strict:
        return CorpusAssessment(document_count > 0, "non_strict_corpus_smoke")
    if document_count < p.min_corpus_documents:
        return CorpusAssessment(False, "insufficient_document_count")
    if heavy_onmap_count < p.min_heavy_onmap_documents:
        return CorpusAssessment(False, "insufficient_heavy_onmap_count")
    if distinct_onmap_identities < p.min_distinct_onmap_identities:
        return CorpusAssessment(False, "insufficient_distinct_onmap_identities")
    if distinct_layer_signatures < p.min_distinct_layer_signatures:
        return CorpusAssessment(False, "insufficient_layer_signature_diversity")
    return CorpusAssessment(True, "commercial_corpus_thresholds_satisfied")


def assess_upgrade(
    *,
    previous_installed: bool,
    candidate_installed: bool,
    candidate_version_expected: bool,
    candidate_newer_than_previous: bool,
    candidate_smoke_passed: bool,
    settings_preserved_after_upgrade: bool,
    rollback_installed: bool,
    rollback_version_restored: bool,
    settings_preserved_after_rollback: bool,
) -> UpgradeAssessment:
    required = {
        "previous_installed": previous_installed,
        "candidate_installed": candidate_installed,
        "candidate_version_expected": candidate_version_expected,
        "candidate_newer_than_previous": candidate_newer_than_previous,
        "candidate_smoke_passed": candidate_smoke_passed,
        "settings_preserved_after_upgrade": settings_preserved_after_upgrade,
        "rollback_installed": rollback_installed,
        "rollback_version_restored": rollback_version_restored,
        "settings_preserved_after_rollback": settings_preserved_after_rollback,
    }
    failed = [name for name, ok in required.items() if not bool(ok)]
    if failed:
        return UpgradeAssessment(False, "missing:" + ",".join(failed))
    return UpgradeAssessment(True, "upgrade_and_manual_rollback_roundtrip_satisfied")


def assess_field_stability(
    *,
    observation_span_days: int,
    active_days: int,
    clean_sessions: int,
    unclean_sessions: int,
    total_uptime_seconds: float,
    policy: CommercialReadinessPolicy | None = None,
) -> FieldStabilityAssessment:
    p = policy or CommercialReadinessPolicy()
    if int(observation_span_days) < p.min_field_observation_span_days:
        return FieldStabilityAssessment(False, "observation_span_below_30_days")
    if int(active_days) < p.min_field_active_days:
        return FieldStabilityAssessment(False, "insufficient_active_field_days")
    if int(clean_sessions) < p.min_field_clean_sessions:
        return FieldStabilityAssessment(False, "insufficient_clean_field_sessions")
    if int(unclean_sessions) > p.max_field_unclean_sessions:
        return FieldStabilityAssessment(False, "too_many_unclean_field_sessions")
    if float(total_uptime_seconds) < p.min_field_uptime_seconds:
        return FieldStabilityAssessment(False, "insufficient_field_uptime")
    return FieldStabilityAssessment(True, "thirty_day_field_stability_thresholds_satisfied")
