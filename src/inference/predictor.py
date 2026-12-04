"""Public inference interface for DriveAlert Module 5.4 exported models."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np
import pandas as pd

from src.inference.decision import DecisionPolicy, DecisionResult, QualityContext
from src.inference.exceptions import FeatureValidationError, RegistryError
from src.inference.model_loader import LoadedModelArtifact, ModelLoader
from src.inference.schema import (
    FeatureInputType,
    coerce_feature_frame,
    validate_and_align_features,
)


@dataclass
class PredictionResult:
    """Structured inference response supporting single-observation and batch predictions."""

    model_id: str
    model_version: str
    task: str
    modality: str
    n_observations: int
    is_single_observation: bool
    predictions: List[int]
    predicted_labels: List[str]
    probabilities: Optional[List[Dict[int, float]]]
    positive_scores: Optional[List[float]]
    decision_scores: Optional[List[float]]
    available_modalities: List[str]
    missing_modalities: List[str]
    fusion_details: Optional[Dict[str, Any]] = None
    decisions: Optional[List[DecisionResult]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_records(self) -> List[Dict[str, Any]]:
        """Return per-observation JSON-serializable prediction records."""
        records: List[Dict[str, Any]] = []
        for idx in range(self.n_observations):
            rec: Dict[str, Any] = {
                "index": idx,
                "model_id": self.model_id,
                "model_version": self.model_version,
                "task": self.task,
                "modality": self.modality,
                "predicted_class": self.predictions[idx],
                "predicted_label": self.predicted_labels[idx],
                "positive_probability": (
                    self.positive_scores[idx] if self.positive_scores is not None else None
                ),
                "probabilities": (
                    {str(k): v for k, v in self.probabilities[idx].items()}
                    if self.probabilities is not None
                    else None
                ),
                "decision_score": (
                    self.decision_scores[idx] if self.decision_scores is not None else None
                ),
                "available_modalities": list(self.available_modalities),
                "missing_modalities": list(self.missing_modalities),
            }
            if self.decisions is not None:
                rec["decision"] = self.decisions[idx].to_dict()
            records.append(rec)
        return records

    def to_dict(self) -> Dict[str, Any]:
        """Serialize prediction response cleanly (compact dict if single observation)."""
        if self.is_single_observation and self.n_observations == 1:
            record = self.to_records()[0]
            record["metadata"] = dict(self.metadata)
            if self.fusion_details is not None:
                record["fusion_details"] = dict(self.fusion_details)
            return record
        return {
            "model_id": self.model_id,
            "model_version": self.model_version,
            "task": self.task,
            "modality": self.modality,
            "n_observations": self.n_observations,
            "available_modalities": list(self.available_modalities),
            "missing_modalities": list(self.missing_modalities),
            "fusion_details": dict(self.fusion_details) if self.fusion_details is not None else None,
            "predictions": self.to_records(),
            "metadata": dict(self.metadata),
        }


def _positive_proba(pipeline: Any, X_df: pd.DataFrame) -> np.ndarray:
    """Extract positive-class probability vector (label == 1) from fitted pipeline."""
    probs = np.asarray(pipeline.predict_proba(X_df), dtype=float)
    classes = list(getattr(pipeline, "classes_", [0, 1]))
    pos_idx = classes.index(1) if 1 in classes else -1
    return probs[:, pos_idx]


class DriveAlertPredictor:
    """High-level inference interface cleanly separating offline training from runtime prediction."""

    def __init__(
        self,
        models_dir: Union[str, Path] = "models/final",
        *,
        kss_model_id: Optional[str] = None,
        pvt_model_id: Optional[str] = None,
        decision_policy: Optional[DecisionPolicy] = None,
        verify_checksums: bool = True,
    ) -> None:
        self.loader = ModelLoader(models_dir=models_dir, verify_checksums=verify_checksums)
        self.kss_model_id = kss_model_id or self.loader.get_default_model_id("kss_binary")
        self.pvt_model_id = pvt_model_id or self.loader.get_default_model_id("pvt_lapse")
        self.decision_policy = decision_policy or DecisionPolicy()
        self._cache: Dict[str, LoadedModelArtifact] = {}

    def get_model(self, model_id: str) -> LoadedModelArtifact:
        """Load and cache a verified model artifact by registry model ID."""
        if model_id not in self._cache:
            self._cache[model_id] = self.loader.load(model_id)
        return self._cache[model_id]

    def list_available_models(self) -> List[str]:
        """List registered exported model identifiers."""
        return self.loader.list_model_ids()

    def predict_kss(
        self,
        features: FeatureInputType,
        *,
        model_id: Optional[str] = None,
        quality: Optional[Union[QualityContext, Sequence[QualityContext]]] = None,
        include_decisions: bool = False,
    ) -> PredictionResult:
        """Predict trial-level subjective KSS binary drowsiness state from 25 multimodal features."""
        target_id = model_id or self.kss_model_id
        artifact = self.get_model(target_id)
        if artifact.task != "kss_binary":
            raise RegistryError(
                f"Model '{target_id}' serves task '{artifact.task}', expected 'kss_binary'."
            )
        return self.predict_model(
            target_id,
            features,
            quality=quality,
            include_decisions=include_decisions,
            allow_missing_modality=False,
        )

    def predict_pvt_lapse(
        self,
        features: FeatureInputType,
        *,
        model_id: Optional[str] = None,
        quality: Optional[Union[QualityContext, Sequence[QualityContext]]] = None,
        include_decisions: bool = False,
        allow_missing_modality: bool = False,
    ) -> PredictionResult:
        """Predict window-level objective PVT lapse risk using vision-only or late-fusion model."""
        target_id = model_id or self.pvt_model_id
        artifact = self.get_model(target_id)
        if artifact.task != "pvt_lapse":
            raise RegistryError(
                f"Model '{target_id}' serves task '{artifact.task}', expected 'pvt_lapse'."
            )
        return self.predict_model(
            target_id,
            features,
            quality=quality,
            include_decisions=include_decisions,
            allow_missing_modality=allow_missing_modality,
        )

    def _predict_standard(
        self,
        artifact: LoadedModelArtifact,
        features: FeatureInputType,
    ) -> tuple[List[int], Optional[List[Dict[int, float]]], Optional[List[float]], Optional[List[float]], bool]:
        aligned, is_single = validate_and_align_features(
            features,
            artifact.feature_names,
            allow_extra_columns=False,
            reject_non_finite=True,
        )
        est = artifact.estimator
        preds = [int(x) for x in est.predict(aligned)]

        prob_dicts: Optional[List[Dict[int, float]]] = None
        pos_scores: Optional[List[float]] = None
        if artifact.supports_probabilities and hasattr(est, "predict_proba"):
            prob_mat = np.asarray(est.predict_proba(aligned), dtype=float)
            classes = [int(c) for c in getattr(est, "classes_", [0, 1])]
            prob_dicts = [
                {cls: float(prob_mat[r, c_idx]) for c_idx, cls in enumerate(classes)}
                for r in range(prob_mat.shape[0])
            ]
            pos_idx = classes.index(1) if 1 in classes else -1
            pos_scores = [float(prob_mat[r, pos_idx]) for r in range(prob_mat.shape[0])]

        dec_scores: Optional[List[float]] = None
        if artifact.supports_decision_function and hasattr(est, "decision_function"):
            raw_dec = np.asarray(est.decision_function(aligned), dtype=float).ravel()
            dec_scores = [float(x) for x in raw_dec]

        return preds, prob_dicts, pos_scores, dec_scores, is_single

    def _predict_late_fusion(
        self,
        artifact: LoadedModelArtifact,
        features: FeatureInputType,
        *,
        allow_missing_modality: bool,
    ) -> tuple[
        List[int],
        List[Dict[int, float]],
        List[float],
        List[str],
        List[str],
        Dict[str, Any],
        bool,
    ]:
        bundle = artifact.fusion_bundle
        assert bundle is not None
        vis_cols: List[str] = list(bundle["vision_feature_names"])
        ecg_cols: List[str] = list(bundle["ecg_feature_names"])
        all_expected = vis_cols + ecg_cols

        raw_df, is_single = coerce_feature_frame(features)
        present_set = set(raw_df.columns)
        unexpected = [c for c in raw_df.columns if c not in set(all_expected)]
        if unexpected:
            raise FeatureValidationError(
                f"Unexpected feature column(s) rejected ({len(unexpected)}): {unexpected}"
            )

        has_any_vis = any(c in present_set for c in vis_cols)
        has_all_vis = all(c in present_set for c in vis_cols)
        has_any_ecg = any(c in present_set for c in ecg_cols)
        has_all_ecg = all(c in present_set for c in ecg_cols)

        if has_any_vis and not has_all_vis:
            missing_vis = [c for c in vis_cols if c not in present_set]
            raise FeatureValidationError(
                f"Incomplete vision feature subset supplied; missing {missing_vis}."
            )
        if has_any_ecg and not has_all_ecg:
            missing_ecg = [c for c in ecg_cols if c not in present_set]
            raise FeatureValidationError(
                f"Incomplete ECG feature subset supplied; missing {missing_ecg}."
            )

        if not has_all_vis and not has_all_ecg:
            raise FeatureValidationError("Input supplies neither complete vision nor ECG features.")

        if (not has_all_vis or not has_all_ecg) and not allow_missing_modality:
            missing_mods = ([] if has_all_vis else ["vision"]) + ([] if has_all_ecg else ["ecg"])
            raise FeatureValidationError(
                f"Late-fusion model '{artifact.model_id}' requires both modalities unless "
                f"allow_missing_modality=True; missing modalities: {missing_mods}."
            )

        vis_th = float(bundle["vision_threshold"])
        ecg_th = float(bundle["ecg_threshold"])
        strategy = str(bundle["fusion_strategy"])

        p_vis: Optional[np.ndarray] = None
        p_ecg: Optional[np.ndarray] = None
        available: List[str] = []
        missing: List[str] = []

        if has_all_vis:
            x_vis, _ = validate_and_align_features(raw_df[vis_cols], vis_cols)
            p_vis = _positive_proba(bundle["vision_pipeline"], x_vis)
            available.append("vision")
        else:
            missing.append("vision")

        if has_all_ecg:
            x_ecg, _ = validate_and_align_features(raw_df[ecg_cols], ecg_cols)
            p_ecg = _positive_proba(bundle["ecg_pipeline"], x_ecg)
            available.append("ecg")
        else:
            missing.append("ecg")

        if p_vis is not None and p_ecg is not None:
            if strategy != "rule_or":
                raise RegistryError(f"Unsupported serialized fusion strategy '{strategy}'.")
            fused_prob = np.maximum(p_vis, p_ecg)
            preds_arr = ((p_vis >= vis_th) | (p_ecg >= ecg_th)).astype(int)
            degraded = False
        elif p_vis is not None:
            fused_prob = p_vis
            preds_arr = (p_vis >= vis_th).astype(int)
            degraded = True
        else:
            assert p_ecg is not None
            fused_prob = p_ecg
            preds_arr = (p_ecg >= ecg_th).astype(int)
            degraded = True

        preds = [int(x) for x in preds_arr]
        pos_scores = [float(x) for x in fused_prob]
        prob_dicts = [{0: float(1.0 - p), 1: float(p)} for p in pos_scores]
        fusion_details = {
            "fusion_strategy": strategy,
            "vision_threshold": vis_th,
            "ecg_threshold": ecg_th,
            "degraded_unimodal_fallback": degraded,
            "vision_probabilities": [float(x) for x in p_vis] if p_vis is not None else None,
            "ecg_probabilities": [float(x) for x in p_ecg] if p_ecg is not None else None,
        }
        return preds, prob_dicts, pos_scores, available, missing, fusion_details, is_single

    def predict_model(
        self,
        model_id: str,
        features: FeatureInputType,
        *,
        quality: Optional[Union[QualityContext, Sequence[QualityContext]]] = None,
        include_decisions: bool = False,
        allow_missing_modality: bool = False,
    ) -> PredictionResult:
        """Run validated inference using any registered exported model ID."""
        artifact = self.get_model(model_id)

        if artifact.is_late_fusion:
            (
                preds,
                prob_dicts,
                pos_scores,
                available,
                missing,
                fusion_details,
                is_single,
            ) = self._predict_late_fusion(
                artifact, features, allow_missing_modality=allow_missing_modality
            )
            dec_scores = None
        else:
            if allow_missing_modality:
                raise FeatureValidationError(
                    f"Single-pipeline model '{model_id}' does not support missing-modality fallback."
                )
            preds, prob_dicts, pos_scores, dec_scores, is_single = self._predict_standard(
                artifact, features
            )
            available = ["vision", "ecg"] if artifact.modality == "multimodal" else [artifact.modality]
            missing = []
            fusion_details = None

        n_obs = len(preds)
        pred_labels = [artifact.class_mapping.get(p, str(p)) for p in preds]

        decisions: Optional[List[DecisionResult]] = None
        if include_decisions or quality is not None:
            if quality is None:
                q_list: List[Optional[QualityContext]] = [None] * n_obs
            elif isinstance(quality, QualityContext):
                q_list = [quality] * n_obs
            else:
                q_list = list(quality)
                if len(q_list) != n_obs:
                    raise FeatureValidationError(
                        f"Length of quality sequence ({len(q_list)}) must match "
                        f"observation count ({n_obs})."
                    )
            decisions = [
                self.decision_policy.evaluate(
                    predicted_class=preds[i],
                    positive_probability=pos_scores[i] if pos_scores is not None else None,
                    decision_score=dec_scores[i] if dec_scores is not None else None,
                    used_modalities=available,
                    missing_modalities=missing,
                    quality=q_list[i],
                )
                for i in range(n_obs)
            ]

        return PredictionResult(
            model_id=artifact.model_id,
            model_version=artifact.model_version,
            task=artifact.task,
            modality=artifact.modality,
            n_observations=n_obs,
            is_single_observation=is_single,
            predictions=preds,
            predicted_labels=pred_labels,
            probabilities=prob_dicts,
            positive_scores=pos_scores,
            decision_scores=dec_scores,
            available_modalities=available,
            missing_modalities=missing,
            fusion_details=fusion_details,
            decisions=decisions,
            metadata={
                "source_experiment": artifact.metadata.get("source_experiment"),
                "target_col": artifact.metadata.get("target_col"),
                "target_scope": artifact.metadata.get("target_scope"),
                "artifact_sha256": artifact.artifact_sha256,
                "cv_metrics": artifact.metadata.get("cv_metrics"),
                "disclaimer": (
                    "DROZY laboratory evaluation (14 subjects) only; not validated for "
                    "real-world automotive safety."
                ),
            },
        )
