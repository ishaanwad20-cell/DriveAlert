"""Input validation, freshness, monotonic ordering, and sensor quality gate for Module 7."""

import math
from typing import Any, List, Optional

from src.decision.config import QualityGateConfig
from src.decision.types import QualityAssessment
from src.realtime.types import PipelineStatus, RealtimePredictionOutput


class QualityGate:
    """Validates incoming Module 6 predictions before fusion and temporal filtering."""

    def __init__(self, config: QualityGateConfig) -> None:
        self.config = config

    def assess(
        self,
        output: RealtimePredictionOutput,
        *,
        now_monotonic_sec: Optional[float] = None,
        last_monotonic_sec: Optional[float] = None,
        last_window_id: Optional[str] = None,
        duplicate_eps_sec: float = 1e-6,
    ) -> QualityAssessment:
        """Assess ordering, freshness, sensor availability, and signal quality cleanly."""
        reasons: List[str] = []
        qual = dict(output.quality or {})
        mods = dict(output.modalities or {})
        pred = dict(output.prediction or {})

        vis_health = str(qual.get("camera_status", "UNAVAILABLE"))
        ecg_health = str(qual.get("ecg_status", "UNAVAILABLE"))

        # 1. Monotonic timestamp finiteness, out-of-order, and duplicate detection
        ts_mono = output.monotonic_sec
        if ts_mono is None or not math.isfinite(float(ts_mono)):
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=False,
                ecg_usable=False,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type="INSUFFICIENT_DATA",
                reasons=["non_finite_monotonic_timestamp"],
            )

        t_curr = float(ts_mono)
        if last_monotonic_sec is not None:
            if t_curr < last_monotonic_sec - duplicate_eps_sec:
                return QualityAssessment(
                    accepted=False,
                    stale=False,
                    out_of_order=True,
                    duplicate=False,
                    vision_usable=False,
                    ecg_usable=False,
                    vision_health=vis_health,
                    ecg_health=ecg_health,
                    system_issue_type="INSUFFICIENT_DATA",
                    reasons=[
                        f"out_of_order_timestamp:{t_curr:.3f}<{last_monotonic_sec:.3f}"
                    ],
                )
            same_id = (
                last_window_id is not None
                and output.window_id == last_window_id
                and output.window_id not in ("warmup", "pending")
            )
            if abs(t_curr - last_monotonic_sec) <= duplicate_eps_sec or same_id:
                return QualityAssessment(
                    accepted=False,
                    stale=False,
                    out_of_order=False,
                    duplicate=True,
                    vision_usable=False,
                    ecg_usable=False,
                    vision_health=vis_health,
                    ecg_health=ecg_health,
                    system_issue_type="INSUFFICIENT_DATA",
                    reasons=[f"duplicate_window_ignored:{output.window_id}"],
                )

        # 2. Freshness / staleness check
        if now_monotonic_sec is not None and math.isfinite(float(now_monotonic_sec)):
            age = float(now_monotonic_sec) - t_curr
            if age > self.config.max_prediction_age_sec:
                return QualityAssessment(
                    accepted=False,
                    stale=True,
                    out_of_order=False,
                    duplicate=False,
                    vision_usable=False,
                    ecg_usable=False,
                    vision_health=vis_health,
                    ecg_health=ecg_health,
                    system_issue_type="INSUFFICIENT_DATA",
                    reasons=[
                        f"stale_prediction:{age:.2f}s>{self.config.max_prediction_age_sec:.2f}s"
                    ],
                )

        # 3. Modality usability checks (never fabricate usability from missing fields)
        vis_avail = bool(mods.get("vision_available", False))
        ecg_avail = bool(mods.get("ecg_available", False))

        vis_usable = vis_avail and vis_health in ("GOOD", "DEGRADED")
        if vis_usable and qual.get("vision_quality_ok") is False:
            vis_usable = False
            reasons.append("vision_quality_ok_false")
        if vis_usable and qual.get("face_detection_pct") is not None:
            face_pct = float(qual["face_detection_pct"])
            if not math.isfinite(face_pct) or face_pct < self.config.min_face_detection_pct:
                vis_usable = False
                reasons.append(
                    f"poor_face_coverage:{face_pct:.1f}%<{self.config.min_face_detection_pct:.1f}%"
                )

        ecg_usable = ecg_avail and ecg_health in ("GOOD", "DEGRADED")
        if ecg_usable and qual.get("ecg_quality_ok") is False:
            ecg_usable = False
            reasons.append("ecg_quality_ok_false")
        if ecg_usable and qual.get("ecg_flatline") is True:
            ecg_usable = False
            reasons.append("ecg_flatline_detected")
        if ecg_usable and qual.get("valid_rr_count") is not None:
            rr_cnt = int(qual["valid_rr_count"])
            if rr_cnt < self.config.min_valid_rr_count:
                ecg_usable = False
                reasons.append(
                    f"insufficient_valid_rr:{rr_cnt}<{self.config.min_valid_rr_count}"
                )
        if ecg_usable and qual.get("ecg_coverage_pct") is not None:
            cov = float(qual["ecg_coverage_pct"])
            if not math.isfinite(cov) or cov < self.config.min_ecg_coverage_pct:
                ecg_usable = False
                reasons.append(
                    f"low_ecg_coverage:{cov:.1f}%<{self.config.min_ecg_coverage_pct:.1f}%"
                )
        if (
            ecg_usable
            and qual.get("valid_rr_count") is not None
            and qual.get("rejected_rr_count") is not None
        ):
            v_rr = int(qual["valid_rr_count"])
            r_rr = int(qual["rejected_rr_count"])
            tot_rr = v_rr + r_rr
            if tot_rr > 0 and (r_rr / tot_rr) > self.config.max_ecg_rejected_rr_ratio:
                ecg_usable = False
                reasons.append(
                    f"high_ecg_artifact_ratio:{r_rr}/{tot_rr}>{self.config.max_ecg_rejected_rr_ratio:.2f}"
                )

        # 4. Upstream Module 6 pipeline status check
        if output.status == PipelineStatus.SENSOR_UNAVAILABLE:
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=vis_usable,
                ecg_usable=ecg_usable,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type="SENSOR_UNAVAILABLE",
                reasons=list(output.reasons or ["upstream_sensor_unavailable"]) + reasons,
            )

        if output.status != PipelineStatus.PREDICTION_READY:
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=vis_usable,
                ecg_usable=ecg_usable,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type="INSUFFICIENT_DATA",
                reasons=list(output.reasons or [f"pipeline_status:{output.status.value}"]) + reasons,
            )

        # 5. Validate non-empty finite model output and features
        if self.config.require_valid_features and output.features:
            bad_feats = [
                k for k, v in output.features.items() if v is None or not math.isfinite(float(v))
            ]
            if bad_feats:
                return QualityAssessment(
                    accepted=False,
                    stale=False,
                    out_of_order=False,
                    duplicate=False,
                    vision_usable=False,
                    ecg_usable=False,
                    vision_health=vis_health,
                    ecg_health=ecg_health,
                    system_issue_type="INSUFFICIENT_DATA",
                    reasons=[f"non_finite_features:{bad_feats[:5]}"],
                )

        pos_prob: Optional[Any] = pred.get("positive_probability")
        dec_margin: Optional[Any] = pred.get("decision_margin")
        has_prob = pos_prob is not None and math.isfinite(float(pos_prob))
        has_margin = dec_margin is not None and math.isfinite(float(dec_margin))
        if not (has_prob or has_margin):
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=vis_usable,
                ecg_usable=ecg_usable,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type="INSUFFICIENT_DATA",
                reasons=["missing_prediction_score_and_margin"],
            )

        # 6. Check whether usable modalities satisfy the active model requirements
        model_mod = str(mods.get("model_modality", "multimodal"))
        is_late = bool(mods.get("is_late_fusion", False))

        if not vis_usable and not ecg_usable:
            both_unavail = vis_health == "UNAVAILABLE" and ecg_health == "UNAVAILABLE"
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=False,
                ecg_usable=False,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type="SENSOR_UNAVAILABLE" if both_unavail else "INSUFFICIENT_DATA",
                reasons=reasons or ["no_usable_modality"],
            )

        if model_mod == "vision" and not vis_usable:
            issue = "SENSOR_UNAVAILABLE" if vis_health == "UNAVAILABLE" else "INSUFFICIENT_DATA"
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=False,
                ecg_usable=ecg_usable,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type=issue,
                reasons=reasons or ["vision_required_for_vision_model"],
            )

        if model_mod == "multimodal" and not is_late and not (vis_usable and ecg_usable):
            any_unavail = vis_health == "UNAVAILABLE" or ecg_health == "UNAVAILABLE"
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=vis_usable,
                ecg_usable=ecg_usable,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type="SENSOR_UNAVAILABLE" if any_unavail else "INSUFFICIENT_DATA",
                reasons=reasons or ["early_fusion_requires_both_usable_modalities"],
            )

        if is_late and (not vis_usable or not ecg_usable) and not self.config.allow_limited_single_modality:
            return QualityAssessment(
                accepted=False,
                stale=False,
                out_of_order=False,
                duplicate=False,
                vision_usable=vis_usable,
                ecg_usable=ecg_usable,
                vision_health=vis_health,
                ecg_health=ecg_health,
                system_issue_type="SENSOR_UNAVAILABLE",
                reasons=reasons + ["single_modality_fallback_disabled"],
            )

        return QualityAssessment(
            accepted=True,
            stale=False,
            out_of_order=False,
            duplicate=False,
            vision_usable=vis_usable,
            ecg_usable=ecg_usable,
            vision_health=vis_health,
            ecg_health=ecg_health,
            system_issue_type=None,
            reasons=reasons,
        )
