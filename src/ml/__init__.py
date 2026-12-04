"""DriveAlert Module 5: Leakage-safe ML pipeline, fusion, normalization, selection, regression."""

from src.ml.config import (
    DatasetMLConfig,
    EvaluationConfig,
    FeatureSetsConfig,
    MLConfig,
    PreprocessingConfig,
    TaskConfig,
    load_ml_config,
)
from src.ml.dataset import (
    PreparedDataset,
    load_feature_table,
    prepare_task_dataset,
    resolve_feature_columns,
)
from src.ml.evaluator import evaluate_pipeline_cv
from src.ml.feature_selection import (
    FeatureSelectionEvaluationResult,
    FoldFeatureSelectionRecord,
    evaluate_feature_selection_cv,
)
from src.ml.fusion import LateFusionEvaluationResult, evaluate_late_fusion_cv
from src.ml.metrics import (
    AggregateEvaluationResult,
    FoldEvaluationResult,
    TrialEvaluationResult,
    aggregate_trial_level_predictions,
    compute_classification_metrics,
)
from src.ml.models import build_estimator
from src.ml.normalization import CalibrationComparisonDatasets, prepare_baseline_relative_datasets
from src.ml.preprocessing import build_model_pipeline, build_preprocessing_pipeline
from src.ml.regression import (
    RegressionAggregateResult,
    compute_regression_metrics,
    evaluate_regression_cv,
)
from src.ml.runner import ExperimentSpec, ExperimentSuiteConfig, load_experiment_suite_config, run_baseline_suite

__all__ = [
    "AggregateEvaluationResult",
    "CalibrationComparisonDatasets",
    "DatasetMLConfig",
    "EvaluationConfig",
    "ExperimentSpec",
    "ExperimentSuiteConfig",
    "FeatureSelectionEvaluationResult",
    "FeatureSetsConfig",
    "FoldEvaluationResult",
    "FoldFeatureSelectionRecord",
    "LateFusionEvaluationResult",
    "MLConfig",
    "PreparedDataset",
    "PreprocessingConfig",
    "RegressionAggregateResult",
    "TaskConfig",
    "TrialEvaluationResult",
    "aggregate_trial_level_predictions",
    "build_estimator",
    "build_model_pipeline",
    "build_preprocessing_pipeline",
    "compute_classification_metrics",
    "compute_regression_metrics",
    "evaluate_feature_selection_cv",
    "evaluate_late_fusion_cv",
    "evaluate_pipeline_cv",
    "evaluate_regression_cv",
    "load_experiment_suite_config",
    "load_feature_table",
    "load_ml_config",
    "prepare_baseline_relative_datasets",
    "prepare_task_dataset",
    "resolve_feature_columns",
    "run_baseline_suite",
]
