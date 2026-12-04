"""Reproducible baseline experiment runner saving metrics and OOF predictions."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd
import yaml

from src.ml.config import MLConfig, load_ml_config
from src.ml.dataset import load_feature_table, prepare_task_dataset
from src.ml.evaluator import evaluate_pipeline_cv
from src.ml.metrics import AggregateEvaluationResult
from src.ml.models import build_estimator


@dataclass
class ExperimentSpec:
    """Single baseline experiment definition."""

    id: str
    modality: str
    model_type: str
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExperimentSuiteConfig:
    """Configuration for the Module 5.2 baseline experiment suite."""

    tasks: List[str]
    primary_cv: str
    secondary_cv: Optional[str]
    grouped_k_folds: int
    metrics_dir: str
    predictions_dir: str
    per_subject_dir: str
    experiments: List[ExperimentSpec]


def load_experiment_suite_config(
    config_path: Union[str, Path] = "configs/experiments.yaml",
) -> ExperimentSuiteConfig:
    """Load and validate baseline experiment suite configuration."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Experiment suite config not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    cv = raw.get("cv_strategies", {})
    out = raw.get("output", {})
    exps = [
        ExperimentSpec(
            id=str(item["id"]),
            modality=str(item["modality"]),
            model_type=str(item["model_type"]),
            params=dict(item.get("params", {}) or {}),
        )
        for item in raw.get("experiments", [])
    ]
    if not exps:
        raise ValueError("No experiments configured in experiments.yaml.")

    return ExperimentSuiteConfig(
        tasks=[str(t) for t in raw.get("tasks", ["kss_binary", "pvt_lapse"])],
        primary_cv=str(cv.get("primary", "loso")),
        secondary_cv=str(cv["secondary"]) if cv.get("secondary") else None,
        grouped_k_folds=int(cv.get("grouped_k_folds", 5)),
        metrics_dir=str(out.get("metrics_dir", "results/metrics")),
        predictions_dir=str(out.get("predictions_dir", "results/predictions")),
        per_subject_dir=str(out.get("per_subject_dir", "results/metrics/per_subject")),
        experiments=exps,
    )


def _format_summary_row(
    exp: ExperimentSpec,
    task_name: str,
    target_scope: str,
    cv_strategy: str,
    res: AggregateEvaluationResult,
    n_features: int,
) -> Dict[str, Any]:
    row: Dict[str, Any] = {
        "task": task_name,
        "target_scope": target_scope,
        "cv_strategy": cv_strategy,
        "experiment_id": exp.id,
        "modality": exp.modality,
        "model_type": exp.model_type,
        "n_features": n_features,
        "n_samples": res.total_samples,
        "n_folds": res.n_folds,
        "oof_macro_f1": round(res.aggregate_macro_f1, 4),
        "oof_balanced_accuracy": round(res.aggregate_balanced_accuracy, 4),
        "oof_precision_macro": round(res.aggregate_precision_macro, 4),
        "oof_recall_macro": round(res.aggregate_recall_macro, 4),
        "subj_mean_accuracy": round(res.mean_subject_accuracy, 4),
        "subj_std_accuracy": round(res.std_subject_accuracy, 4),
        "subj_mean_macro_f1": round(res.mean_subject_macro_f1, 4),
        "subj_std_macro_f1": round(res.std_subject_macro_f1, 4),
        "subj_mean_bal_acc": round(res.mean_subject_balanced_accuracy, 4),
        "subj_std_bal_acc": round(res.std_subject_balanced_accuracy, 4),
        "confusion_matrix": res.aggregate_confusion_matrix.tolist(),
    }
    if res.trial_evaluation is not None:
        te = res.trial_evaluation
        row.update(
            {
                "trial_n_trials": te.n_trials,
                "trial_macro_f1": round(te.macro_f1, 4),
                "trial_balanced_accuracy": round(te.balanced_accuracy, 4),
                "trial_precision_macro": round(te.precision_macro, 4),
                "trial_recall_macro": round(te.recall_macro, 4),
                "trial_confusion_matrix": te.confusion_matrix.tolist(),
            }
        )
    else:
        row.update(
            {
                "trial_n_trials": None,
                "trial_macro_f1": None,
                "trial_balanced_accuracy": None,
                "trial_precision_macro": None,
                "trial_recall_macro": None,
                "trial_confusion_matrix": None,
            }
        )
    return row


def run_baseline_suite(
    ml_cfg: Optional[MLConfig] = None,
    suite_cfg: Optional[ExperimentSuiteConfig] = None,
    feature_df: Optional[pd.DataFrame] = None,
    save_outputs: bool = True,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Execute all configured baseline ML experiments and save reproducible artifacts."""
    m_cfg = ml_cfg or load_ml_config()
    s_cfg = suite_cfg or load_experiment_suite_config()
    df = (
        feature_df.copy()
        if feature_df is not None
        else load_feature_table(
            m_cfg.dataset.features_path,
            require_quality_ok=m_cfg.dataset.require_quality_ok,
        )
    )

    cv_list = [s_cfg.primary_cv]
    if s_cfg.secondary_cv and s_cfg.secondary_cv != s_cfg.primary_cv:
        cv_list.append(s_cfg.secondary_cv)

    summary_rows: List[Dict[str, Any]] = []
    detailed_records: List[Dict[str, Any]] = []

    if save_outputs:
        metrics_dir = Path(s_cfg.metrics_dir)
        pred_dir = Path(s_cfg.predictions_dir)
        subj_dir = Path(s_cfg.per_subject_dir)
        metrics_dir.mkdir(parents=True, exist_ok=True)
        pred_dir.mkdir(parents=True, exist_ok=True)
        subj_dir.mkdir(parents=True, exist_ok=True)

    for task_name in s_cfg.tasks:
        # Prepare datasets per modality once per task
        datasets_by_mod = {
            mod: prepare_task_dataset(df, m_cfg, task_name=task_name, modality=mod)
            for mod in sorted({exp.modality for exp in s_cfg.experiments})
        }

        for cv_strategy in cv_list:
            for exp in s_cfg.experiments:
                ds = datasets_by_mod[exp.modality]
                res = evaluate_pipeline_cv(
                    dataset=ds,
                    estimator_factory=lambda e=exp: build_estimator(e.model_type, e.params),
                    preprocessing_cfg=m_cfg.preprocessing,
                    cv_strategy=cv_strategy,
                    n_splits=s_cfg.grouped_k_folds,
                    zero_division=m_cfg.evaluation.zero_division,
                )

                row = _format_summary_row(
                    exp=exp,
                    task_name=task_name,
                    target_scope=ds.target_scope,
                    cv_strategy=cv_strategy,
                    res=res,
                    n_features=ds.X.shape[1],
                )
                summary_rows.append(row)
                detailed_records.append(
                    {
                        **row,
                        "params": exp.params,
                        "feature_names": ds.feature_names,
                        "per_subject": res.per_subject_summary.to_dict(orient="records"),
                    }
                )

                if save_outputs:
                    # Save per-subject summary CSV
                    res.per_subject_summary.to_csv(
                        Path(s_cfg.per_subject_dir) / f"{task_name}_{cv_strategy}_{exp.id}.csv",
                        index=False,
                    )
                    # Save out-of-fold window predictions
                    oof_df = ds.metadata.copy()
                    oof_df["y_true"] = res.oof_true
                    oof_df["y_pred"] = res.oof_pred
                    if res.oof_score is not None:
                        oof_df["y_score"] = res.oof_score
                    oof_df.to_csv(
                        Path(s_cfg.predictions_dir) / f"{task_name}_{cv_strategy}_{exp.id}_oof.csv",
                        index=False,
                    )
                    if res.trial_evaluation is not None:
                        res.trial_evaluation.trial_predictions.to_csv(
                            Path(s_cfg.predictions_dir) / f"{task_name}_{cv_strategy}_{exp.id}_trial.csv",
                            index=False,
                        )

    summary_df = pd.DataFrame(summary_rows)

    # Add baseline comparison columns against best DummyClassifier per (task, cv_strategy)
    if not summary_df.empty:
        dummy_mask = summary_df["model_type"] == "dummy"
        best_dummy = (
            summary_df[dummy_mask]
            .groupby(["task", "cv_strategy"])[["oof_macro_f1", "oof_balanced_accuracy"]]
            .max()
            .rename(
                columns={
                    "oof_macro_f1": "best_dummy_f1",
                    "oof_balanced_accuracy": "best_dummy_bal_acc",
                }
            )
            .reset_index()
        )
        summary_df = summary_df.merge(best_dummy, on=["task", "cv_strategy"], how="left")
        summary_df["delta_f1_vs_best_dummy"] = (
            summary_df["oof_macro_f1"] - summary_df["best_dummy_f1"]
        ).round(4)
        summary_df["delta_bal_acc_vs_best_dummy"] = (
            summary_df["oof_balanced_accuracy"] - summary_df["best_dummy_bal_acc"]
        ).round(4)

    report: Dict[str, Any] = {
        "n_experiments": len(summary_df),
        "tasks": s_cfg.tasks,
        "cv_strategies": cv_list,
        "preprocessing": m_cfg.preprocessing.__dict__,
        "summary": summary_df.to_dict(orient="records"),
        "details": detailed_records,
    }

    if save_outputs:
        summary_df.to_csv(Path(s_cfg.metrics_dir) / "baseline_comparison.csv", index=False)
        (Path(s_cfg.metrics_dir) / "baseline_report.json").write_text(
            json.dumps(report, indent=2, default=str),
            encoding="utf-8",
        )
        # Save reproducible config snapshot under gitignored results/metrics/
        snapshot = {
            "ml_config": {
                "dataset": m_cfg.dataset.__dict__,
                "preprocessing": m_cfg.preprocessing.__dict__,
                "feature_sets": {
                    "vision": m_cfg.feature_sets.vision,
                    "ecg": m_cfg.feature_sets.ecg,
                },
            },
            "experiments": [exp.__dict__ for exp in s_cfg.experiments],
        }
        (Path(s_cfg.metrics_dir) / "experiment_config_snapshot.yaml").write_text(
            yaml.safe_dump(snapshot, sort_keys=False),
            encoding="utf-8",
        )

    return summary_df, report
