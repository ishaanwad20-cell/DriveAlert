"""Subject-wise cross-validation splitters preventing subject and window overlap leakage."""

from dataclasses import dataclass
from typing import List, Optional

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold


@dataclass
class SubjectSplit:
    """Train/test index split grouped strictly by subject_id."""

    fold: int
    train_subjects: List[int]
    test_subjects: List[int]
    train_indices: np.ndarray
    test_indices: np.ndarray


def _validate_dataframe_columns(df: pd.DataFrame, required: List[str]) -> None:
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise ValueError(f"DataFrame is missing required columns for splitting: {missing}")
    if df.empty:
        raise ValueError("Cannot generate splits on an empty DataFrame.")


def generate_loso_splits(df: pd.DataFrame) -> List[SubjectSplit]:
    """Generate Leave-One-Subject-Out (LOSO) splits across all unique subject_ids."""
    _validate_dataframe_columns(df, ["subject_id"])
    subjects = sorted(int(s) for s in df["subject_id"].unique())
    if len(subjects) < 2:
        raise ValueError("LOSO splitting requires at least 2 unique subjects.")

    subj_series = df["subject_id"].to_numpy(dtype=int)
    splits: List[SubjectSplit] = []
    for fold_idx, test_subj in enumerate(subjects):
        test_mask = subj_series == test_subj
        train_mask = ~test_mask
        train_subjs = [s for s in subjects if s != test_subj]
        splits.append(
            SubjectSplit(
                fold=fold_idx,
                train_subjects=train_subjs,
                test_subjects=[test_subj],
                train_indices=np.where(train_mask)[0],
                test_indices=np.where(test_mask)[0],
            )
        )
    return splits


def generate_grouped_kfold_splits(
    df: pd.DataFrame,
    n_splits: int = 5,
    stratify_col: Optional[str] = None,
) -> List[SubjectSplit]:
    """Generate subject-grouped k-fold splits (optionally stratified on a non-null target)."""
    required = ["subject_id"] + ([stratify_col] if stratify_col else [])
    _validate_dataframe_columns(df, required)

    groups = df["subject_id"].to_numpy(dtype=int)
    unique_subjects = np.unique(groups)
    if n_splits < 2 or n_splits > len(unique_subjects):
        raise ValueError(
            f"n_splits ({n_splits}) must be in [2, {len(unique_subjects)}]."
        )

    indices = np.arange(len(df))
    if stratify_col is not None:
        y_raw = df[stratify_col]
        valid_mask = y_raw.notna().to_numpy()
        if not np.all(valid_mask):
            raise ValueError(
                f"Stratification column '{stratify_col}' contains NaN values; "
                "filter rows first or omit stratify_col."
            )
        y = y_raw.to_numpy(dtype=int)
        splitter = StratifiedGroupKFold(n_splits=n_splits)
        iterator = splitter.split(indices, y, groups)
    else:
        splitter = GroupKFold(n_splits=n_splits)
        iterator = splitter.split(indices, groups=groups)

    splits: List[SubjectSplit] = []
    for fold_idx, (train_idx, test_idx) in enumerate(iterator):
        train_subjs = sorted(int(s) for s in np.unique(groups[train_idx]))
        test_subjs = sorted(int(s) for s in np.unique(groups[test_idx]))
        splits.append(
            SubjectSplit(
                fold=fold_idx,
                train_subjects=train_subjs,
                test_subjects=test_subjs,
                train_indices=train_idx,
                test_indices=test_idx,
            )
        )
    return splits


def verify_split_integrity(df: pd.DataFrame, splits: List[SubjectSplit]) -> None:
    """Assert zero subject, trial, and row overlap between train and test in all folds."""
    _validate_dataframe_columns(df, ["subject_id"])
    has_trial = "trial_id" in df.columns

    for sp in splits:
        if set(sp.train_subjects) & set(sp.test_subjects):
            raise AssertionError(
                f"Subject leakage detected in fold {sp.fold}: "
                f"{set(sp.train_subjects) & set(sp.test_subjects)}"
            )
        if set(sp.train_indices.tolist()) & set(sp.test_indices.tolist()):
            raise AssertionError(f"Row index overlap detected in fold {sp.fold}")

        train_subjs = set(df.iloc[sp.train_indices]["subject_id"].astype(int).tolist())
        test_subjs = set(df.iloc[sp.test_indices]["subject_id"].astype(int).tolist())
        if train_subjs & test_subjs:
            raise AssertionError(f"Actual DataFrame subject leakage in fold {sp.fold}: {train_subjs & test_subjs}")

        if has_trial:
            train_trials = set(df.iloc[sp.train_indices]["trial_id"].tolist())
            test_trials = set(df.iloc[sp.test_indices]["trial_id"].tolist())
            if train_trials & test_trials:
                raise AssertionError(f"Trial leakage in fold {sp.fold}: {train_trials & test_trials}")
