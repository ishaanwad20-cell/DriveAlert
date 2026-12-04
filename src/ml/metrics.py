"""Classification evaluation metrics for per-fold, per-subject, trial-level, and aggregate reporting."""

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)


@dataclass
class FoldEvaluationResult:
    """Metrics and predictions for a single CV fold."""

    fold: int
    test_subjects: List[int]
    n_train: int
    n_test: int
    y_true: np.ndarray
    y_pred: np.ndarray
    macro_f1: float
    balanced_accuracy: Optional[float]
    precision_macro: float
    recall_macro: float
    per_class_precision: Dict[int, float]
    per_class_recall: Dict[int, float]
    confusion_matrix: np.ndarray
    labels: List[int]
    single_class_test_fold: bool


@dataclass
class TrialEvaluationResult:
    """Trial-level aggregated evaluation summary for trial-scoped targets like KSS."""

    n_trials: int
    n_subjects: int
    labels: List[int]
    macro_f1: float
    balanced_accuracy: float
    precision_macro: float
    recall_macro: float
    confusion_matrix: np.ndarray
    trial_predictions: pd.DataFrame


@dataclass
class AggregateEvaluationResult:
    """Pooled out-of-fold, fold-averaged, per-subject, and optional trial-level summary."""

    task_name: str
    modality: str
    cv_strategy: str
    n_folds: int
    total_samples: int
    labels: List[int]
    fold_results: List[FoldEvaluationResult]
    aggregate_macro_f1: float
    aggregate_balanced_accuracy: float
    aggregate_precision_macro: float
    aggregate_recall_macro: float
    aggregate_confusion_matrix: np.ndarray
    mean_fold_macro_f1: float
    std_fold_macro_f1: float
    mean_fold_balanced_accuracy: float
    std_fold_balanced_accuracy: float
    per_subject_summary: pd.DataFrame
    oof_true: Optional[np.ndarray] = None
    oof_pred: Optional[np.ndarray] = None
    oof_score: Optional[np.ndarray] = None
    mean_subject_accuracy: float = float("nan")
    std_subject_accuracy: float = float("nan")
    mean_subject_macro_f1: float = float("nan")
    std_subject_macro_f1: float = float("nan")
    mean_subject_balanced_accuracy: float = float("nan")
    std_subject_balanced_accuracy: float = float("nan")
    trial_evaluation: Optional[TrialEvaluationResult] = None


def _safe_balanced_accuracy(y_true: np.ndarray, y_pred: np.ndarray) -> Optional[float]:
    """Compute balanced accuracy, returning None when y_true contains only one class."""
    if np.unique(y_true).size < 2:
        return None
    return float(balanced_accuracy_score(y_true, y_pred))


def compute_classification_metrics(
    y_true: Sequence[int] | np.ndarray,
    y_pred: Sequence[int] | np.ndarray,
    labels: Sequence[int],
    zero_division: int = 0,
) -> Dict[str, object]:
    """Compute Macro-F1, balanced accuracy, precision, recall, and confusion matrix."""
    yt = np.asarray(y_true, dtype=int)
    yp = np.asarray(y_pred, dtype=int)
    lbls = [int(x) for x in labels]

    present_classes = sorted(set(yt.tolist()) | set(yp.tolist()))
    eval_labels = sorted(set(yt.tolist())) if len(set(yt.tolist())) > 0 else lbls

    macro_f1 = float(f1_score(yt, yp, labels=eval_labels, average="macro", zero_division=zero_division))
    bal_acc = _safe_balanced_accuracy(yt, yp)
    prec_macro = float(
        precision_score(yt, yp, labels=eval_labels, average="macro", zero_division=zero_division)
    )
    rec_macro = float(
        recall_score(yt, yp, labels=eval_labels, average="macro", zero_division=zero_division)
    )

    per_cls_p = precision_score(yt, yp, labels=lbls, average=None, zero_division=zero_division)
    per_cls_r = recall_score(yt, yp, labels=lbls, average=None, zero_division=zero_division)
    cm = confusion_matrix(yt, yp, labels=lbls)

    return {
        "macro_f1": macro_f1,
        "balanced_accuracy": bal_acc,
        "precision_macro": prec_macro,
        "recall_macro": rec_macro,
        "per_class_precision": {lbl: float(val) for lbl, val in zip(lbls, per_cls_p)},
        "per_class_recall": {lbl: float(val) for lbl, val in zip(lbls, per_cls_r)},
        "confusion_matrix": cm,
        "present_classes": present_classes,
    }


def summarize_per_subject_predictions(
    subject_ids: np.ndarray,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    labels: Sequence[int],
    zero_division: int = 0,
) -> pd.DataFrame:
    """Compute per-subject support, accuracy, balanced accuracy, macro-F1, precision, and recall."""
    rows = []
    for subj in sorted(int(s) for s in np.unique(subject_ids)):
        mask = subject_ids == subj
        yt_s = y_true[mask]
        yp_s = y_pred[mask]
        m = compute_classification_metrics(yt_s, yp_s, labels=labels, zero_division=zero_division)
        rows.append(
            {
                "subject_id": subj,
                "n_samples": int(np.sum(mask)),
                "n_unique_true_classes": int(np.unique(yt_s).size),
                "accuracy": float(accuracy_score(yt_s, yp_s)),
                "balanced_accuracy": (
                    m["balanced_accuracy"] if m["balanced_accuracy"] is not None else float("nan")
                ),
                "macro_f1": float(m["macro_f1"]),  # type: ignore[arg-type]
                "precision_macro": float(m["precision_macro"]),  # type: ignore[arg-type]
                "recall_macro": float(m["recall_macro"]),  # type: ignore[arg-type]
            }
        )
    return pd.DataFrame(rows)


def aggregate_trial_level_predictions(
    metadata: pd.DataFrame,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_score: Optional[np.ndarray],
    labels: Sequence[int],
    zero_division: int = 0,
) -> TrialEvaluationResult:
    """Aggregate window-level OOF predictions to one prediction per trial.

    Intended for trial-scoped targets such as KSS where overlapping windows share
    a single pre-trial label and cannot be treated as independent trials.
    """
    if "trial_id" not in metadata.columns or "subject_id" not in metadata.columns:
        raise ValueError("metadata must include 'trial_id' and 'subject_id' for trial aggregation.")

    work = pd.DataFrame(
        {
            "subject_id": metadata["subject_id"].to_numpy(dtype=int),
            "trial_id": metadata["trial_id"].astype(str).to_numpy(),
            "y_true": np.asarray(y_true, dtype=int),
            "y_pred": np.asarray(y_pred, dtype=int),
            "y_score": (
                np.asarray(y_score, dtype=float)
                if y_score is not None
                else np.asarray(y_pred, dtype=float)
            ),
        }
    )

    trial_rows = []
    for tid, grp in work.groupby("trial_id", sort=True):
        unique_y = grp["y_true"].unique()
        if len(unique_y) != 1:
            raise ValueError(
                f"Trial '{tid}' has non-constant target values {unique_y.tolist()}; "
                "cannot perform trial-level aggregation."
            )
        mean_score = float(grp["y_score"].mean())
        vote_frac = float(grp["y_pred"].mean())
        agg_pred = 1 if (mean_score >= 0.5 if y_score is not None else vote_frac >= 0.5) else 0
        trial_rows.append(
            {
                "subject_id": int(grp["subject_id"].iloc[0]),
                "trial_id": str(tid),
                "n_windows": int(len(grp)),
                "y_true": int(unique_y[0]),
                "mean_score": mean_score,
                "positive_window_frac": vote_frac,
                "y_pred": agg_pred,
            }
        )

    trial_df = pd.DataFrame(trial_rows).sort_values(["subject_id", "trial_id"]).reset_index(drop=True)
    m = compute_classification_metrics(
        trial_df["y_true"].to_numpy(dtype=int),
        trial_df["y_pred"].to_numpy(dtype=int),
        labels=labels,
        zero_division=zero_division,
    )

    return TrialEvaluationResult(
        n_trials=len(trial_df),
        n_subjects=int(trial_df["subject_id"].nunique()),
        labels=[int(x) for x in labels],
        macro_f1=float(m["macro_f1"]),  # type: ignore[arg-type]
        balanced_accuracy=(
            float(m["balanced_accuracy"])
            if m["balanced_accuracy"] is not None
            else float("nan")
        ),
        precision_macro=float(m["precision_macro"]),  # type: ignore[arg-type]
        recall_macro=float(m["recall_macro"]),  # type: ignore[arg-type]
        confusion_matrix=m["confusion_matrix"],  # type: ignore[arg-type]
        trial_predictions=trial_df,
    )
