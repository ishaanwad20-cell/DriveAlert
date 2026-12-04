"""Adapts SynchronizedWindow features into strictly ordered Module 5.4 model inputs."""

from dataclasses import dataclass
from typing import Dict, List, Optional

from src.inference.exceptions import FeatureValidationError
from src.inference.schema import validate_and_align_features
from src.ml.config import MLConfig, load_ml_config
from src.realtime.types import SynchronizedWindow


@dataclass
class AdaptedFeatureBundle:
    """Validated ordered feature dictionary ready for DriveAlertPredictor."""

    features: Dict[str, float]
    valid: bool
    missing_modalities: List[str]
    reasons: List[str]


class FeatureAdapter:
    """Validates feature names, units, finiteness, and exact ordering via Module 5.4 schema."""

    def __init__(self, ml_cfg: Optional[MLConfig] = None) -> None:
        self.ml_cfg = ml_cfg or load_ml_config("configs/ml.yaml")
        self.vision_features = list(self.ml_cfg.feature_sets.vision)
        self.ecg_features = list(self.ml_cfg.feature_sets.ecg)
        self.multimodal_features = self.vision_features + self.ecg_features

    def build_model_input(
        self,
        window: SynchronizedWindow,
        *,
        expected_features: List[str],
        modality: str,
        is_late_fusion: bool = False,
        allow_missing_modality_fallback: bool = False,
    ) -> AdaptedFeatureBundle:
        """Assemble & validate an ordered feature dictionary from a SynchronizedWindow."""
        reasons = list(window.reasons)
        missing_modalities: List[str] = []

        if not window.vision_available or window.vision_features is None:
            missing_modalities.append("vision")
        if not window.ecg_available or window.ecg_features is None:
            missing_modalities.append("ecg")

        if modality == "vision":
            if window.vision_features is None:
                return AdaptedFeatureBundle(
                    features={},
                    valid=False,
                    missing_modalities=missing_modalities,
                    reasons=reasons + ["missing_vision_features"],
                )
            raw = dict(window.vision_features)
            required = list(self.vision_features)
        elif is_late_fusion and allow_missing_modality_fallback:
            raw = {}
            required = []
            if window.vision_features is not None and window.vision_quality_ok:
                raw.update(window.vision_features)
                required.extend(self.vision_features)
            elif "vision" not in missing_modalities:
                missing_modalities.append("vision")

            if window.ecg_features is not None and window.ecg_quality_ok:
                raw.update(window.ecg_features)
                required.extend(self.ecg_features)
            elif "ecg" not in missing_modalities:
                missing_modalities.append("ecg")

            if not required:
                return AdaptedFeatureBundle(
                    features={},
                    valid=False,
                    missing_modalities=missing_modalities,
                    reasons=reasons + ["no_valid_modality_for_late_fusion"],
                )
        else:
            if window.vision_features is None or window.ecg_features is None:
                return AdaptedFeatureBundle(
                    features={},
                    valid=False,
                    missing_modalities=missing_modalities,
                    reasons=reasons + [f"missing_modalities:{','.join(missing_modalities)}"],
                )
            raw = {**window.vision_features, **window.ecg_features}
            required = list(expected_features)

        try:
            aligned_df, _ = validate_and_align_features(
                raw,
                required,
                allow_extra_columns=False,
                reject_non_finite=True,
            )
        except FeatureValidationError as exc:
            return AdaptedFeatureBundle(
                features={},
                valid=False,
                missing_modalities=missing_modalities,
                reasons=reasons + [f"feature_schema_validation_failed:{exc}"],
            )

        ordered = {col: float(aligned_df.iloc[0][col]) for col in aligned_df.columns}
        return AdaptedFeatureBundle(
            features=ordered,
            valid=True,
            missing_modalities=missing_modalities,
            reasons=reasons,
        )
