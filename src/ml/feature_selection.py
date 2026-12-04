"""Nested-CV feature selection and L1-regularized Logistic Regression with fold audit logs."""

from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score

from src.data.splits import (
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
class FoldFeatureSelectionRecord:
    """Recorded hyperparameter choice and selected feature names for one outer fold."""

    fold: int
    test_subjects: List[int]
    best_params: Dict[str, Any]
    selected_features: List[str]


@dataclass
class FeatureSelectionEvaluationResult:
    """Combined CV metrics and per-fold selected-feature provenance."""

    evaluation: AggregateEvaluationResult
    method: str
    fold_selections: List[FoldFeatureSelectionRecord]
    feature_selection_counts: Dict[str, int]


def _extract_selected_names_from_pipeline(
    pipeline: object,
    original_feature_names: Sequence[str],
    method: str,
) -> List[str]:
    """Trace feature masks through VarianceThreshold / SelectKBest / L1 coefficients."""
    names = np.asarray(list(original_feature_names), dtype=object)
    named_steps = getattr(pipeline, "named_steps", {})

    if "variance" in named_steps:
        mask = named_steps["variance"].get_support()
        names = names[mask]

    if "selector" in named_steps:
        mask = named_steps["selector"].get_support()
        names = names[mask]

    if method == "logistic_l1" and "estimator" in named_steps:
        est = named_steps["estimator"]
        coefs = np.asarray(est.coef_, dtype=float)
        nonzero = np.any(np.abs(coefs) > 1e-6, axis=0)
        names = names[nonzero]

    return [str(x) for x in names.tolist()]


def _build_fs_estimator(method: str, c_val: float, random_state: int) -> LogisticRegression:
    if method == "select_k_best":
        return LogisticRegression(
            C=c_val,
            max_iter=1000,
            class_weight="balanced",
            random_state=random_state,
        )
    if method == "logistic_l1":
        return LogisticRegression(
            C=c_val,
            l1_ratio=1.0,
            solver="liblinear",
            max_iter=2000,
            class_weight="balanced",
            random_state=random_state,
        )
    raise ValueError(f"Unsupported feature selection method '{method}'.")


def evaluate_feature_selection_cv(
    dataset: PreparedDataset,
    method: str = "select_k_best",
    preprocessing_cfg: Optional[PreprocessingConfig] = None,
    k_grid: Sequence[int] = (5, 8, 12, 16, 25),
    c_grid: Sequence[float] = (0.05, 0.1, 0.5, 1.0, 5.0),
    cv_strategy: str = "loso",
    n_splits: int = 5,
    inner_nested_folds: int = 5,
    random_state: int = 42,
    zero_division: int = 0,
) -> FeatureSelectionEvaluationResult:
    """Evaluate SelectKBest or L1 Logistic Regression using nested GroupKFold tuning."""
    base_prep = preprocessing_cfg or PreprocessingConfig()
    strat = cv_strategy.lower().strip()
    if strat == "loso":
        splits = generate_loso_splits(dataset.metadata)
    elif strat == "grouped_kfold":
        splits = generate_grouped_kfold_splits(dataset.metadata, n_splits=n_splits)
    else:
        raise ValueError(f"Unsupported cv_strategy '{cv_strategy}'")

    verify_split_integrity(dataset.metadata, splits)

    X_df = dataset.X
    y_arr = dataset.y.to_numpy(dtype=int)
    n_total_features = X_df.shape[1]

    oof_true = np.empty(len(y_arr), dtype=int)
    oof_pred = np.empty(len(y_arr), dtype=int)
    oof_score = np.full(len(y_arr), np.nan, dtype=float)
    has_scores = len(dataset.labels) == 2

    fold_results: List[FoldEvaluationResult] = []
    fold_records: List[FoldFeatureSelectionRecord] = []
    counts: Counter = Counter()

    effective_k_grid = sorted({min(k, n_total_features) for k in k_grid if k >= 1})
    if method != "select_k_best":
        effective_k_grid = [n_total_features]

    for sp in splits:
        X_tr, X_te = X_df.iloc[sp.train_indices], X_df.iloc[sp.test_indices]
        y_tr, y_te = y_arr[sp.train_indices], y_arr[sp.test_indices]
        meta_tr = dataset.metadata.iloc[sp.train_indices].reset_index(drop=True)

        # Nested grouped CV strictly inside outer training fold
        n_inner = min(inner_nested_folds, int(meta_tr["subject_id"].nunique()))
        best_score = -1.0
        best_k = effective_k_grid[-1]
        best_c = 1.0

        if n_inner >= 2:
            inner_splits = generate_grouped_kfold_splits(meta_tr, n_splits=n_inner)
            verify_split_integrity(meta_tr, inner_splits)

            for k_val in effective_k_grid:
                for c_val in c_grid:
                    inner_prep = PreprocessingConfig(
                        imputation_strategy=base_prep.imputation_strategy,
                        scaler=base_prep.scaler,
                        variance_threshold=base_prep.variance_threshold,
                        select_k_best=k_val if method == "select_k_best" else None,
                    )
                    inner_true = np.empty(len(y_tr), dtype=int)
                    inner_pred = np.empty(len(y_tr), dtype=int)
                    for isp in inner_splits:
                        pipe = build_model_pipeline(
                            _build_fs_estimator(method, c_val, random_state),
                            inner_prep,
                            n_features=n_total_features,
                        )
                        pipe.fit(X_tr.iloc[isp.train_indices], y_tr[isp.train_indices])
                        inner_true[isp.test_indices] = y_tr[isp.test_indices]
                        inner_pred[isp.test_indices] = np.asarray(
                            pipe.predict(X_tr.iloc[isp.test_indices]), dtype=int
                        )
                    f1 = float(f1_score(inner_true, inner_pred, average="macro", zero_division=0))
                    if f1 > best_score:
                        best_score = f1
                        best_k = k_val
                        best_c = float(c_val)

        outer_prep = PreprocessingConfig(
            imputation_strategy=base_prep.imputation_strategy,
            scaler=base_prep.scaler,
            variance_threshold=base_prep.variance_threshold,
            select_k_best=best_k if method == "select_k_best" else None,
        )
        outer_pipe = build_model_pipeline(
            _build_fs_estimator(method, best_c, random_state),
            outer_prep,
            n_features=n_total_features,
        )
        outer_pipe.fit(X_tr, y_tr)
        y_pred = np.asarray(outer_pipe.predict(X_te), dtype=int)
        scores = _extract_positive_scores(outer_pipe, X_te, dataset.labels)

        selected_names = _extract_selected_names_from_pipeline(
            outer_pipe, dataset.feature_names, method=method
        )
        counts.update(selected_names)
        fold_records.append(
            FoldFeatureSelectionRecord(
                fold=sp.fold,
                test_subjects=sp.test_subjects,
                best_params={"C": best_c, **({"k": best_k} if method == "select_k_best" else {})},
                selected_features=selected_names,
            )
        )

        oof_true[sp.test_indices] = y_te
        oof_pred[sp.test_indices] = y_pred
        if scores is not None:
            oof_score[sp.test_indices] = scores
        else:
            has_scores = False

        m = compute_classification_metrics(
            y_te, y_pred, labels=dataset.labels, zero_division=zero_division
        )
        fold_results.append(
            FoldEvaluationResult(
                fold=sp.fold,
                test_subjects=sp.test_subjects,
                n_train=int(len(sp.train_indices)),
                n_test=int(len(sp.test_indices)),
                y_true=y_te,
                y_pred=y_pred,
                macro_f1=float(m["macro_f1"]),  # type: ignore[arg-type]
                balanced_accuracy=m["balanced_accuracy"],  # type: ignore[arg-type]
                precision_macro=float(m["precision_macro"]),  # type: ignore[arg-type]
                recall_macro=float(m["recall_macro"]),  # type: ignore[arg-type]
                per_class_precision=m["per_class_precision"],  # type: ignore[arg-type]
                per_class_recall=m["per_class_recall"],  # type: ignore[arg-type]
                confusion_matrix=m["confusion_matrix"],  # type: ignore[arg-type]
                labels=list(dataset.labels),
                single_class_test_fold=bool(np.unique(y_te).size < 2),
            )
        )

    agg = compute_classification_metrics(
        oof_true, oof_pred, labels=dataset.labels, zero_division=zero_division
    )
    per_subj_df = summarize_per_subject_predictions(
        dataset.groups, oof_true, oof_pred, labels=dataset.labels, zero_division=zero_division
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

    evaluation = AggregateEvaluationResult(
        task_name=dataset.task_name,
        modality=f"{dataset.modality}_{method}",
        cv_strategy=strat,
        n_folds=len(splits),
        total_samples=len(y_arr),
        labels=list(dataset.labels),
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
        oof_score=oof_score if has_scores else None,
        mean_subject_accuracy=float(np.mean(subj_accs)) if subj_accs.size else float("nan"),
        std_subject_accuracy=float(np.std(subj_accs)) if subj_accs.size else float("nan"),
        mean_subject_macro_f1=float(np.mean(subj_f1s)) if subj_f1s.size else float("nan"),
        std_subject_macro_f1=float(np.std(subj_f1s)) if subj_f1s.size else float("nan"),
        mean_subject_balanced_accuracy=float(np.mean(subj_bals)) if subj_bals.size else float("nan"),
        std_subject_balanced_accuracy=float(np.std(subj_bals)) if subj_bals.size else float("nan"),
        trial_evaluation=trial_eval,
    )

    sorted_counts = dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    return FeatureSelectionEvaluationResult(
        evaluation=evaluation,
        method=method,
        fold_selections=fold_records,
        feature_selection_counts=sorted_counts,
    )
