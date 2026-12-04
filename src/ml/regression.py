"""Leakage-safe regression evaluation (MAE, RMSE, R2) for continuous PVT targets."""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from src.data.splits import (
    generate_grouped_kfold_splits,
    generate_loso_splits,
    verify_split_integrity,
)
from src.ml.config import PreprocessingConfig
from src.ml.dataset import PreparedDataset
from src.ml.preprocessing import build_model_pipeline


@dataclass
class RegressionAggregateResult:
    """Pooled out-of-fold and per-subject regression evaluation metrics."""

    task_name: str
    modality: str
    cv_strategy: str
    n_folds: int
    total_samples: int
    oof_mae: float
    oof_rmse: float
    oof_r2: float
    mean_subject_mae: float
    std_subject_mae: float
    mean_subject_rmse: float
    std_subject_rmse: float
    mean_subject_r2: float
    std_subject_r2: float
    per_subject_summary: pd.DataFrame
    oof_true: np.ndarray
    oof_pred: np.ndarray


def compute_regression_metrics(
    y_true: Sequence[float] | np.ndarray,
    y_pred: Sequence[float] | np.ndarray,
) -> Dict[str, float]:
    """Compute MAE, RMSE, and R2 (returning NaN for R2 if target variance is zero)."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    mae = float(mean_absolute_error(yt, yp))
    rmse = float(root_mean_squared_error(yt, yp))
    r2 = float(r2_score(yt, yp)) if float(np.var(yt)) > 1e-12 else float("nan")
    return {"mae": mae, "rmse": rmse, "r2": r2}


def evaluate_regression_cv(
    dataset: PreparedDataset,
    estimator_factory: Callable[[], BaseEstimator],
    preprocessing_cfg: Optional[PreprocessingConfig] = None,
    cv_strategy: str = "loso",
    n_splits: int = 5,
    alpha_candidates: Optional[Sequence[float]] = None,
    estimator_from_alpha: Optional[Callable[[float], BaseEstimator]] = None,
    inner_nested_folds: int = 5,
) -> RegressionAggregateResult:
    """Evaluate a regression pipeline under strict subject-wise CV with optional nested alpha tuning."""
    prep_cfg = preprocessing_cfg or PreprocessingConfig()
    strat = cv_strategy.lower().strip()
    if strat == "loso":
        splits = generate_loso_splits(dataset.metadata)
    elif strat == "grouped_kfold":
        splits = generate_grouped_kfold_splits(dataset.metadata, n_splits=n_splits)
    else:
        raise ValueError(f"Unsupported cv_strategy '{cv_strategy}'")

    verify_split_integrity(dataset.metadata, splits)

    X_df = dataset.X
    y_arr = dataset.y.to_numpy(dtype=float)
    oof_true = np.empty(len(y_arr), dtype=float)
    oof_pred = np.empty(len(y_arr), dtype=float)
    seen = np.zeros(len(y_arr), dtype=bool)

    for sp in splits:
        X_tr, X_te = X_df.iloc[sp.train_indices], X_df.iloc[sp.test_indices]
        y_tr, y_te = y_arr[sp.train_indices], y_arr[sp.test_indices]

        est = estimator_factory()
        if alpha_candidates and estimator_from_alpha is not None:
            meta_tr = dataset.metadata.iloc[sp.train_indices].reset_index(drop=True)
            n_inner = min(inner_nested_folds, int(meta_tr["subject_id"].nunique()))
            if n_inner >= 2:
                inner_splits = generate_grouped_kfold_splits(meta_tr, n_splits=n_inner)
                best_rmse = float("inf")
                best_alpha = float(alpha_candidates[0])
                for alpha in alpha_candidates:
                    in_true = np.empty(len(y_tr), dtype=float)
                    in_pred = np.empty(len(y_tr), dtype=float)
                    for isp in inner_splits:
                        ipipe = build_model_pipeline(
                            estimator_from_alpha(float(alpha)), prep_cfg, n_features=X_df.shape[1]
                        )
                        ipipe.fit(X_tr.iloc[isp.train_indices], y_tr[isp.train_indices])
                        in_true[isp.test_indices] = y_tr[isp.test_indices]
                        in_pred[isp.test_indices] = np.asarray(
                            ipipe.predict(X_tr.iloc[isp.test_indices]), dtype=float
                        )
                    rmse = float(root_mean_squared_error(in_true, in_pred))
                    if rmse < best_rmse:
                        best_rmse = rmse
                        best_alpha = float(alpha)
                est = estimator_from_alpha(best_alpha)

        pipe = build_model_pipeline(est, prep_cfg, n_features=X_df.shape[1])
        pipe.fit(X_tr, y_tr)
        y_pred = np.asarray(pipe.predict(X_te), dtype=float)

        oof_true[sp.test_indices] = y_te
        oof_pred[sp.test_indices] = y_pred
        seen[sp.test_indices] = True

    if not np.all(seen):
        raise RuntimeError("CV splits did not cover all regression samples.")

    agg = compute_regression_metrics(oof_true, oof_pred)

    subj_rows = []
    for subj in sorted(int(s) for s in np.unique(dataset.groups)):
        mask = dataset.groups == subj
        sm = compute_regression_metrics(oof_true[mask], oof_pred[mask])
        subj_rows.append(
            {
                "subject_id": subj,
                "n_samples": int(np.sum(mask)),
                "mae": sm["mae"],
                "rmse": sm["rmse"],
                "r2": sm["r2"],
            }
        )
    subj_df = pd.DataFrame(subj_rows)

    maes = subj_df["mae"].dropna().to_numpy(dtype=float)
    rmses = subj_df["rmse"].dropna().to_numpy(dtype=float)
    r2s = subj_df["r2"].dropna().to_numpy(dtype=float)

    return RegressionAggregateResult(
        task_name=dataset.task_name,
        modality=dataset.modality,
        cv_strategy=strat,
        n_folds=len(splits),
        total_samples=len(y_arr),
        oof_mae=agg["mae"],
        oof_rmse=agg["rmse"],
        oof_r2=agg["r2"],
        mean_subject_mae=float(np.mean(maes)) if maes.size else float("nan"),
        std_subject_mae=float(np.std(maes)) if maes.size else float("nan"),
        mean_subject_rmse=float(np.mean(rmses)) if rmses.size else float("nan"),
        std_subject_rmse=float(np.std(rmses)) if rmses.size else float("nan"),
        mean_subject_r2=float(np.mean(r2s)) if r2s.size else float("nan"),
        std_subject_r2=float(np.std(r2s)) if r2s.size else float("nan"),
        per_subject_summary=subj_df,
        oof_true=oof_true,
        oof_pred=oof_pred,
    )
