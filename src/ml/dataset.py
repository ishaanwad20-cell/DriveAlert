"""Dataset loading, quality filtering, and strict feature/target separation."""

from dataclasses import dataclass
from pathlib import Path
from typing import List, Union

import numpy as np
import pandas as pd

from src.ml.config import MLConfig, TaskConfig

METADATA_COLUMNS = [
    "subject_id",
    "trial_num",
    "trial_id",
    "window_idx",
    "start_sec",
    "end_sec",
    "quality_ok",
]


@dataclass
class PreparedDataset:
    """Leakage-checked feature matrix, target vector, subject groups, and metadata."""

    X: pd.DataFrame
    y: pd.Series
    groups: np.ndarray
    metadata: pd.DataFrame
    feature_names: List[str]
    task_name: str
    modality: str
    target_col: str
    target_scope: str
    labels: List[int]


def load_feature_table(
    features_path: Union[str, Path] = "data/features/drozy_windows_60s_10s.csv",
    require_quality_ok: bool = True,
) -> pd.DataFrame:
    """Load extracted window features and optionally filter to quality_ok == True rows."""
    path = Path(features_path)
    if not path.exists():
        raise FileNotFoundError(f"Feature table not found: {path}")

    df = pd.read_csv(path)
    if df.empty:
        raise ValueError(f"Feature table is empty: {path}")

    if require_quality_ok:
        if "quality_ok" not in df.columns:
            raise ValueError("Column 'quality_ok' missing from feature table.")
        df = df[df["quality_ok"].astype(bool)].copy()

    return df.reset_index(drop=True)


def resolve_feature_columns(cfg: MLConfig, modality: str = "multimodal") -> List[str]:
    """Return ordered feature column list for 'vision', 'ecg', or 'multimodal'."""
    mod = modality.lower().strip()
    if mod == "vision":
        cols = list(cfg.feature_sets.vision)
    elif mod == "ecg":
        cols = list(cfg.feature_sets.ecg)
    elif mod == "multimodal":
        # Preserve deterministic ordering without duplicates
        seen = set()
        cols = []
        for col in cfg.feature_sets.vision + cfg.feature_sets.ecg:
            if col not in seen:
                cols.append(col)
                seen.add(col)
    else:
        raise ValueError(
            f"Unknown modality '{modality}'; expected 'vision', 'ecg', or 'multimodal'."
        )

    if not cols:
        raise ValueError(f"Resolved feature set for modality '{modality}' is empty.")

    overlap = sorted(set(cols) & set(cfg.forbidden_columns))
    if overlap:
        raise ValueError(f"Forbidden columns leaked into modality '{modality}': {overlap}")

    return cols


def prepare_task_dataset(
    df: pd.DataFrame,
    cfg: MLConfig,
    task_name: str,
    modality: str = "multimodal",
) -> PreparedDataset:
    """Separate predictive features X from targets/IDs and enforce leakage invariants."""
    if task_name not in cfg.tasks:
        raise ValueError(f"Unknown task '{task_name}'; available: {list(cfg.tasks.keys())}")
    task: TaskConfig = cfg.tasks[task_name]

    feature_cols = resolve_feature_columns(cfg, modality=modality)
    required_cols = set(feature_cols) | {task.target_col, "subject_id"}
    missing = sorted(required_cols - set(df.columns))
    if missing:
        raise ValueError(f"Input DataFrame missing required columns: {missing}")

    work = df.copy()
    if cfg.dataset.require_quality_ok and "quality_ok" in work.columns:
        work = work[work["quality_ok"].astype(bool)].copy()

    if task.drop_na_target:
        work = work[work[task.target_col].notna()].copy()

    work = work.reset_index(drop=True)
    if work.empty:
        raise ValueError(f"No valid rows remain for task '{task_name}' after filtering.")

    # Strict guard against any forbidden columns or non-numeric feature columns
    forbidden_in_x = sorted(set(feature_cols) & set(cfg.forbidden_columns))
    if forbidden_in_x:
        raise AssertionError(f"Forbidden columns detected in feature matrix: {forbidden_in_x}")

    X = work[feature_cols].copy()
    non_numeric = [c for c in X.columns if not pd.api.types.is_numeric_dtype(X[c])]
    if non_numeric:
        raise ValueError(f"Feature columns must be numeric, found non-numeric: {non_numeric}")

    if task.task_type == "regression":
        y = work[task.target_col].astype(float)
    else:
        y = work[task.target_col].astype(int)
        unexpected_labels = sorted(set(y.unique()) - set(task.labels))
        if unexpected_labels:
            raise ValueError(
                f"Unexpected target labels {unexpected_labels} in '{task.target_col}'; "
                f"expected subset of {task.labels}."
            )

    groups = work["subject_id"].to_numpy(dtype=int)
    meta_cols = [c for c in METADATA_COLUMNS if c in work.columns]
    metadata = work[meta_cols].copy()

    return PreparedDataset(
        X=X,
        y=y,
        groups=groups,
        metadata=metadata,
        feature_names=feature_cols,
        task_name=task_name,
        modality=modality,
        target_col=task.target_col,
        target_scope=task.target_scope,
        labels=list(task.labels),
    )
