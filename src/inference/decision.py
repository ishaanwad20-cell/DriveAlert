"""Decoupled experimental decision policy mapping model outputs and signal quality to states."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence

import numpy as np


class DecisionState(str, Enum):
    """High-level driver monitoring state produced by the policy layer."""

    ALERT = "ALERT"
    WARNING = "WARNING"
    DROWSY = "DROWSY"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


@dataclass(frozen=True)
class DecisionThresholds:
    """Explicitly configured experimental decision thresholds (not clinically validated).

    All threshold values are provisional experimental defaults aligned with Module 4
    quality gates and standard 0.5 binary probability boundaries.
    """

    # Experimental probability cutoffs for probability-enabled classifiers
    warning_prob_threshold: float = 0.50
    drowsy_prob_threshold: float = 0.70
    min_confidence_margin: float = 0.05

    # Experimental SVM margin cutoffs when probabilities are not predicted
    warning_margin_threshold: float = 0.0
    drowsy_margin_threshold: float = 0.50
    min_decision_margin: float = 0.15

    # Upstream window signal-quality gates (matching configs/data.yaml)
    min_face_present_pct: float = 70.0
    min_valid_rr_count: int = 20
    max_observation_age_sec: float = 15.0

    # Policy for degraded unimodal fallback during late fusion
    allow_degraded_modality_warning: bool = True
    is_experimental: bool = True


@dataclass
class QualityContext:
    """Signal-quality and freshness metadata accompanying one prediction window."""

    face_present_pct: Optional[float] = None
    valid_rr_count: Optional[int] = None
    vision_quality_ok: Optional[bool] = None
    ecg_quality_ok: Optional[bool] = None
    observation_age_sec: Optional[float] = None
    observation_valid: bool = True


@dataclass
class DecisionResult:
    """Output of the decoupled decision policy for one observation window."""

    state: DecisionState
    reasons: List[str] = field(default_factory=list)
    low_confidence: bool = False
    degraded_modality: bool = False
    score_used: Optional[float] = None
    thresholds_experimental: bool = True

    def to_dict(self) -> Dict[str, Any]:
        """Serialize decision outcome cleanly."""
        return {
            "state": self.state.value,
            "reasons": list(self.reasons),
            "low_confidence": self.low_confidence,
            "degraded_modality": self.degraded_modality,
            "score_used": self.score_used,
            "thresholds_experimental": self.thresholds_experimental,
        }


class DecisionPolicy:
    """Translates model predictions and QualityContext into interpretable DecisionState."""

    def __init__(self, thresholds: Optional[DecisionThresholds] = None) -> None:
        self.thresholds = thresholds or DecisionThresholds()

    def evaluate(
        self,
        *,
        predicted_class: int,
        positive_probability: Optional[float] = None,
        decision_score: Optional[float] = None,
        used_modalities: Sequence[str] = ("vision", "ecg"),
        missing_modalities: Sequence[str] = (),
        quality: Optional[QualityContext] = None,
    ) -> DecisionResult:
        """Convert one model prediction and optional quality context into a DecisionResult."""
        th = self.thresholds
        reasons: List[str] = []

        if quality is not None:
            if not quality.observation_valid:
                return DecisionResult(
                    state=DecisionState.INSUFFICIENT_DATA,
                    reasons=["invalid_observation"],
                    thresholds_experimental=th.is_experimental,
                )
            if (
                quality.observation_age_sec is not None
                and quality.observation_age_sec > th.max_observation_age_sec
            ):
                return DecisionResult(
                    state=DecisionState.INSUFFICIENT_DATA,
                    reasons=[
                        f"stale_observation_age_sec={quality.observation_age_sec:.2f}"
                        f">{th.max_observation_age_sec:.2f}"
                    ],
                    thresholds_experimental=th.is_experimental,
                )

        used_set = {m.lower().strip() for m in used_modalities}
        missing_list = [m.lower().strip() for m in missing_modalities]

        if not used_set:
            return DecisionResult(
                state=DecisionState.INSUFFICIENT_DATA,
                reasons=["no_available_modality"],
                degraded_modality=bool(missing_list),
                thresholds_experimental=th.is_experimental,
            )

        degraded = bool(missing_list)
        if degraded:
            if not th.allow_degraded_modality_warning:
                return DecisionResult(
                    state=DecisionState.INSUFFICIENT_DATA,
                    reasons=[f"missing_modality:{','.join(missing_list)}"],
                    degraded_modality=True,
                    thresholds_experimental=th.is_experimental,
                )
            reasons.append(f"degraded_missing_modality:{','.join(missing_list)}")

        # Check quality gates only for the active modalities used to produce the prediction
        if quality is not None:
            if "vision" in used_set:
                if quality.vision_quality_ok is False:
                    return DecisionResult(
                        state=DecisionState.INSUFFICIENT_DATA,
                        reasons=["vision_quality_invalid"],
                        degraded_modality=degraded,
                        thresholds_experimental=th.is_experimental,
                    )
                if (
                    quality.face_present_pct is not None
                    and quality.face_present_pct < th.min_face_present_pct
                ):
                    return DecisionResult(
                        state=DecisionState.INSUFFICIENT_DATA,
                        reasons=[
                            f"insufficient_face_detection:{quality.face_present_pct:.1f}"
                            f"<{th.min_face_present_pct:.1f}"
                        ],
                        degraded_modality=degraded,
                        thresholds_experimental=th.is_experimental,
                    )
            if "ecg" in used_set:
                if quality.ecg_quality_ok is False:
                    return DecisionResult(
                        state=DecisionState.INSUFFICIENT_DATA,
                        reasons=["ecg_quality_invalid"],
                        degraded_modality=degraded,
                        thresholds_experimental=th.is_experimental,
                    )
                if (
                    quality.valid_rr_count is not None
                    and quality.valid_rr_count < th.min_valid_rr_count
                ):
                    return DecisionResult(
                        state=DecisionState.INSUFFICIENT_DATA,
                        reasons=[
                            f"insufficient_valid_rr:{quality.valid_rr_count}"
                            f"<{th.min_valid_rr_count}"
                        ],
                        degraded_modality=degraded,
                        thresholds_experimental=th.is_experimental,
                    )

        # Evaluate probability or decision margin
        if positive_probability is not None:
            if not np.isfinite(positive_probability):
                return DecisionResult(
                    state=DecisionState.INSUFFICIENT_DATA,
                    reasons=["non_finite_probability"],
                    degraded_modality=degraded,
                    thresholds_experimental=th.is_experimental,
                )
            prob = float(positive_probability)
            low_conf = abs(prob - 0.5) < th.min_confidence_margin
            if low_conf:
                reasons.append("low_confidence_near_threshold")
            if prob >= th.drowsy_prob_threshold and int(predicted_class) == 1:
                state = DecisionState.DROWSY
                reasons.append("probability_above_drowsy_threshold")
            elif int(predicted_class) == 1 or prob >= th.warning_prob_threshold or low_conf:
                state = DecisionState.WARNING
                if int(predicted_class) == 1 or prob >= th.warning_prob_threshold:
                    reasons.append("probability_above_warning_threshold")
            elif degraded:
                state = DecisionState.WARNING
            else:
                state = DecisionState.ALERT
                reasons.append("probability_below_warning_threshold")

            return DecisionResult(
                state=state,
                reasons=reasons,
                low_confidence=low_conf,
                degraded_modality=degraded,
                score_used=prob,
                thresholds_experimental=th.is_experimental,
            )

        if decision_score is not None:
            if not np.isfinite(decision_score):
                return DecisionResult(
                    state=DecisionState.INSUFFICIENT_DATA,
                    reasons=["non_finite_decision_score"],
                    degraded_modality=degraded,
                    thresholds_experimental=th.is_experimental,
                )
            margin = float(decision_score)
            low_conf = abs(margin) < th.min_decision_margin
            if low_conf:
                reasons.append("low_margin_near_hyperplane")
            if int(predicted_class) == 1 and margin >= th.drowsy_margin_threshold:
                state = DecisionState.DROWSY
                reasons.append("margin_above_drowsy_threshold")
            elif int(predicted_class) == 1 or margin >= th.warning_margin_threshold or low_conf:
                state = DecisionState.WARNING
                if int(predicted_class) == 1 or margin >= th.warning_margin_threshold:
                    reasons.append("margin_positive_warning")
            elif degraded:
                state = DecisionState.WARNING
            else:
                state = DecisionState.ALERT
                reasons.append("margin_negative_alert")

            return DecisionResult(
                state=state,
                reasons=reasons,
                low_confidence=low_conf,
                degraded_modality=degraded,
                score_used=margin,
                thresholds_experimental=th.is_experimental,
            )

        # Binary prediction fallback without continuous confidence
        if int(predicted_class) == 1:
            state = DecisionState.DROWSY
            reasons.append("positive_binary_prediction")
        elif degraded:
            state = DecisionState.WARNING
        else:
            state = DecisionState.ALERT
            reasons.append("negative_binary_prediction")

        return DecisionResult(
            state=state,
            reasons=reasons,
            low_confidence=False,
            degraded_modality=degraded,
            score_used=None,
            thresholds_experimental=th.is_experimental,
        )
