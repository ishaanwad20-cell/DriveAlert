"""Module 5.4 inference engine wrapper producing structured Module 6 predictions."""

import time
from typing import Any, Dict, List, Optional

from src.inference import DriveAlertPredictor, LoadedModelArtifact
from src.realtime.config import InferenceRealtimeConfig
from src.realtime.feature_adapter import FeatureAdapter
from src.realtime.types import (
    PipelineStatus,
    RealtimePredictionOutput,
    SensorHealthStatus,
    SynchronizedWindow,
)


class RealtimeInferenceEngine:
    """Bridges validated SynchronizedWindow features to Module 5.4 DriveAlertPredictor."""

    def __init__(
        self,
        inf_cfg: InferenceRealtimeConfig,
        *,
        predictor: Optional[DriveAlertPredictor] = None,
        feature_adapter: Optional[FeatureAdapter] = None,
    ) -> None:
        self.inf_cfg = inf_cfg
        self.predictor = predictor or DriveAlertPredictor(
            models_dir=inf_cfg.models_dir,
            verify_checksums=inf_cfg.verify_checksums,
        )
        self.feature_adapter = feature_adapter or FeatureAdapter()
        self.model_id = inf_cfg.model_id
        self.artifact: LoadedModelArtifact = self.predictor.get_model(self.model_id)

    def set_model(self, model_id: str) -> LoadedModelArtifact:
        """Switch active registered Module 5.4 model without retraining."""
        art = self.predictor.get_model(model_id)
        self.model_id = model_id
        self.artifact = art
        return art

    def _base_payload(
        self,
        window: SynchronizedWindow,
        status: PipelineStatus,
        *,
        now_monotonic_sec: float,
        prediction: Optional[Dict[str, Any]] = None,
        features: Optional[Dict[str, float]] = None,
        window_ready: bool = False,
        latency_ms: float = 0.0,
        vision_avail: Optional[bool] = None,
        ecg_avail: Optional[bool] = None,
        reasons: Optional[List[str]] = None,
    ) -> RealtimePredictionOutput:
        return RealtimePredictionOutput(
            timestamp=window.window_end_iso,
            monotonic_sec=float(now_monotonic_sec),
            window_id=window.window_id,
            window_index=window.window_index,
            window_duration_sec=round(window.window_duration_sec, 3),
            status=status,
            model_id=self.artifact.model_id,
            model_version=self.artifact.model_version,
            prediction=prediction
            or {
                "task": self.artifact.task,
                "class": None,
                "label": None,
                "probabilities": None,
                "positive_probability": None,
                "decision_margin": None,
            },
            modalities={
                "vision_available": (
                    window.vision_available if vision_avail is None else vision_avail
                ),
                "ecg_available": window.ecg_available if ecg_avail is None else ecg_avail,
                "model_modality": self.artifact.modality,
                "is_late_fusion": self.artifact.is_late_fusion,
            },
            quality={
                "camera_status": window.vision_status.value,
                "ecg_status": window.ecg_status.value,
                "face_detection_pct": round(window.face_detection_pct, 2),
                "vision_observation_count": window.vision_observation_count,
                "vision_detected_count": window.vision_detected_count,
                "ecg_sample_count": window.ecg_sample_count,
                "ecg_effective_fs_hz": (
                    round(window.ecg_effective_fs_hz, 2)
                    if window.ecg_effective_fs_hz is not None
                    else None
                ),
                "ecg_coverage_pct": round(window.ecg_coverage_pct, 2),
                "valid_rr_count": window.valid_rr_count,
                "rejected_rr_count": window.rejected_rr_count,
                "ecg_saturated_pct": round(window.ecg_saturated_pct, 2),
                "ecg_flatline": window.ecg_flatline,
                "vision_quality_ok": window.vision_quality_ok,
                "ecg_quality_ok": window.ecg_quality_ok,
            },
            features=features or {},
            processing={
                "window_ready": window_ready,
                "inference_latency_ms": round(latency_ms, 3),
                "missing_features": list(window.missing_features),
            },
            reasons=list(reasons if reasons is not None else window.reasons),
        )

    def predict_window(
        self,
        window: SynchronizedWindow,
        *,
        now_monotonic_sec: float,
    ) -> RealtimePredictionOutput:
        """Validate quality/availability, adapt features, and invoke Module 5.4 inference."""
        art = self.artifact
        allow_fallback = bool(
            art.is_late_fusion and self.inf_cfg.allow_missing_modality_fallback
        )

        # Gate by required sensor availability & quality before running any model
        if art.modality == "vision":
            if window.vision_status == SensorHealthStatus.UNAVAILABLE:
                return self._base_payload(
                    window,
                    PipelineStatus.SENSOR_UNAVAILABLE,
                    now_monotonic_sec=now_monotonic_sec,
                    reasons=window.reasons + ["vision_sensor_unavailable"],
                )
            if not window.vision_available or not window.vision_quality_ok:
                return self._base_payload(
                    window,
                    PipelineStatus.INSUFFICIENT_DATA,
                    now_monotonic_sec=now_monotonic_sec,
                )
        elif not allow_fallback:
            if (
                window.vision_status == SensorHealthStatus.UNAVAILABLE
                or window.ecg_status == SensorHealthStatus.UNAVAILABLE
            ):
                return self._base_payload(
                    window,
                    PipelineStatus.SENSOR_UNAVAILABLE,
                    now_monotonic_sec=now_monotonic_sec,
                    reasons=window.reasons + ["required_multimodal_sensor_unavailable"],
                )
            if (
                not window.vision_available
                or not window.ecg_available
                or not window.vision_quality_ok
                or not window.ecg_quality_ok
            ):
                return self._base_payload(
                    window,
                    PipelineStatus.INSUFFICIENT_DATA,
                    now_monotonic_sec=now_monotonic_sec,
                )
        else:
            vis_ready = window.vision_available and window.vision_quality_ok
            ecg_ready = window.ecg_available and window.ecg_quality_ok
            if not vis_ready and not ecg_ready:
                both_unavail = (
                    window.vision_status == SensorHealthStatus.UNAVAILABLE
                    and window.ecg_status == SensorHealthStatus.UNAVAILABLE
                )
                return self._base_payload(
                    window,
                    (
                        PipelineStatus.SENSOR_UNAVAILABLE
                        if both_unavail
                        else PipelineStatus.INSUFFICIENT_DATA
                    ),
                    now_monotonic_sec=now_monotonic_sec,
                )

        bundle = self.feature_adapter.build_model_input(
            window,
            expected_features=art.feature_names,
            modality=art.modality,
            is_late_fusion=art.is_late_fusion,
            allow_missing_modality_fallback=allow_fallback,
        )
        if not bundle.valid:
            return self._base_payload(
                window,
                PipelineStatus.INSUFFICIENT_DATA,
                now_monotonic_sec=now_monotonic_sec,
                reasons=bundle.reasons,
            )

        t0 = time.perf_counter()
        try:
            res = self.predictor.predict_model(
                self.model_id,
                bundle.features,
                include_decisions=False,
                allow_missing_modality=allow_fallback,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
        except Exception as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            return self._base_payload(
                window,
                PipelineStatus.INFERENCE_ERROR,
                now_monotonic_sec=now_monotonic_sec,
                features=bundle.features,
                latency_ms=latency_ms,
                reasons=bundle.reasons + [f"inference_error:{exc}"],
            )

        probs = (
            {str(k): float(v) for k, v in res.probabilities[0].items()}
            if res.probabilities is not None
            else None
        )
        pred_payload = {
            "task": res.task,
            "class": int(res.predictions[0]),
            "label": res.predicted_labels[0],
            "probabilities": probs,
            "positive_probability": (
                float(res.positive_scores[0]) if res.positive_scores is not None else None
            ),
            "decision_margin": (
                float(res.decision_scores[0]) if res.decision_scores is not None else None
            ),
            "fusion_details": res.fusion_details,
        }

        vis_used = "vision" in res.available_modalities
        ecg_used = "ecg" in res.available_modalities
        return self._base_payload(
            window,
            PipelineStatus.PREDICTION_READY,
            now_monotonic_sec=now_monotonic_sec,
            prediction=pred_payload,
            features=bundle.features,
            window_ready=True,
            latency_ms=latency_ms,
            vision_avail=vis_used,
            ecg_avail=ecg_used,
            reasons=bundle.reasons,
        )
