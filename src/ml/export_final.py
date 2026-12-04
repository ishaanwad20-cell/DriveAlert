"""Offline final model training, registry generation, and artifact export for Module 5.4."""

import argparse
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.svm import SVC

from src.inference.model_loader import compute_sha256
from src.inference.predictor import DriveAlertPredictor
from src.inference.schema import build_feature_contract
from src.ml.config import MLConfig, load_ml_config
from src.ml.dataset import PreparedDataset, load_feature_table, prepare_task_dataset
from src.ml.models import build_estimator
from src.ml.preprocessing import build_model_pipeline

FINAL_MODEL_VERSION = "1.0.0"

TRANSPARENCY_STATEMENTS = [
    "Cross-validation metrics reported in model_registry.json come exclusively from held-out subject-wise LOSO folds (Modules 5.2 and 5.3).",
    "Final exported .joblib artifacts are subsequently fitted using all eligible labelled DROZY windows strictly for deployment/inference.",
    "Resubstitution / apparent training performance on the full dataset is NOT an independent generalization metric and is never reported as accuracy.",
    "The DROZY dataset contains only 14 participants (36 trials; 1,961 quality-approved 60s/10s windows).",
    "KSS binary labels are trial-level subjective pre-test reports repeated across overlapping 60s windows within each trial.",
    "PVT lapse labels are window-level objective attention reaction-time indicators and represent a distinct prediction task from KSS.",
    "Laboratory DROZY performance does NOT establish real-world automotive driving safety.",
]


def _get_git_commit_hash() -> Optional[str]:
    """Return current HEAD commit hash if available."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return res.stdout.strip() or None
    except Exception:
        return None


def _lookup_cv_metrics(
    baseline_csv: Union[str, Path],
    m53_csv: Union[str, Path],
) -> Dict[str, Dict[str, Any]]:
    """Read verified LOSO metrics directly from saved Module 5.2 and 5.3 CSV artifacts."""
    b_path = Path(baseline_csv)
    m_path = Path(m53_csv)
    if not b_path.exists():
        raise FileNotFoundError(
            f"Missing Module 5.2 metrics CSV '{b_path}'. Run Module 5.2 before exporting."
        )
    if not m_path.exists():
        raise FileNotFoundError(
            f"Missing Module 5.3 metrics CSV '{m_path}'. Run Module 5.3 before exporting."
        )

    bc = pd.read_csv(b_path)
    m53 = pd.read_csv(m_path)

    def _pick_row(df: pd.DataFrame, mask: pd.Series, desc: str) -> Dict[str, Any]:
        sub = df[mask]
        if len(sub) != 1:
            raise ValueError(f"Expected exactly 1 verified result row for {desc}, found {len(sub)}.")
        row = sub.iloc[0]
        return {
            "oof_macro_f1": float(row["oof_macro_f1"]),
            "oof_balanced_accuracy": float(row["oof_balanced_accuracy"]),
            "oof_precision_macro": float(row["oof_precision_macro"]),
            "oof_recall_macro": float(row["oof_recall_macro"]),
            "subj_mean_macro_f1": float(row["subj_mean_macro_f1"]),
            "subj_std_macro_f1": float(row["subj_std_macro_f1"]),
            "subj_mean_bal_acc": float(row["subj_mean_bal_acc"]),
            "subj_std_bal_acc": float(row["subj_std_bal_acc"]),
            "confusion_matrix": json.loads(str(row["confusion_matrix"])),
            "trial_macro_f1": (
                None if pd.isna(row.get("trial_macro_f1")) else float(row["trial_macro_f1"])
            ),
            "trial_balanced_accuracy": (
                None
                if pd.isna(row.get("trial_balanced_accuracy"))
                else float(row["trial_balanced_accuracy"])
            ),
            "trial_confusion_matrix": (
                None
                if pd.isna(row.get("trial_confusion_matrix"))
                else json.loads(str(row["trial_confusion_matrix"]))
            ),
        }

    kss_rbf = _pick_row(
        bc,
        (bc["task"] == "kss_binary")
        & (bc["cv_strategy"] == "loso")
        & (bc["experiment_id"] == "multimodal_rbf_svc"),
        "M5.2 kss_binary multimodal_rbf_svc",
    )
    kss_cal = _pick_row(
        m53,
        (m53["task"] == "kss_binary") & (m53["experiment_id"] == "m53_early_calibrated_rbf_svc"),
        "M5.3 kss_binary m53_early_calibrated_rbf_svc",
    )
    kss_rf = _pick_row(
        bc,
        (bc["task"] == "kss_binary")
        & (bc["cv_strategy"] == "loso")
        & (bc["experiment_id"] == "multimodal_rf"),
        "M5.2 kss_binary multimodal_rf",
    )
    pvt_vis = _pick_row(
        bc,
        (bc["task"] == "pvt_lapse")
        & (bc["cv_strategy"] == "loso")
        & (bc["experiment_id"] == "vision_logreg"),
        "M5.2 pvt_lapse vision_logreg",
    )
    pvt_late = _pick_row(
        m53,
        (m53["task"] == "pvt_lapse") & (m53["experiment_id"] == "late_logreg_rule_or"),
        "M5.3 pvt_lapse late_logreg_rule_or",
    )
    return {
        "kss_multimodal_rbf_svc": kss_rbf,
        "kss_multimodal_calibrated": kss_cal,
        "kss_multimodal_rf": kss_rf,
        "pvt_vision_logreg": pvt_vis,
        "pvt_late_fusion_logreg": pvt_late,
    }


def _training_summary(ds: PreparedDataset) -> Dict[str, Any]:
    counts = {str(int(k)): int(v) for k, v in ds.y.value_counts().sort_index().items()}
    n_trials = int(ds.metadata["trial_id"].nunique()) if "trial_id" in ds.metadata.columns else None
    return {
        "n_samples": int(len(ds.X)),
        "n_subjects": int(np.unique(ds.groups).size),
        "n_trials": n_trials,
        "class_counts": counts,
        "fitted_on_full_eligible_dataset": True,
    }


def _assert_leakage_free(ds: PreparedDataset, cfg: MLConfig) -> None:
    forbidden_set = set(cfg.forbidden_columns)
    cols = list(ds.X.columns)
    if cols != ds.feature_names:
        raise AssertionError(f"Feature column ordering drift detected for {ds.task_name}/{ds.modality}.")
    overlap = sorted(set(cols) & forbidden_set)
    if overlap:
        raise AssertionError(f"Forbidden leakage columns found in training matrix: {overlap}")


def export_final_models(
    *,
    ml_cfg: Optional[MLConfig] = None,
    feature_df: Optional[pd.DataFrame] = None,
    output_dir: Union[str, Path] = "models/final",
    baseline_csv: Union[str, Path] = "results/metrics/baseline_comparison.csv",
    m53_csv: Union[str, Path] = "results/metrics/m53_classification_comparison.csv",
    cv_metrics_override: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Fit frozen selected models on full eligible DROZY data and export versioned artifacts."""
    cfg = ml_cfg or load_ml_config("configs/ml.yaml")
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    df = (
        feature_df.copy()
        if feature_df is not None
        else load_feature_table(
            cfg.dataset.features_path,
            require_quality_ok=cfg.dataset.require_quality_ok,
        )
    )

    cv_metrics = (
        cv_metrics_override
        if cv_metrics_override is not None
        else _lookup_cv_metrics(baseline_csv=baseline_csv, m53_csv=m53_csv)
    )

    kss_mm = prepare_task_dataset(df, cfg, task_name="kss_binary", modality="multimodal")
    pvt_vis = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="vision")
    pvt_ecg = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="ecg")
    pvt_mm = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="multimodal")

    for ds in (kss_mm, pvt_vis, pvt_ecg, pvt_mm):
        _assert_leakage_free(ds, cfg)

    if not np.array_equal(pvt_vis.y.to_numpy(), pvt_ecg.y.to_numpy()):
        raise RuntimeError("PVT vision and ECG training rows are misaligned.")

    seed = int(cfg.evaluation.random_state)

    # 1. kss_multimodal_rbf_svc (M5.2 primary margin SVC without deprecated probability=True)
    pipe_kss_svc = build_model_pipeline(
        SVC(C=1.0, gamma="scale", class_weight="balanced", kernel="rbf", random_state=seed),
        cfg.preprocessing,
        n_features=len(kss_mm.feature_names),
    )
    pipe_kss_svc.fit(kss_mm.X, kss_mm.y)

    # 2. kss_multimodal_calibrated (M5.3 probability-enabled CalibratedClassifierCV RBF SVC)
    pipe_kss_cal = build_model_pipeline(
        build_estimator(
            "rbf_svc",
            {
                "C": 1.0,
                "gamma": "scale",
                "class_weight": "balanced",
                "calibration_method": "sigmoid",
                "calibration_cv": 5,
                "random_state": seed,
            },
        ),
        cfg.preprocessing,
        n_features=len(kss_mm.feature_names),
    )
    pipe_kss_cal.fit(kss_mm.X, kss_mm.y)

    # 3. kss_multimodal_rf (M5.2 trial-level aggregation alternative)
    pipe_kss_rf = build_model_pipeline(
        build_estimator(
            "random_forest",
            {
                "n_estimators": 200,
                "max_depth": 8,
                "min_samples_leaf": 3,
                "class_weight": "balanced",
                "random_state": seed,
                "n_jobs": 1,
            },
        ),
        cfg.preprocessing,
        n_features=len(kss_mm.feature_names),
    )
    pipe_kss_rf.fit(kss_mm.X, kss_mm.y)

    # 4. pvt_vision_logreg (M5.2 primary PVT model: best cross-subject Bal-Acc 0.6013)
    pipe_pvt_vis = build_model_pipeline(
        build_estimator(
            "logistic_regression",
            {"C": 1.0, "max_iter": 1000, "class_weight": "balanced", "random_state": seed},
        ),
        cfg.preprocessing,
        n_features=len(pvt_vis.feature_names),
    )
    pipe_pvt_vis.fit(pvt_vis.X, pvt_vis.y)

    # 5. pvt_late_fusion_logreg (M5.3 high-recall OR late-fusion dual pipeline)
    pipe_lf_vis = build_model_pipeline(
        build_estimator(
            "logistic_regression",
            {"C": 1.0, "max_iter": 1000, "class_weight": "balanced", "random_state": seed},
        ),
        cfg.preprocessing,
        n_features=len(pvt_vis.feature_names),
    )
    pipe_lf_ecg = build_model_pipeline(
        build_estimator(
            "logistic_regression",
            {"C": 1.0, "max_iter": 1000, "class_weight": "balanced", "random_state": seed},
        ),
        cfg.preprocessing,
        n_features=len(pvt_ecg.feature_names),
    )
    pipe_lf_vis.fit(pvt_vis.X, pvt_vis.y)
    pipe_lf_ecg.fit(pvt_ecg.X, pvt_ecg.y)

    late_fusion_bundle = {
        "artifact_type": "late_fusion_dual_pipeline",
        "model_version": FINAL_MODEL_VERSION,
        "fusion_strategy": "rule_or",
        "vision_pipeline": pipe_lf_vis,
        "ecg_pipeline": pipe_lf_ecg,
        "vision_feature_names": list(pvt_vis.feature_names),
        "ecg_feature_names": list(pvt_ecg.feature_names),
        "vision_threshold": 0.5,
        "ecg_threshold": 0.5,
        "classes": [0, 1],
        "missing_modality_policy": (
            "Require both vision (19) and ECG (6) features by default; allow unimodal fallback "
            "only when allow_missing_modality=True with explicit degraded_modality flagging."
        ),
    }

    model_specs: List[Tuple[str, Dict[str, Any], Any]] = [
        (
            "kss_multimodal_rbf_svc",
            {
                "filename": "kss_multimodal_rbf_svc.joblib",
                "dataset": kss_mm,
                "selection_role": "primary",
                "source_experiment": "Module 5.2: multimodal_rbf_svc",
                "is_late_fusion": False,
                "supports_probabilities": False,
                "supports_decision_function": True,
                "estimator_config": {
                    "model_type": "SVC",
                    "kernel": "rbf",
                    "C": 1.0,
                    "gamma": "scale",
                    "class_weight": "balanced",
                    "random_state": seed,
                },
                "rationale": (
                    "Highest held-out 14-fold LOSO OOF Macro-F1 (0.6767) and OOF Balanced Accuracy "
                    "(0.6769) for kss_binary; exported as margin SVC avoiding deprecated probability=True."
                ),
            },
            pipe_kss_svc,
        ),
        (
            "kss_multimodal_calibrated",
            {
                "filename": "kss_multimodal_calibrated.joblib",
                "dataset": kss_mm,
                "selection_role": "probability_enabled_alternative",
                "source_experiment": "Module 5.3: m53_early_calibrated_rbf_svc",
                "is_late_fusion": False,
                "supports_probabilities": True,
                "supports_decision_function": False,
                "estimator_config": {
                    "model_type": "CalibratedClassifierCV(SVC)",
                    "kernel": "rbf",
                    "C": 1.0,
                    "gamma": "scale",
                    "class_weight": "balanced",
                    "calibration_method": "sigmoid",
                    "calibration_cv": 5,
                    "calibration_shuffle": True,
                    "ensemble": True,
                    "random_state": seed,
                },
                "rationale": (
                    "Calibrated probability alternative via shuffled 5-fold StratifiedKFold ensemble "
                    "Platt scaling (OOF Macro-F1 0.6738; highest mean subject Bal-Acc 0.7074)."
                ),
            },
            pipe_kss_cal,
        ),
        (
            "kss_multimodal_rf",
            {
                "filename": "kss_multimodal_rf.joblib",
                "dataset": kss_mm,
                "selection_role": "trial_level_aggregation_alternative",
                "source_experiment": "Module 5.2: multimodal_rf",
                "is_late_fusion": False,
                "supports_probabilities": True,
                "supports_decision_function": False,
                "estimator_config": {
                    "model_type": "RandomForestClassifier",
                    "n_estimators": 200,
                    "max_depth": 8,
                    "min_samples_leaf": 3,
                    "class_weight": "balanced",
                    "random_state": seed,
                },
                "rationale": (
                    "Best trial-level aggregated Macro-F1 (0.7085 across 31 trials, 22/31 trials "
                    "correct) for kss_binary despite lower window-level OOF Macro-F1 (0.6284)."
                ),
            },
            pipe_kss_rf,
        ),
        (
            "pvt_vision_logreg",
            {
                "filename": "pvt_vision_logreg.joblib",
                "dataset": pvt_vis,
                "selection_role": "primary",
                "source_experiment": "Module 5.2: vision_logreg",
                "is_late_fusion": False,
                "supports_probabilities": True,
                "supports_decision_function": True,
                "estimator_config": {
                    "model_type": "LogisticRegression",
                    "C": 1.0,
                    "max_iter": 1000,
                    "class_weight": "balanced",
                    "random_state": seed,
                },
                "rationale": (
                    "Selected over ecg_logreg (0.5667 pooled F1) because vision_logreg generalized "
                    "most consistently across participants (mean subject Bal-Acc 0.6013 vs 0.5122; "
                    "12/14 subjects > 0.50 vs 6/14 for ecg_logreg) with 0.5604 OOF Macro-F1."
                ),
            },
            pipe_pvt_vis,
        ),
        (
            "pvt_late_fusion_logreg",
            {
                "filename": "pvt_late_fusion_logreg.joblib",
                "dataset": pvt_mm,
                "selection_role": "high_recall_alternative",
                "source_experiment": "Module 5.3: late_logreg_rule_or",
                "is_late_fusion": True,
                "supports_probabilities": True,
                "supports_decision_function": False,
                "estimator_config": {
                    "artifact_type": "late_fusion_dual_pipeline",
                    "fusion_strategy": "rule_or",
                    "vision_model": {"model_type": "LogisticRegression", "C": 1.0, "class_weight": "balanced"},
                    "ecg_model": {"model_type": "LogisticRegression", "C": 1.0, "class_weight": "balanced"},
                    "vision_threshold": 0.5,
                    "ecg_threshold": 0.5,
                },
                "rationale": (
                    "High-sensitivity OR fusion over independent calibrated vision & ECG logistic "
                    "models (OOF Macro-F1 0.5632, OOF Bal-Acc 0.5757, lapse recall 864/1,078 = 80.15%). "
                    "Trade-off: high false-alarm rate (574/883 = 65.01% non-lapse windows flagged)."
                ),
            },
            late_fusion_bundle,
        ),
    ]

    trained_at_utc = datetime.now(timezone.utc).isoformat()
    registry_models: Dict[str, Any] = {}
    schema_models: Dict[str, Any] = {}
    contract_map = build_feature_contract()

    for model_id, meta, obj in model_specs:
        artifact_path = out_path / meta["filename"]
        joblib.dump(obj, artifact_path, compress=3)
        sha = compute_sha256(artifact_path)
        size_bytes = int(artifact_path.stat().st_size)
        ds: PreparedDataset = meta["dataset"]
        task_cfg = cfg.tasks[ds.task_name]

        prep_dict = {
            "imputation_strategy": cfg.preprocessing.imputation_strategy,
            "variance_threshold": cfg.preprocessing.variance_threshold,
            "scaler": cfg.preprocessing.scaler,
            "select_k_best": cfg.preprocessing.select_k_best,
        }

        registry_models[model_id] = {
            "model_id": model_id,
            "model_version": FINAL_MODEL_VERSION,
            "task": ds.task_name,
            "target_col": ds.target_col,
            "target_scope": ds.target_scope,
            "selection_role": meta["selection_role"],
            "source_experiment": meta["source_experiment"],
            "modality": ds.modality,
            "artifact_filename": meta["filename"],
            "artifact_sha256": sha,
            "artifact_size_bytes": size_bytes,
            "is_late_fusion": meta["is_late_fusion"],
            "supports_probabilities": meta["supports_probabilities"],
            "supports_decision_function": meta["supports_decision_function"],
            "n_features": len(ds.feature_names),
            "feature_names": list(ds.feature_names),
            "preprocessing": prep_dict,
            "estimator_config": meta["estimator_config"],
            "class_mapping": {str(k): v for k, v in task_cfg.class_names.items()},
            "cv_protocol": "14-fold subject-wise LOSO (held-out subjects)",
            "cv_metrics": cv_metrics[model_id],
            "training_summary": _training_summary(ds),
            "rationale": meta["rationale"],
        }

        schema_models[model_id] = {
            "model_id": model_id,
            "task": ds.task_name,
            "modality": ds.modality,
            "n_features": len(ds.feature_names),
            "features": [
                {
                    "order_index": idx,
                    **contract_map[name],
                }
                for idx, name in enumerate(ds.feature_names)
            ],
        }

    registry_payload: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "created_at_utc": trained_at_utc,
        "selected_defaults": {
            "kss_binary": "kss_multimodal_rbf_svc",
            "pvt_lapse": "pvt_vision_logreg",
            "pvt_regression": None,
        },
        "selection_alternatives": {
            "kss_binary": {
                "probability_enabled": "kss_multimodal_calibrated",
                "trial_aggregation": "kss_multimodal_rf",
            },
            "pvt_lapse": {
                "high_recall": "pvt_late_fusion_logreg",
            },
        },
        "excluded_tasks": {
            "pvt_mean_rt_ms": {
                "exported_for_production": False,
                "reason": "Negative LOSO OOF R^2 across all regressors (best -0.0248 ecg svr_rbf); research output only.",
            },
            "pvt_lapse_rate": {
                "exported_for_production": False,
                "reason": "Low LOSO OOF R^2 (best +0.0589 vision rf_regressor); insufficient predictive fidelity for production export.",
            },
        },
        "models": registry_models,
        "transparency_notes": TRANSPARENCY_STATEMENTS,
    }

    feature_schema_payload: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "created_at_utc": trained_at_utc,
        "window_definition": {
            "window_sec": 60.0,
            "step_sec": 10.0,
            "min_face_present_pct": 70.0,
            "min_valid_rr_count": 20,
        },
        "forbidden_columns": list(cfg.forbidden_columns),
        "feature_definitions": contract_map,
        "models": schema_models,
    }

    feat_path = Path(cfg.dataset.features_path)
    dataset_sha = compute_sha256(feat_path) if feat_path.exists() else None
    training_metadata_payload: Dict[str, Any] = {
        "module": "5.4",
        "model_version": FINAL_MODEL_VERSION,
        "trained_at_utc": trained_at_utc,
        "git_commit_hash": _get_git_commit_hash(),
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "scikit_learn_version": sklearn.__version__,
            "numpy_version": np.__version__,
            "pandas_version": pd.__version__,
            "joblib_version": joblib.__version__,
        },
        "random_state": seed,
        "dataset": {
            "features_path": cfg.dataset.features_path,
            "dataset_sha256": dataset_sha,
            "require_quality_ok": cfg.dataset.require_quality_ok,
            "total_quality_ok_windows": int(len(df)),
            "kss_binary": _training_summary(kss_mm),
            "pvt_lapse": _training_summary(pvt_mm),
        },
        "preprocessing": {
            "imputation_strategy": cfg.preprocessing.imputation_strategy,
            "variance_threshold": cfg.preprocessing.variance_threshold,
            "scaler": cfg.preprocessing.scaler,
            "select_k_best": cfg.preprocessing.select_k_best,
        },
        "artifacts": {
            mid: {
                "filename": info["artifact_filename"],
                "sha256": info["artifact_sha256"],
                "size_bytes": info["artifact_size_bytes"],
            }
            for mid, info in registry_models.items()
        },
        "transparency_notes": TRANSPARENCY_STATEMENTS,
    }

    (out_path / "model_registry.json").write_text(
        json.dumps(registry_payload, indent=2), encoding="utf-8"
    )
    (out_path / "feature_schema.json").write_text(
        json.dumps(feature_schema_payload, indent=2), encoding="utf-8"
    )
    (out_path / "training_metadata.json").write_text(
        json.dumps(training_metadata_payload, indent=2), encoding="utf-8"
    )

    return {
        "output_dir": str(out_path.resolve()),
        "registry": registry_payload,
        "training_metadata": training_metadata_payload,
    }


def verify_exported_artifacts_fresh_process(
    output_dir: Union[str, Path] = "models/final",
    sample_features_path: Union[str, Path] = "data/features/drozy_windows_60s_10s.csv",
) -> Dict[str, Any]:
    """Spawn a clean subprocess to load exported artifacts, check SHA-256s, and run smoke inference."""
    out_resolved = str(Path(output_dir).resolve())
    feat_resolved = str(Path(sample_features_path).resolve())
    probe_code = "\n".join(
        [
            "import json, pandas as pd",
            "from src.ml.config import load_ml_config",
            "from src.inference import DriveAlertPredictor, QualityContext",
            f"predictor = DriveAlertPredictor(models_dir={out_resolved!r}, verify_checksums=True)",
            "cfg = load_ml_config('configs/ml.yaml')",
            f"df = pd.read_csv({feat_resolved!r})",
            "df = df[df['quality_ok'].astype(bool)].reset_index(drop=True)",
            "row_mm = df[cfg.feature_sets.vision + cfg.feature_sets.ecg].iloc[0].to_dict()",
            "row_vis = df[cfg.feature_sets.vision].iloc[0].to_dict()",
            "q = QualityContext(face_present_pct=98.0, valid_rr_count=65, vision_quality_ok=True, ecg_quality_ok=True)",
            "results = {}",
            "for mid in predictor.list_available_models():",
            "    art = predictor.get_model(mid)",
            "    inp = row_vis if art.modality == 'vision' else row_mm",
            "    res = predictor.predict_model(mid, inp, quality=q, include_decisions=True)",
            "    results[mid] = res.to_dict()",
            "print(json.dumps(results))",
        ]
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Fresh-subprocess verification failed (exit {proc.returncode}):\n"
            f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    return json.loads(proc.stdout)


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entrypoint for exporting Module 5.4 final models and running fresh-process checks."""
    parser = argparse.ArgumentParser(description="Export frozen Module 5.4 DriveAlert models.")
    parser.add_argument("--output-dir", default="models/final", help="Export destination directory.")
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="Skip fresh-subprocess verification check after export.",
    )
    args = parser.parse_args(argv)

    summary = export_final_models(output_dir=args.output_dir)
    if not args.skip_verify:
        probe = verify_exported_artifacts_fresh_process(output_dir=args.output_dir)
        print(
            json.dumps(
                {
                    "exported_models": list(summary["registry"]["models"].keys()),
                    "output_dir": summary["output_dir"],
                    "fresh_subprocess_verification": {
                        mid: {
                            "predicted_class": val["predicted_class"],
                            "decision_state": val["decision"]["state"],
                            "positive_probability": val["positive_probability"],
                            "decision_score": val["decision_score"],
                        }
                        for mid, val in probe.items()
                    },
                },
                indent=2,
            )
        )
    else:
        print(json.dumps({"exported_models": list(summary["registry"]["models"].keys())}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
