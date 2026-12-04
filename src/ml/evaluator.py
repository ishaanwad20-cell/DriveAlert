"""Leakage-safe subject-wise cross-validation evaluator."""

from typing import Callable, List, Optional

import numpy as np
from sklearn.base import BaseEstimator

from src.data.splits import (
    SubjectSplit,
    generate_grouped_kfold_splits,
    generate_loso_splits,
    verify_split_integrity,
)
from src.ml.config import PreprocessingConfig
from src.ml.dataset import PreparedDataset
from src.ml.metrics import (
    AggregateEvaluationResult,
    FoldEvaluationResult,
    TrialEvaluationResult,
    aggregate_trial_level_predictions,
    compute_classification_metrics,
    summarize_per_subject_predictions,
)
from src.ml.preprocessing import build_model_pipeline


def _extract_positive_scores(pipeline: object, X_test: object, labels: List[int]) -> Optional[np.ndarray]:
    """Extract positive-class probability scores for binary tasks when available."""
    if len(labels) != 2:
        return None
    if hasattr(pipeline, "predict_proba"):
        probs = np.asarray(pipeline.predict_proba(X_test), dtype=float)  # type: ignore[attr-defined]
        classes = list(getattr(pipeline, "classes_", labels))
        pos_label = labels[1]
        if pos_label in classes:
            return probs[:, classes.index(pos_label)]
        # Fold training set might lack positive class in degenerate synthetic cases
        return np.zeros(probs.shape[0], dtype=float)
    return None


def evaluate_pipeline_cv(
    dataset: PreparedDataset,
    estimator_factory: Callable[[], BaseEstimator],
    preprocessing_cfg: Optional[PreprocessingConfig] = None,
    cv_strategy: str = "loso",
    n_splits: int = 5,
    stratify_grouped_kfold: bool = False,
    zero_division: int = 0,
) -> AggregateEvaluationResult:
    """Evaluate a fresh preprocessing + estimator pipeline under strict subject-wise CV.

    All imputation, scaling, variance filtering, feature selection, and model fitting
    occur strictly inside each training fold.
    """
    prep_cfg = preprocessing_cfg or PreprocessingConfig()
    strat = cv_strategy.lower().strip()

    if strat == "loso":
        splits: List[SubjectSplit] = generate_loso_splits(dataset.metadata)
    elif strat == "grouped_kfold":
        if stratify_grouped_kfold:
            meta_with_y = dataset.metadata.copy()
            meta_with_y["_target"] = dataset.y.to_numpy()
            splits = generate_grouped_kfold_splits(
                meta_with_y, n_splits=n_splits, stratify_col="_target"
            )
        else:
            splits = generate_grouped_kfold_splits(dataset.metadata, n_splits=n_splits)
    else:
        raise ValueError(f"Unsupported cv_strategy '{cv_strategy}'; expected 'loso' or 'grouped_kfold'.")

    verify_split_integrity(dataset.metadata, splits)

    fold_results: List[FoldEvaluationResult] = []
    oof_true = np.empty(len(dataset.y), dtype=int)
    oof_pred = np.empty(len(dataset.y), dtype=int)
    oof_score = np.full(len(dataset.y), np.nan, dtype=float)
    has_scores = True
    seen_test_mask = np.zeros(len(dataset.y), dtype=bool)

    X_df = dataset.X
    y_arr = dataset.y.to_numpy(dtype=int)

    for sp in splits:
        X_train = X_df.iloc[sp.train_indices]
        y_train = y_arr[sp.train_indices]
        X_test = X_df.iloc[sp.test_indices]
        y_test = y_arr[sp.test_indices]

        pipeline = build_model_pipeline(
            estimator=estimator_factory(),
            preprocessing_cfg=prep_cfg,
            n_features=X_df.shape[1],
        )
        pipeline.fit(X_train, y_train)
        y_pred = np.asarray(pipeline.predict(X_test), dtype=int)
        scores = _extract_positive_scores(pipeline, X_test, dataset.labels)

        oof_true[sp.test_indices] = y_test
        oof_pred[sp.test_indices] = y_pred
        if scores is not None:
            oof_score[sp.test_indices] = scores
        else:
            has_scores = False
        seen_test_mask[sp.test_indices] = True

        m = compute_classification_metrics(
            y_test, y_pred, labels=dataset.labels, zero_division=zero_division
        )
        fold_results.append(
            FoldEvaluationResult(
                fold=sp.fold,
                test_subjects=sp.test_subjects,
                n_train=int(len(sp.train_indices)),
                n_test=int(len(sp.test_indices)),
                y_true=y_test,
                y_pred=y_pred,
                macro_f1=float(m["macro_f1"]),  # type: ignore[arg-type]
                balanced_accuracy=m["balanced_accuracy"],  # type: ignore[arg-type]
                precision_macro=float(m["precision_macro"]),  # type: ignore[arg-type]
                recall_macro=float(m["recall_macro"]),  # type: ignore[arg-type]
                per_class_precision=m["per_class_precision"],  # type: ignore[arg-type]
                per_class_recall=m["per_class_recall"],  # type: ignore[arg-type]
                confusion_matrix=m["confusion_matrix"],  # type: ignore[arg-type]
                labels=list(dataset.labels),
                single_class_test_fold=bool(np.unique(y_test).size < 2),
            )
        )

    if not np.all(seen_test_mask):
        raise RuntimeError("Cross-validation splits did not cover all dataset samples.")

    agg_metrics = compute_classification_metrics(
        oof_true, oof_pred, labels=dataset.labels, zero_division=zero_division
    )
    per_subj_df = summarize_per_subject_predictions(
        subject_ids=dataset.groups,
        y_true=oof_true,
        y_pred=oof_pred,
        labels=dataset.labels,
        zero_division=zero_division,
    )

    fold_f1s = [fr.macro_f1 for fr in fold_results]
    fold_bals = [fr.balanced_accuracy for fr in fold_results if fr.balanced_accuracy is not None]

    subj_accs = per_subj_df["accuracy"].dropna().to_numpy(dtype=float)
    subj_f1s = per_subj_df["macro_f1"].dropna().to_numpy(dtype=float)
    subj_bals = per_subj_df["balanced_accuracy"].dropna().to_numpy(dtype=float)

    trial_eval: Optional[TrialEvaluationResult] = None
    if (
        dataset.target_scope == "trial_level_pre_test"
        and "trial_id" in dataset.metadata.columns
        and len(dataset.labels) == 2
    ):
        trial_eval = aggregate_trial_level_predictions(
            metadata=dataset.metadata,
            y_true=oof_true,
            y_pred=oof_pred,
            y_score=oof_score if has_scores else None,
            labels=dataset.labels,
            zero_division=zero_division,
        )

    return AggregateEvaluationResult(
        task_name=dataset.task_name,
        modality=dataset.modality,
        cv_strategy=strat,
        n_folds=len(splits),
        total_samples=len(dataset.y),
        labels=list(dataset.labels),
        fold_results=fold_results,
        aggregate_macro_f1=float(agg_metrics["macro_f1"]),  # type: ignore[arg-type]
        aggregate_balanced_accuracy=(
            float(agg_metrics["balanced_accuracy"])
            if agg_metrics["balanced_accuracy"] is not None
            else float("nan")
        ),
        aggregate_precision_macro=float(agg_metrics["precision_macro"]),  # type: ignore[arg-type]
        aggregate_recall_macro=float(agg_metrics["recall_macro"]),  # type: ignore[arg-type]
        aggregate_confusion_matrix=agg_metrics["confusion_matrix"],  # type: ignore[arg-type]
        mean_fold_macro_f1=float(np.mean(fold_f1s)),
        std_fold_macro_f1=float(np.std(fold_f1s)),
        mean_fold_balanced_accuracy=float(np.mean(fold_bals)) if fold_bals else float("nan"),
        std_fold_balanced_accuracy=float(np.std(fold_bals)) if fold_bals else float("nan"),
        per_subject_summary=per_subj_df,
        oof_true=oof_true,
        oof_pred=oof_pred,
        oof_score=oof_score if has_scores else None,
        mean_subject_accuracy=float(np.mean(subj_accs)) if subj_accs.size else float("nan"),
        std_subject_accuracy=float(np.std(subj_accs)) if subj_accs.size else float("nan"),
        mean_subject_macro_f1=float(np.mean(subj_f1s)) if subj_f1s.size else float("nan"),
        std_subject_macro_f1=float(np.std(subj_f1s)) if subj_f1s.size else float("nan"),
        mean_subject_balanced_accuracy=float(np.mean(subj_bals)) if subj_bals.size else float("nan"),
        std_subject_balanced_accuracy=float(np.std(subj_bals)) if subj_bals.size else float("nan"),
        trial_evaluation=trial_eval,
    )
