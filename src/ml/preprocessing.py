"""Fold-only preprocessing and sklearn Pipeline builders preventing data leakage."""

from typing import List, Optional, Tuple

from sklearn.base import BaseEstimator, clone
from sklearn.feature_selection import SelectKBest, VarianceThreshold, f_classif
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler, StandardScaler

from src.ml.config import PreprocessingConfig


def build_preprocessing_pipeline(
    cfg: Optional[PreprocessingConfig] = None,
    n_features: Optional[int] = None,
) -> Pipeline:
    """Create an unfitted sklearn preprocessing Pipeline (imputation, scaling, optional selection).

    All stateful transformers are fit exclusively on training-fold data when used inside CV.
    """
    p_cfg = cfg or PreprocessingConfig()
    steps: List[Tuple[str, object]] = [
        ("imputer", SimpleImputer(strategy=p_cfg.imputation_strategy)),
    ]

    if p_cfg.variance_threshold >= 0.0:
        steps.append(("variance", VarianceThreshold(threshold=p_cfg.variance_threshold)))

    if p_cfg.scaler == "standard":
        steps.append(("scaler", StandardScaler()))
    elif p_cfg.scaler == "robust":
        steps.append(("scaler", RobustScaler()))
    elif p_cfg.scaler == "none":
        pass
    else:
        raise ValueError(f"Unsupported scaler '{p_cfg.scaler}'")

    if p_cfg.select_k_best is not None:
        k = p_cfg.select_k_best
        if n_features is not None:
            k = min(k, n_features)
        steps.append(("selector", SelectKBest(score_func=f_classif, k=k)))

    return Pipeline(steps=steps)


def build_model_pipeline(
    estimator: BaseEstimator,
    preprocessing_cfg: Optional[PreprocessingConfig] = None,
    n_features: Optional[int] = None,
) -> Pipeline:
    """Wrap fold-only preprocessing and a fresh cloned estimator into one sklearn Pipeline."""
    prep = build_preprocessing_pipeline(preprocessing_cfg, n_features=n_features)
    steps = list(prep.steps) + [("estimator", clone(estimator))]
    return Pipeline(steps=steps)
