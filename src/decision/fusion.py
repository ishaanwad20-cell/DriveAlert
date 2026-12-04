"""Explainable multimodal evidence fusion preserving task and margin/probability distinction."""

from typing import Any, Dict, List, Optional

from src.decision.config import FusionConfig
from src.decision.types import FusedEvidence, QualityAssessment
from src.realtime.types import RealtimePredictionOutput


class EvidenceFusion:
    """Combines usable modality outputs with quality weighting and clear explanations."""

    def __init__(self, config: FusionConfig) -> None:
        self.config = config

    def _quality_weight(self, health: str) -> float:
        if health == "GOOD":
            return 1.0
        if health == "DEGRADED":
            return float(self.config.degraded_modality_weight)
        return 0.0

    def fuse(
        self,
        output: RealtimePredictionOutput,
        quality: QualityAssessment,
    ) -> FusedEvidence:
        """Synthesize FusedEvidence from validated Module 6 output without fabricating metrics."""
        pred = dict(output.prediction or {})
        mods = dict(output.modalities or {})
        task = str(pred.get("task", "unknown"))
        model_id = str(output.model_id)
        model_mod = str(mods.get("model_modality", "multimodal"))
        is_late = bool(mods.get("is_late_fusion", False))

        unavailable: List[str] = []
        degraded: List[str] = []
        if not quality.vision_usable:
            unavailable.append("vision")
        elif quality.vision_health == "DEGRADED":
            degraded.append("vision")

        if not quality.ecg_usable:
            unavailable.append("ecg")
        elif quality.ecg_health == "DEGRADED":
            degraded.append("ecg")

        if not quality.accepted:
            reason_txt = ", ".join(quality.reasons) if quality.reasons else "insufficient_quality"
            return FusedEvidence(
                task=task,
                model_id=model_id,
                evidence_available=False,
                evidence_kind="none",
                fused_probability=None,
                fused_margin=None,
                contributing_modalities=[],
                unavailable_modalities=unavailable or ["vision", "ecg"],
                degraded_modalities=degraded,
                modality_agreement="unavailable",
                explanation=f"Evidence rejected by quality gate ({reason_txt}).",
                per_modality_scores={},
            )

        # Case 1: Late-fusion model exposing branch probabilities (vision and/or ECG)
        fusion_details = pred.get("fusion_details") or {}
        vis_probs = fusion_details.get("vision_probabilities") if isinstance(fusion_details, dict) else None
        ecg_probs = fusion_details.get("ecg_probabilities") if isinstance(fusion_details, dict) else None

        if is_late:
            p_vis: Optional[float] = (
                float(vis_probs[0]) if (quality.vision_usable and vis_probs) else None
            )
            p_ecg: Optional[float] = (
                float(ecg_probs[0]) if (quality.ecg_usable and ecg_probs) else None
            )
            contributing: List[str] = []
            per_mod: Dict[str, Any] = {}

            if p_vis is not None:
                contributing.append("vision")
                per_mod["vision_probability"] = round(p_vis, 4)
            if p_ecg is not None:
                contributing.append("ecg")
                per_mod["ecg_probability"] = round(p_ecg, 4)

            if p_vis is not None and p_ecg is not None:
                w_v = self.config.vision_late_fusion_weight * self._quality_weight(quality.vision_health)
                w_e = self.config.ecg_late_fusion_weight * self._quality_weight(quality.ecg_health)
                denom = max(1e-9, w_v + w_e)
                fused_p = (w_v * p_vis + w_e * p_ecg) / denom

                vis_pos = p_vis >= 0.5
                ecg_pos = p_ecg >= 0.5
                if vis_pos and ecg_pos:
                    agreement = "concordant_positive"
                    fused_p = min(1.0, fused_p + self.config.concordance_boost)
                    expl = (
                        f"{task} ({model_id}): vision (p={p_vis:.3f}) and ECG (p={p_ecg:.3f}) "
                        f"both exceed 0.50; quality-weighted score={fused_p:.3f}."
                    )
                elif not vis_pos and not ecg_pos:
                    agreement = "concordant_negative"
                    expl = (
                        f"{task} ({model_id}): vision (p={p_vis:.3f}) and ECG (p={p_ecg:.3f}) "
                        f"agree below 0.50; quality-weighted score={fused_p:.3f}."
                    )
                else:
                    agreement = "divergent"
                    high_mod = "vision" if vis_pos else "ECG"
                    low_mod = "ECG" if vis_pos else "vision"
                    expl = (
                        f"{task} ({model_id}): modality divergence — {high_mod} elevated while "
                        f"{low_mod} remains nominal (p_vis={p_vis:.3f}, p_ecg={p_ecg:.3f}); "
                        f"weighted score={fused_p:.3f}."
                    )
                return FusedEvidence(
                    task=task,
                    model_id=model_id,
                    evidence_available=True,
                    evidence_kind="calibrated_probability",
                    fused_probability=float(fused_p),
                    fused_margin=None,
                    contributing_modalities=contributing,
                    unavailable_modalities=unavailable,
                    degraded_modalities=degraded,
                    modality_agreement=agreement,
                    explanation=expl,
                    per_modality_scores=per_mod,
                )

            # Single-modality late fusion fallback
            fallback_p = p_vis if p_vis is not None else p_ecg
            if fallback_p is None and pred.get("positive_probability") is not None:
                fallback_p = float(pred["positive_probability"])
                contributing = (["vision"] if quality.vision_usable else []) + (
                    ["ecg"] if quality.ecg_usable else []
                )
            active_name = "+".join(contributing) or "unknown"
            missing_name = "+".join(unavailable) or "none"
            return FusedEvidence(
                task=task,
                model_id=model_id,
                evidence_available=fallback_p is not None,
                evidence_kind="calibrated_probability" if fallback_p is not None else "none",
                fused_probability=float(fallback_p) if fallback_p is not None else None,
                fused_margin=None,
                contributing_modalities=contributing,
                unavailable_modalities=unavailable,
                degraded_modalities=degraded,
                modality_agreement="single_modality_only",
                explanation=(
                    f"{task} ({model_id}) running on {active_name}-only evidence "
                    f"(p={fallback_p:.3f}); missing modality: {missing_name}."
                    if fallback_p is not None
                    else "No modality probability available."
                ),
                per_modality_scores=per_mod,
            )

        # Case 2: Vision-only model (e.g. pvt_vision_logreg)
        if model_mod == "vision":
            p_val = pred.get("positive_probability")
            margin_val = pred.get("decision_margin")
            prob = float(p_val) if p_val is not None else None
            margin = float(margin_val) if margin_val is not None else None
            missing_txt = " (ECG not used/unavailable)" if not quality.ecg_usable else ""
            return FusedEvidence(
                task=task,
                model_id=model_id,
                evidence_available=True,
                evidence_kind="calibrated_probability" if prob is not None else "uncalibrated_decision_margin",
                fused_probability=prob,
                fused_margin=margin if prob is None else None,
                contributing_modalities=["vision"],
                unavailable_modalities=["ecg"] if not quality.ecg_usable else [],
                degraded_modalities=degraded,
                modality_agreement="single_modality_only",
                explanation=(
                    f"Vision-only {task} proxy ({model_id}): p={prob:.3f}{missing_txt}."
                    if prob is not None
                    else f"Vision-only {task} proxy ({model_id}): margin={margin:+.3f}{missing_txt}."
                ),
                per_modality_scores={"vision_probability": round(prob, 4)} if prob is not None else {},
            )

        # Case 3: Early-fusion multimodal model (kss_multimodal_calibrated, kss_multimodal_rf, kss_multimodal_rbf_svc)
        p_val = pred.get("positive_probability")
        m_val = pred.get("decision_margin")
        if p_val is not None:
            prob = float(p_val)
            deg_note = f" [degraded: {','.join(degraded)}]" if degraded else ""
            return FusedEvidence(
                task=task,
                model_id=model_id,
                evidence_available=True,
                evidence_kind="calibrated_probability",
                fused_probability=prob,
                fused_margin=None,
                contributing_modalities=["vision", "ecg"],
                unavailable_modalities=[],
                degraded_modalities=degraded,
                modality_agreement="single_model",
                explanation=(
                    f"Early-fusion {task} ({model_id}, trial-level subjective proxy): "
                    f"calibrated p={prob:.3f} across vision+ECG{deg_note}."
                ),
                per_modality_scores={"multimodal_probability": round(prob, 4)},
            )

        margin = float(m_val)
        deg_note = f" [degraded: {','.join(degraded)}]" if degraded else ""
        return FusedEvidence(
            task=task,
            model_id=model_id,
            evidence_available=True,
            evidence_kind="uncalibrated_decision_margin",
            fused_probability=None,
            fused_margin=margin,
            contributing_modalities=["vision", "ecg"],
            unavailable_modalities=[],
            degraded_modalities=degraded,
            modality_agreement="single_model",
            explanation=(
                f"Early-fusion {task} ({model_id}, uncalibrated RBF-SVC margin): "
                f"margin={margin:+.3f} across vision+ECG (no probability fabricated){deg_note}."
            ),
            per_modality_scores={"multimodal_decision_margin": round(margin, 4)},
        )
