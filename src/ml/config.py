"""Configuration loading and leakage-guard validation for Module 5 ML pipelines."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Union

import yaml


@dataclass
class DatasetMLConfig:
    """Dataset source and quality-filtering settings."""

    features_path: str = "data/features/drozy_windows_60s_10s.csv"
    require_quality_ok: bool = True


@dataclass
class FeatureSetsConfig:
    """Modality-specific predictive feature column lists."""

    vision: List[str] = field(default_factory=list)
    ecg: List[str] = field(default_factory=list)


@dataclass
class PreprocessingConfig:
    """Fold-only preprocessing pipeline settings."""

    imputation_strategy: str = "median"
    scaler: str = "standard"
    variance_threshold: float = 0.0
    select_k_best: Optional[int] = None


@dataclass
class TaskConfig:
    """Prediction target and CV protocol configuration."""

    name: str
    target_col: str
    target_scope: str
    task_type: str
    labels: List[int]
    class_names: Dict[int, str] = field(default_factory=dict)
    drop_na_target: bool = True
    primary_cv: str = "loso"
    secondary_cv: str = "grouped_kfold"
    grouped_k_folds: int = 5


@dataclass
class EvaluationConfig:
    """Evaluation metric configuration."""

    zero_division: int = 0
    random_state: int = 42


@dataclass
class MLConfig:
    """Top-level Module 5 ML configuration."""

    dataset: DatasetMLConfig = field(default_factory=DatasetMLConfig)
    feature_sets: FeatureSetsConfig = field(default_factory=FeatureSetsConfig)
    forbidden_columns: List[str] = field(default_factory=list)
    preprocessing: PreprocessingConfig = field(default_factory=PreprocessingConfig)
    tasks: Dict[str, TaskConfig] = field(default_factory=dict)
    evaluation: EvaluationConfig = field(default_factory=EvaluationConfig)


def validate_ml_config(cfg: MLConfig) -> MLConfig:
    """Validate ML config and enforce strict separation of features and forbidden fields."""
    if not cfg.feature_sets.vision and not cfg.feature_sets.ecg:
        raise ValueError("At least one of feature_sets.vision or feature_sets.ecg must be non-empty.")

    all_features = set(cfg.feature_sets.vision) | set(cfg.feature_sets.ecg)
    forbidden = set(cfg.forbidden_columns)
    leak_overlap = sorted(all_features & forbidden)
    if leak_overlap:
        raise ValueError(
            f"Leakage guard violation: forbidden columns appear in feature_sets: {leak_overlap}"
        )

    valid_imputers = {"mean", "median", "most_frequent"}
    if cfg.preprocessing.imputation_strategy not in valid_imputers:
        raise ValueError(
            f"Unsupported imputation_strategy '{cfg.preprocessing.imputation_strategy}'; "
            f"expected one of {sorted(valid_imputers)}."
        )

    valid_scalers = {"standard", "robust", "none"}
    if cfg.preprocessing.scaler not in valid_scalers:
        raise ValueError(
            f"Unsupported scaler '{cfg.preprocessing.scaler}'; "
            f"expected one of {sorted(valid_scalers)}."
        )

    if cfg.preprocessing.select_k_best is not None and cfg.preprocessing.select_k_best < 1:
        raise ValueError("preprocessing.select_k_best must be >= 1 or null.")

    if not cfg.tasks:
        raise ValueError("At least one prediction task must be configured under 'tasks'.")

    for tname, task in cfg.tasks.items():
        if task.target_col not in forbidden:
            raise ValueError(
                f"Task '{tname}' target_col '{task.target_col}' must be listed in forbidden_columns."
            )
        if task.task_type != "regression" and (not task.labels or len(task.labels) < 2):
            raise ValueError(f"Task '{tname}' must specify at least 2 class labels.")
        if task.grouped_k_folds < 2:
            raise ValueError(f"Task '{tname}' grouped_k_folds must be >= 2.")

    return cfg


def load_ml_config(config_path: Union[str, Path] = "configs/ml.yaml") -> MLConfig:
    """Load and validate Module 5 ML configuration from YAML."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"ML configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    ds_raw = raw.get("dataset", {})
    fs_raw = raw.get("feature_sets", {})
    prep_raw = raw.get("preprocessing", {})
    eval_raw = raw.get("evaluation", {})
    tasks_raw = raw.get("tasks", {})

    tasks: Dict[str, TaskConfig] = {}
    for name, tdata in tasks_raw.items():
        class_names = {int(k): str(v) for k, v in (tdata.get("class_names", {}) or {}).items()}
        tasks[name] = TaskConfig(
            name=name,
            target_col=str(tdata["target_col"]),
            target_scope=str(tdata.get("target_scope", "unknown")),
            task_type=str(tdata.get("task_type", "binary_classification")),
            labels=[int(x) for x in tdata.get("labels", [])],
            class_names=class_names,
            drop_na_target=bool(tdata.get("drop_na_target", True)),
            primary_cv=str(tdata.get("primary_cv", "loso")),
            secondary_cv=str(tdata.get("secondary_cv", "grouped_kfold")),
            grouped_k_folds=int(tdata.get("grouped_k_folds", 5)),
        )

    cfg = MLConfig(
        dataset=DatasetMLConfig(
            features_path=str(ds_raw.get("features_path", "data/features/drozy_windows_60s_10s.csv")),
            require_quality_ok=bool(ds_raw.get("require_quality_ok", True)),
        ),
        feature_sets=FeatureSetsConfig(
            vision=[str(c) for c in fs_raw.get("vision", [])],
            ecg=[str(c) for c in fs_raw.get("ecg", [])],
        ),
        forbidden_columns=[str(c) for c in raw.get("forbidden_columns", [])],
        preprocessing=PreprocessingConfig(
            imputation_strategy=str(prep_raw.get("imputation_strategy", "median")),
            scaler=str(prep_raw.get("scaler", "standard")),
            variance_threshold=float(prep_raw.get("variance_threshold", 0.0)),
            select_k_best=(
                int(prep_raw["select_k_best"])
                if prep_raw.get("select_k_best") is not None
                else None
            ),
        ),
        tasks=tasks,
        evaluation=EvaluationConfig(
            zero_division=int(eval_raw.get("zero_division", 0)),
            random_state=int(eval_raw.get("random_state", 42)),
        ),
    )
    return validate_ml_config(cfg)
