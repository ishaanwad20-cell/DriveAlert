"""Baseline and calibrated estimator factories for Module 5.2 and 5.3 experiments."""

from typing import Any, Dict, Optional

from sklearn.base import BaseEstimator
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import Lasso, LogisticRegression, Ridge
from sklearn.model_selection import StratifiedKFold
from sklearn.svm import SVC, SVR


def build_estimator(
    model_type: str,
    params: Optional[Dict[str, Any]] = None,
) -> BaseEstimator:
    """Instantiate a fresh unfitted sklearn classification or regression estimator."""
    mtype = model_type.lower().strip()
    kwargs = dict(params or {})

    # Classification estimators
    if mtype == "dummy":
        return DummyClassifier(**kwargs)
    if mtype == "logistic_regression":
        return LogisticRegression(**kwargs)
    if mtype == "logistic_l1":
        kwargs.setdefault("l1_ratio", 1.0)
        kwargs.setdefault("solver", "liblinear")
        kwargs.setdefault("max_iter", 2000)
        return LogisticRegression(**kwargs)
    if mtype == "rbf_svc":
        cal_method = str(kwargs.pop("calibration_method", "sigmoid"))
        cal_cv = int(kwargs.pop("calibration_cv", 5))
        cal_seed = int(kwargs.pop("calibration_seed", kwargs.get("random_state", 42) or 42))
        # Backward-compat cleanup if legacy YAML specifies probability=true
        kwargs.pop("probability", None)
        kwargs.setdefault("kernel", "rbf")
        base_svc = SVC(**kwargs)
        splitter = StratifiedKFold(n_splits=cal_cv, shuffle=True, random_state=cal_seed)
        return CalibratedClassifierCV(
            estimator=base_svc,
            method=cal_method,
            cv=splitter,
            ensemble=True,
        )
    if mtype == "random_forest":
        return RandomForestClassifier(**kwargs)

    # Regression estimators
    if mtype == "dummy_regressor":
        return DummyRegressor(**kwargs)
    if mtype == "ridge":
        return Ridge(**kwargs)
    if mtype == "lasso":
        return Lasso(**kwargs)
    if mtype == "svr_rbf":
        kwargs.setdefault("kernel", "rbf")
        return SVR(**kwargs)
    if mtype == "rf_regressor":
        return RandomForestRegressor(**kwargs)

    raise ValueError(
        f"Unsupported model_type '{model_type}'; expected classification "
        "['dummy', 'logistic_regression', 'logistic_l1', 'rbf_svc', 'random_forest'] "
        "or regression ['dummy_regressor', 'ridge', 'lasso', 'svr_rbf', 'rf_regressor']."
    )
