"""Late-fusion evaluation combining independent calibrated vision and ECG models."""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from sklearn.base import BaseEstimator
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import f1_score

from src.data.splits import (
    SubjectSplit,
    generate_grouped_kfold_splits,
    generate_loso_splits,
    verify_split_integrity,
)
from src.ml.config import PreprocessingConfig
from src.ml.dataset import PreparedDataset
from src.ml.evaluator import _extract_positive_scores
from src.ml.metrics import (
    AggregateEvaluationResult,
    FoldEvaluationResult,
    TrialEvaluationResult,
    aggregate_trial_level_predictions,
    compute_classification_metrics,
    summarize_per_subject_predictions,
)
from src.ml.preprocessing import build_model_pipeline


@dataclass
class LateFusionEvaluationResult:
    """Extended evaluation output including learned fold weights for late fusion."""

    evaluation: AggregateEvaluationResult
    fusion_strategy: str
    fold_vision_weights: List[float]


def _wrap_calibrated(
    estimator: BaseEstimator,
    calibration_method: str = "sigmoid",
    calibration_cv: int = 3,
) -> BaseEstimator:
    """Wrap estimator in CalibratedClassifierCV unless it is already calibrated."""
    if isinstance(estimator, CalibratedClassifierCV):
        return estimator
    return CalibratedClassifierCV(
        estimator=estimator,
        method=calibration_method,
        cv=calibration_cv,
        ensemble=False,
    )


def _fuse_probabilities(
    p_vis: np.ndarray,
    p_ecg: np.ndarray,
    strategy: str,
    vision_weight: float = 0.5,
) -> Tuple[np.ndarray, np.ndarray]:
    """Combine calibrated positive-class probabilities into (fused_score, fused_pred)."""
    strat = strategy.lower().strip()
    if strat in ("weighted_equal", "weighted_nested_cv"):
        score = vision_weight * p_vis + (1.0 - vision_weight) * p_ecg
        pred = (score >= 0.5).astype(int)
        return score, pred

    if strat == "rule_max_confidence":
        conf_vis = np.abs(p_vis - 0.5)
        conf_ecg = np.abs(p_ecg - 0.5)
        choose_vis = conf_vis >= conf_ecg
        score = np.where(choose_vis, p_vis, p_ecg)
        pred = (score >= 0.5).astype(int)
        return score, pred

    if strat == "rule_or":
        score = np.maximum(p_vis, p_ecg)
        pred = ((p_vis >= 0.5) | (p_ecg >= 0.5)).astype(int)
        return score, pred

    raise ValueError(
        f"Unsupported late-fusion strategy '{strategy}'; expected one of "
        "['weighted_equal', 'weighted_nested_cv', 'rule_max_confidence', 'rule_or']."
    )


def _tune_vision_weight_nested(
    X_vis_train,
    X_ecg_train,
    y_train: np.ndarray,
    meta_train,
    vision_factory: Callable[[], BaseEstimator],
    ecg_factory: Callable[[], BaseEstimator],
    prep_cfg: PreprocessingConfig,
    labels: List[int],
    inner_folds: int,
    calibrate_estimators: bool,
    calibration_method: str,
) -> float:
    """Learn optimal vision fusion weight w in [0, 1] strictly inside outer training fold."""
    unique_subjs = int(meta_train["subject_id"].nunique())
    n_inner = min(inner_folds, unique_subjs)
    if n_inner < 2:
        return 0.5

    inner_splits = generate_grouped_kfold_splits(meta_train.reset_index(drop=True), n_splits=n_inner)
    verify_split_integrity(meta_train.reset_index(drop=True), inner_splits)

    oof_vis = np.zeros(len(y_train), dtype=float)
    oof_ecg = np.zeros(len(y_train), dtype=float)
    seen = np.zeros(len(y_train), dtype=bool)

    for isp in inner_splits:
        xv_tr, xv_va = X_vis_train.iloc[isp.train_indices], X_vis_train.iloc[isp.test_indices]
        xe_tr, xe_va = X_ecg_train.iloc[isp.train_indices], X_ecg_train.iloc[isp.test_indices]
        yi_tr = y_train[isp.train_indices]

        est_v = vision_factory()
        est_e = ecg_factory()
        if calibrate_estimators:
            est_v = _wrap_calibrated(est_v, calibration_method=calibration_method, calibration_cv=3)
            est_e = _wrap_calibrated(est_e, calibration_method=calibration_method, calibration_cv=3)

        pipe_v = build_model_pipeline(est_v, prep_cfg, n_features=X_vis_train.shape[1])
        pipe_e = build_model_pipeline(est_e, prep_cfg, n_features=X_ecg_train.shape[1])
        pipe_v.fit(xv_tr, yi_tr)
        pipe_e.fit(xe_tr, yi_tr)

        pv = _extract_positive_scores(pipe_v, xv_va, labels)
        pe = _extract_positive_scores(pipe_e, xe_va, labels)
        if pv is None or pe is None:
            return 0.5
        oof_vis[isp.test_indices] = pv
        oof_ecg[isp.test_indices] = pe
        seen[isp.test_indices] = True

    if not np.all(seen):
        return 0.5

    best_w = 0.5
    best_f1 = -1.0
    for w in np.linspace(0.0, 1.0, 11):
        pred = ((w * oof_vis + (1.0 - w) * oof_ecg) >= 0.5).astype(int)
        score_f1 = float(f1_score(y_train, pred, average="macro", zero_division=0))
        if score_f1 > best_f1 or (abs(score_f1 - best_f1) < 1e-9 and abs(w - 0.5) < abs(best_w - 0.5)):
            best_f1 = score_f1
            best_w = float(round(w, 2))
    return best_w


def evaluate_late_fusion_cv(
    vision_ds: PreparedDataset,
    ecg_ds: PreparedDataset,
    vision_estimator_factory: Callable[[], BaseEstimator],
    ecg_estimator_factory: Callable[[], BaseEstimator],
    preprocessing_cfg: Optional[PreprocessingConfig] = None,
    fusion_strategy: str = "weighted_equal",
    cv_strategy: str = "loso",
    n_splits: int = 5,
    inner_nested_folds: int = 5,
    calibrate_estimators: bool = True,
    calibration_method: str = "sigmoid",
    zero_division: int = 0,
) -> LateFusionEvaluationResult:
    """Train independent vision and ECG models per fold and evaluate late probability fusion."""
    if len(vision_ds.y) != len(ecg_ds.y) or not np.array_equal(vision_ds.y.to_numpy(), ecg_ds.y.to_numpy()):
        raise ValueError("Vision and ECG datasets must contain identical aligned rows and targets.")
    if not np.array_equal(vision_ds.groups, ecg_ds.groups):
        raise ValueError("Vision and ECG datasets must have identical subject group ordering.")
    if len(vision_ds.labels) != 2:
        raise ValueError("Late probability fusion currently supports binary classification tasks only.")

    prep_cfg = preprocessing_cfg or PreprocessingConfig()
    strat = cv_strategy.lower().strip()
    if strat == "loso":
        splits: List[SubjectSplit] = generate_loso_splits(vision_ds.metadata)
    elif strat == "grouped_kfold":
        splits = generate_grouped_kfold_splits(vision_ds.metadata, n_splits=n_splits)
    else:
        raise ValueError(f"Unsupported cv_strategy '{cv_strategy}'")

    verify_split_integrity(vision_ds.metadata, splits)

    y_arr = vision_ds.y.to_numpy(dtype=int)
    oof_true = np.empty(len(y_arr), dtype=int)
    oof_pred = np.empty(len(y_arr), dtype=int)
    oof_score = np.empty(len(y_arr), dtype=float)
    seen = np.zeros(len(y_arr), dtype=bool)

    fold_results: List[FoldEvaluationResult] = []
    fold_weights: List[float] = []

    for sp in splits:
        xv_tr, xv_te = vision_ds.X.iloc[sp.train_indices], vision_ds.X.iloc[sp.test_indices]
        xe_tr, xe_te = ecg_ds.X.iloc[sp.train_indices], ecg_ds.X.iloc[sp.test_indices]
        y_tr, y_te = y_arr[sp.train_indices], y_arr[sp.test_indices]

        w_vis = 0.5
        if fusion_strategy.lower().strip() == "weighted_nested_cv":
            w_vis = _tune_vision_weight_nested(
                xv_tr,
                xe_tr,
                y_tr,
                vision_ds.metadata.iloc[sp.train_indices],
                vision_estimator_factory,
                ecg_estimator_factory,
                prep_cfg,
                vision_ds.labels,
                inner_folds=inner_nested_folds,
                calibrate_estimators=calibrate_estimators,
                calibration_method=calibration_method,
            )
        fold_weights.append(w_vis)

        est_v = vision_estimator_factory()
        est_e = ecg_estimator_factory()
        if calibrate_estimators:
            est_v = _wrap_calibrated(est_v, calibration_method=calibration_method, calibration_cv=3)
            est_e = _wrap_calibrated(est_e, calibration_method=calibration_method, calibration_cv=3)

        pipe_v = build_model_pipeline(est_v, prep_cfg, n_features=vision_ds.X.shape[1])
        pipe_e = build_model_pipeline(est_e, prep_cfg, n_features=ecg_ds.X.shape[1])
        pipe_v.fit(xv_tr, y_tr)
        pipe_e.fit(xe_tr, y_tr)

        p_vis = _extract_positive_scores(pipe_v, xv_te, vision_ds.labels)
        p_ecg = _extract_positive_scores(pipe_e, xe_te, vision_ds.labels)
        if p_vis is None or p_ecg is None:
            raise RuntimeError("Calibrated late fusion requires probability predictions from both modalities.")

        fused_score, fused_pred = _fuse_probabilities(
            p_vis, p_ecg, strategy=fusion_strategy, vision_weight=w_vis
        )

        oof_true[sp.test_indices] = y_te
        oof_pred[sp.test_indices] = fused_pred
        oof_score[sp.test_indices] = fused_score
        seen[sp.test_indices] = True

        m = compute_classification_metrics(
            y_te, fused_pred, labels=vision_ds.labels, zero_division=zero_division
        )
        fold_results.append(
            FoldEvaluationResult(
                fold=sp.fold,
                test_subjects=sp.test_subjects,
                n_train=int(len(sp.train_indices)),
                n_test=int(len(sp.test_indices)),
                y_true=y_te,
                y_pred=fused_pred,
                macro_f1=float(m["macro_f1"]),  # type: ignore[arg-type]
                balanced_accuracy=m["balanced_accuracy"],  # type: ignore[arg-type]
                precision_macro=float(m["precision_macro"]),  # type: ignore[arg-type]
                recall_macro=float(m["recall_macro"]),  # type: ignore[arg-type]
                per_class_precision=m["per_class_precision"],  # type: ignore[arg-type]
                per_class_recall=m["per_class_recall"],  # type: ignore[arg-type]
                confusion_matrix=m["confusion_matrix"],  # type: ignore[arg-type]
                labels=list(vision_ds.labels),
                single_class_test_fold=bool(np.unique(y_te).size < 2),
            )
        )

    if not np.all(seen):
        raise RuntimeError("CV splits did not cover all samples.")

    agg = compute_classification_metrics(oof_true, oof_pred, labels=vision_ds.labels, zero_division=zero_division)
    per_subj_df = summarize_per_subject_predictions(
        vision_ds.groups, oof_true, oof_pred, labels=vision_ds.labels, zero_division=zero_division
    )
    fold_f1s = [fr.macro_f1 for fr in fold_results]
    fold_bals = [fr.balanced_accuracy for fr in fold_results if fr.balanced_accuracy is not None]
    subj_accs = per_subj_df["accuracy"].dropna().to_numpy(dtype=float)
    subj_f1s = per_subj_df["macro_f1"].dropna().to_numpy(dtype=float)
    subj_bals = per_subj_df["balanced_accuracy"].dropna().to_numpy(dtype=float)

    trial_eval: Optional[TrialEvaluationResult] = None
    if vision_ds.target_scope == "trial_level_pre_test" and "trial_id" in vision_ds.metadata.columns:
        trial_eval = aggregate_trial_level_predictions(
            metadata=vision_ds.metadata,
            y_true=oof_true,
            y_pred=oof_pred,
            y_score=oof_score,
            labels=vision_ds.labels,
            zero_division=zero_division,
        )

    evaluation = AggregateEvaluationResult(
        task_name=vision_ds.task_name,
        modality=f"late_fusion_{fusion_strategy}",
        cv_strategy=strat,
        n_folds=len(splits),
        total_samples=len(y_arr),
        labels=list(vision_ds.labels),
        fold_results=fold_results,
        aggregate_macro_f1=float(agg["macro_f1"]),  # type: ignore[arg-type]
        aggregate_balanced_accuracy=(
            float(agg["balanced_accuracy"]) if agg["balanced_accuracy"] is not None else float("nan")
        ),
        aggregate_precision_macro=float(agg["precision_macro"]),  # type: ignore[arg-type]
        aggregate_recall_macro=float(agg["recall_macro"]),  # type: ignore[arg-type]
        aggregate_confusion_matrix=agg["confusion_matrix"],  # type: ignore[arg-type]
        mean_fold_macro_f1=float(np.mean(fold_f1s)),
        std_fold_macro_f1=float(np.std(fold_f1s)),
        mean_fold_balanced_accuracy=float(np.mean(fold_bals)) if fold_bals else float("nan"),
        std_fold_balanced_accuracy=float(np.std(fold_bals)) if fold_bals else float("nan"),
        per_subject_summary=per_subj_df,
        oof_true=oof_true,
        oof_pred=oof_pred,
        oof_score=oof_score,
        mean_subject_accuracy=float(np.mean(subj_accs)) if subj_accs.size else float("nan"),
        std_subject_accuracy=float(np.std(subj_accs)) if subj_accs.size else float("nan"),
        mean_subject_macro_f1=float(np.mean(subj_f1s)) if subj_f1s.size else float("nan"),
        std_subject_macro_f1=float(np.std(subj_f1s)) if subj_f1s.size else float("nan"),
        mean_subject_balanced_accuracy=float(np.mean(subj_bals)) if subj_bals.size else float("nan"),
        std_subject_balanced_accuracy=float(np.std(subj_bals)) if subj_bals.size else float("nan"),
        trial_evaluation=trial_eval,
    )

    return LateFusionEvaluationResult(
        evaluation=evaluation,
        fusion_strategy=fusion_strategy,
        fold_vision_weights=fold_weights,
    )
