"""Server-side related-incident & duplicate detection service combining embeddings & metadata."""

from __future__ import annotations

import math
from typing import Literal
from uuid import UUID

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.domain.spatial_distinction import detect_conflicting_spatial_side
from app.features.ai_case.contracts import RelatedIncidentMatchType
from app.features.ai_support.knowledge_rag import _tokenize_multilingual
from app.features.department_ai.cnn_image_evaluator import (
    CnnEvaluationReport,
    evaluate_cnn_image_similarity,
)
from app.features.department_ai.embedding_client import (
    ConfiguredImageEmbeddingTransport,
    EmbeddingTransport,
    HttpxEmbeddingTransport,
    ImageEmbeddingTransport,
    cosine_similarity,
)
from app.features.department_ai.incident_repository import (
    IncidentMatchingRepository,
    PostgresIncidentRepository,
)
from app.features.department_ai.knowledge_and_incident_schemas import (
    IncidentLinkDecisionRequest,
    IncidentLinkProposalRequest,
    IncidentLinkRecordView,
    RelatedIncidentSuggestionView,
    ServerIncidentCandidate,
    ServerRelatedIncidentSearchResult,
    StaffIncidentsOverviewResponse,
)
from app.features.department_ai.model_client import ModelRuntimeError


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


class DepartmentIncidentMatchingService:
    """Computes related-incident suggestions using server-side candidates and honest signals."""

    def __init__(
        self,
        repo: IncidentMatchingRepository,
        embedder: EmbeddingTransport,
        image_embedder: ImageEmbeddingTransport | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._repo = repo
        self._embedder = embedder
        self._image_embedder = image_embedder or ConfiguredImageEmbeddingTransport(
            settings or get_settings()
        )
        self._settings = settings or get_settings()

    def _resolve_vectors(
        self, items: list[ServerIncidentCandidate]
    ) -> tuple[dict[UUID, list[float]], str | None]:
        """Load or embed missing text vectors cleanly without mixing embedding models."""
        if not self._embedder.is_configured():
            return {}, "EMBEDDING_PROVIDER_UNCONFIGURED"

        vectors: dict[UUID, list[float]] = {}
        missing: list[ServerIncidentCandidate] = []
        for item in items:
            if (
                item.existing_text_embedding is not None
                and item.existing_embedding_model == self._embedder.model_name
                and item.existing_embedding_version == self._embedder.model_version
                and item.existing_embedding_dimensions == self._embedder.dimensions
            ):
                vectors[item.grievance_id] = item.existing_text_embedding
            else:
                missing.append(item)

        if missing:
            try:
                embedded = self._embedder.embed_texts(
                    [f"{m.title}\n{m.description}" for m in missing],
                    task_type="SEMANTIC_SIMILARITY",
                )
                for m, vec in zip(missing, embedded, strict=True):
                    vectors[m.grievance_id] = vec.values
                    self._repo.upsert_grievance_embedding(m, vec)
            except ModelRuntimeError as exc:
                return vectors, exc.code

        return vectors, None

    def find_related_incidents(
        self,
        actor: AuthenticatedCitizen,
        *,
        grievance_ref_or_id: str,
        limit: int = 6,
        pinned_department_id: UUID | None = None,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> ServerRelatedIncidentSearchResult:
        src, candidates = self._repo.load_source_and_candidates(
            actor.user_id,
            ref_or_id=grievance_ref_or_id,
            limit=40,
            pinned_department_id=pinned_department_id,
            allowed_jurisdiction_ids=allowed_jurisdiction_ids,
            scope_mode=scope_mode,
        )
        all_items = [src, *candidates]
        vectors, embed_error = self._resolve_vectors(all_items)
        semantic_mode: Literal["embedding_vector", "provider_unavailable"] = (
            "embedding_vector"
            if src.grievance_id in vectors and not embed_error
            else "provider_unavailable"
        )

        # Visual similarity is only active if the image embedder reports configured AND visual
        # scoring runs.
        img_enabled = False
        img_reason = (
            "CNN/visual similarity disabled: candidate evidence image scoring is not active in "
            "this runtime."
            if not self._image_embedder.is_configured()
            else "CNN/visual similarity backend configured without live evidence pair scoring."
        )

        suggestions: list[RelatedIncidentSuggestionView] = []
        src_tokens = _tokenize_multilingual(f"{src.title} {src.description}")

        for cand in candidates:
            if cand.grievance_id == src.grievance_id:
                continue

            cand_tokens = _tokenize_multilingual(f"{cand.title} {cand.description}")
            union = src_tokens | cand_tokens
            lexical = round((len(src_tokens & cand_tokens) / len(union)) if union else 0.0, 4)

            sem_sim: float | None = None
            if src.grievance_id in vectors and cand.grievance_id in vectors:
                sem_sim = round(
                    max(
                        0.0,
                        cosine_similarity(vectors[src.grievance_id], vectors[cand.grievance_id]),
                    ),
                    4,
                )

            same_category = bool(
                src.category_id and cand.category_id and src.category_id == cand.category_id
            )
            same_jurisdiction = bool(
                src.jurisdiction_id
                and cand.jurisdiction_id
                and src.jurisdiction_id == cand.jurisdiction_id
            )
            same_locality = bool(
                src.broad_locality
                and cand.broad_locality
                and src.broad_locality.strip().lower() == cand.broad_locality.strip().lower()
            )

            dist_m: float | None = None
            geo_close = False
            geo_far = False
            exact_same_coords = False
            distinct_coords = False
            if cand.postgis_distance_meters is not None:
                dist_m = round(cand.postgis_distance_meters, 2)
            elif (
                src.latitude is not None
                and src.longitude is not None
                and cand.latitude is not None
                and cand.longitude is not None
            ):
                dist_m = round(
                    _haversine_meters(src.latitude, src.longitude, cand.latitude, cand.longitude), 2
                )

            if dist_m is not None:
                if dist_m < 1.0:
                    exact_same_coords = True
                    geo_close = True
                elif dist_m <= 250.0:
                    distinct_coords = True
                    geo_close = True
                elif dist_m > 1500.0:
                    distinct_coords = True
                    geo_far = True
                else:
                    distinct_coords = True

            hours_apart = round(abs((src.created_at - cand.created_at).total_seconds()) / 3600.0, 1)
            time_close = hours_apart <= 48.0

            text_signal = sem_sim if sem_sim is not None else lexical
            signals: list[str] = []
            if sem_sim is not None and sem_sim >= 0.45:
                signals.append("multilingual_semantic_match")
            if lexical >= 0.20:
                signals.append("lexical_text_overlap")
            if same_category:
                signals.append("category_match")
            if same_jurisdiction:
                signals.append("jurisdiction_match")
            if same_locality:
                signals.append("locality_match")
            if exact_same_coords:
                signals.append("exact_coordinate_match")
            elif distinct_coords:
                signals.append("distinct_coordinates_1m_plus")
            if geo_close:
                signals.append("geo_proximity_250m")
            if time_close:
                signals.append("temporal_proximity_48h")

            # Prevent collapsing distinct incidents at the same location:
            # Require meaningful semantic/text similarity before location/time can push above
            # threshold!
            if text_signal < 0.25 and not (same_category and text_signal >= 0.18):
                continue

            score = text_signal * 0.58
            if same_category:
                score += 0.18
            if geo_close or same_locality:
                score += 0.14
            if same_jurisdiction:
                score += 0.05
            if time_close:
                score += 0.05

            clamped = min(round(score, 3), 0.99)
            if clamped < 0.38:
                continue

            side_conflict = detect_conflicting_spatial_side(
                f"{src.title} {src.description}",
                f"{cand.title} {cand.description}",
            )
            if geo_close and side_conflict is not None:
                signals.append("distinct_side_or_spot")
                signals.append(f"spatial_side_conflict:{side_conflict}")

            if geo_close and side_conflict is not None:
                match_type = RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
                explanation = (
                    f"Nearby coordinates ({dist_m} m apart) have distinct directional/side-of-road "
                    f"markers ({side_conflict}); treat as separate incidents and preserve both "
                    "records."
                )
            elif distinct_coords:
                match_type = RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
                explanation = (
                    f"Distinct coordinates ({dist_m} m apart, >= 1 m); treat as a separate "
                    "grievance rather than a duplicate."
                )
            elif (
                src.citizen_user_id == cand.citizen_user_id
                and clamped >= 0.58
                and (exact_same_coords or dist_m is None)
            ):
                match_type = RelatedIncidentMatchType.SAME_CITIZEN_DUPLICATE
                explanation = (
                    "Same citizen reported closely matching issue text and category at matching "
                    "coordinates; review for duplicate link."
                )
            elif (
                (exact_same_coords or (dist_m is None and (same_locality or same_jurisdiction)))
                and not geo_far
                and (time_close or same_category)
            ):
                match_type = RelatedIncidentMatchType.MULTI_CITIZEN_SAME_INCIDENT
                explanation = (
                    "Multiple reports with matching semantic topic near the same location/window "
                    "suggest one incident."
                )
            elif geo_far or (not same_locality and text_signal >= 0.40):
                match_type = RelatedIncidentMatchType.SIMILAR_DIFFERENT_LOCATION
                explanation = "Semantically similar complaint reported in a separate location."
            else:
                match_type = RelatedIncidentMatchType.RECURRING_ROOT_CAUSE
                explanation = "Related recurring pattern within department scope."

            suggestions.append(
                RelatedIncidentSuggestionView(
                    target_grievance_id=cand.grievance_id,
                    target_tracking_ref=cand.tracking_ref,
                    target_status=cand.status,
                    target_sla_due_at=cand.sla_due_at,
                    target_category_id=cand.category_id,
                    target_jurisdiction_name=cand.jurisdiction_name,
                    target_title=cand.title,
                    match_type=match_type,
                    similarity_score=clamped,
                    semantic_similarity=sem_sim,
                    lexical_similarity=lexical,
                    image_similarity=None,
                    distance_meters=dist_m,
                    hours_apart=hours_apart,
                    matched_signals=signals,
                    explanation=explanation,
                )
            )

        suggestions.sort(key=lambda s: s.similarity_score, reverse=True)
        return ServerRelatedIncidentSearchResult(
            source_grievance_id=src.grievance_id,
            source_tracking_ref=src.tracking_ref,
            source_status=src.status,
            source_sla_due_at=src.sla_due_at,
            candidate_pool_size=len(candidates),
            semantic_mode=semantic_mode,
            embedding_model=self._embedder.model_name
            if semantic_mode == "embedding_vector"
            else None,
            embedding_version=self._embedder.model_version
            if semantic_mode == "embedding_vector"
            else None,
            image_similarity_enabled=img_enabled,
            image_similarity_reason=img_reason,
            degraded_reason=embed_error,
            suggestions=suggestions[:limit],
        )

    def propose_link(
        self,
        actor: AuthenticatedCitizen,
        payload: IncidentLinkProposalRequest,
        *,
        pinned_department_id: UUID | None = None,
        allowed_jurisdiction_ids: tuple[UUID, ...] | None = None,
        scope_mode: str = "department_all",
    ) -> IncidentLinkRecordView:
        return self._repo.propose_incident_link(
            actor.user_id,
            source_grievance_id=payload.source_grievance_id,
            target_grievance_id=payload.target_grievance_id,
            incident_id=payload.incident_id,
            incident_title=payload.incident_title,
            match_type=payload.match_type,
            similarity_score=payload.similarity_score,
            signal_summary=payload.signal_summary,
            explanation=payload.explanation,
            model_provider=self._embedder.provider_name if self._embedder.is_configured() else None,
            model_name=self._embedder.model_name if self._embedder.is_configured() else None,
            pinned_department_id=pinned_department_id,
            allowed_jurisdiction_ids=allowed_jurisdiction_ids,
            scope_mode=scope_mode,
        )

    def decide_link(
        self, actor: AuthenticatedCitizen, link_id: UUID, payload: IncidentLinkDecisionRequest
    ) -> IncidentLinkRecordView:
        return self._repo.decide_incident_link(
            actor.user_id,
            link_id,
            decision=payload.decision,
            note=payload.note,
        )

    def get_overview(
        self,
        actor: AuthenticatedCitizen,
        *,
        grievance_id: UUID | None = None,
        department_id: UUID | None = None,
    ) -> StaffIncidentsOverviewResponse:
        links = self._repo.list_incident_links(
            actor.user_id, grievance_id=grievance_id, department_id=department_id
        )
        cnn_eval = evaluate_cnn_image_similarity(
            production_enabled=bool(self._settings.enable_cnn_image_similarity)
        )
        return StaffIncidentsOverviewResponse(links=links, cnn_evaluation=cnn_eval)

    def get_cnn_evaluation(self) -> CnnEvaluationReport:
        return evaluate_cnn_image_similarity(
            production_enabled=bool(self._settings.enable_cnn_image_similarity)
        )


def build_department_incident_service(
    settings: Settings | None = None,
) -> DepartmentIncidentMatchingService:
    cfg = settings or get_settings()
    return DepartmentIncidentMatchingService(
        repo=PostgresIncidentRepository(cfg),
        embedder=HttpxEmbeddingTransport(cfg),
        image_embedder=ConfiguredImageEmbeddingTransport(cfg),
        settings=cfg,
    )
