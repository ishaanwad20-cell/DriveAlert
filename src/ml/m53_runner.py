"""Module 5.3 experiment suite runner: late fusion, calibration, normalization, selection, regression."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd
import yaml

from src.ml.config import MLConfig, load_ml_config
from src.ml.dataset import load_feature_table, prepare_task_dataset
from src.ml.evaluator import evaluate_pipeline_cv
from src.ml.feature_selection import evaluate_feature_selection_cv
from src.ml.fusion import evaluate_late_fusion_cv
from src.ml.models import build_estimator
from src.ml.normalization import prepare_baseline_relative_datasets
from src.ml.regression import evaluate_regression_cv


def _cls_row(
    group: str,
    exp_id: str,
    task: str,
    modality: str,
    res: Any,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    row: Dict[str, Any] = {
        "experiment_group": group,
        "experiment_id": exp_id,
        "task": task,
        "modality": modality,
        "n_samples": res.total_samples,
        "n_folds": res.n_folds,
        "oof_macro_f1": round(res.aggregate_macro_f1, 4),
        "oof_balanced_accuracy": round(res.aggregate_balanced_accuracy, 4),
        "oof_precision_macro": round(res.aggregate_precision_macro, 4),
        "oof_recall_macro": round(res.aggregate_recall_macro, 4),
        "subj_mean_macro_f1": round(res.mean_subject_macro_f1, 4),
        "subj_std_macro_f1": round(res.std_subject_macro_f1, 4),
        "subj_mean_bal_acc": round(res.mean_subject_balanced_accuracy, 4),
        "subj_std_bal_acc": round(res.std_subject_balanced_accuracy, 4),
        "confusion_matrix": res.aggregate_confusion_matrix.tolist(),
        "trial_macro_f1": round(res.trial_evaluation.macro_f1, 4) if res.trial_evaluation else None,
        "trial_balanced_accuracy": (
            round(res.trial_evaluation.balanced_accuracy, 4) if res.trial_evaluation else None
        ),
        "trial_confusion_matrix": (
            res.trial_evaluation.confusion_matrix.tolist() if res.trial_evaluation else None
        ),
    }
    if extra:
        row.update(extra)
    return row


def run_module53_suite(
    ml_cfg: Optional[MLConfig] = None,
    m53_cfg_path: Union[str, Path] = "configs/experiments_m53.yaml",
    feature_df: Optional[pd.DataFrame] = None,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Execute all Module 5.3 experiments under strict leakage-safe subject-wise LOSO."""
    m_cfg = ml_cfg or load_ml_config()
    with Path(m53_cfg_path).open("r", encoding="utf-8") as handle:
        exp_cfg = yaml.safe_load(handle)

    df = (
        feature_df.copy()
        if feature_df is not None
        else load_feature_table(m_cfg.dataset.features_path, m_cfg.dataset.require_quality_ok)
    )

    out_cfg = exp_cfg.get("output", {})
    metrics_dir = Path(out_cfg.get("metrics_dir", "results/metrics"))
    pred_dir = Path(out_cfg.get("predictions_dir", "results/predictions"))
    subj_dir = Path(out_cfg.get("per_subject_dir", "results/metrics/per_subject"))
    if save_outputs:
        metrics_dir.mkdir(parents=True, exist_ok=True)
        pred_dir.mkdir(parents=True, exist_ok=True)
        subj_dir.mkdir(parents=True, exist_ok=True)

    cls_rows: List[Dict[str, Any]] = []
    reg_rows: List[Dict[str, Any]] = []
    norm_rows: List[Dict[str, Any]] = []
    fs_summary: Dict[str, Any] = {}

    # 1. Calibrated Early-Fusion RBF SVC + Late Fusion Experiments
    lf_cfg = exp_cfg["late_fusion"]
    for task_name in lf_cfg["tasks"]:
        vis_ds = prepare_task_dataset(df, m_cfg, task_name=task_name, modality="vision")
        ecg_ds = prepare_task_dataset(df, m_cfg, task_name=task_name, modality="ecg")
        mm_ds = prepare_task_dataset(df, m_cfg, task_name=task_name, modality="multimodal")

        # Calibrated Early-Fusion SVC (replacing deprecated SVC(probability=True))
        cal_svc_res = evaluate_pipeline_cv(
            mm_ds,
            estimator_factory=lambda: build_estimator(
                "rbf_svc",
                {
                    "C": 1.0,
                    "gamma": "scale",
                    "class_weight": "balanced",
                    "calibration_method": lf_cfg.get("calibration_method", "sigmoid"),
                    "calibration_cv": 5,
                    "random_state": 42,
                },
            ),
            preprocessing_cfg=m_cfg.preprocessing,
            cv_strategy="loso",
        )
        cls_rows.append(
            _cls_row(
                "calibrated_early_fusion",
                "m53_early_calibrated_rbf_svc",
                task_name,
                "multimodal",
                cal_svc_res,
            )
        )

        for pair in lf_cfg["pairs"]:
            vm = pair["vision_model"]
            em = pair["ecg_model"]
            for strat in pair["strategies"]:
                lf_res = evaluate_late_fusion_cv(
                    vision_ds=vis_ds,
                    ecg_ds=ecg_ds,
                    vision_estimator_factory=lambda v=vm: build_estimator(v["model_type"], v["params"]),
                    ecg_estimator_factory=lambda e=em: build_estimator(e["model_type"], e["params"]),
                    preprocessing_cfg=m_cfg.preprocessing,
                    fusion_strategy=strat,
                    cv_strategy="loso",
                    inner_nested_folds=int(lf_cfg.get("inner_nested_folds", 5)),
                    calibrate_estimators=False,
                    calibration_method=str(lf_cfg.get("calibration_method", "sigmoid")),
                )
                exp_id = f"{pair['id']}_{strat}"
                weights = lf_res.fold_vision_weights
                cls_rows.append(
                    _cls_row(
                        "late_fusion",
                        exp_id,
                        task_name,
                        "late_fusion",
                        lf_res.evaluation,
                        extra={
                            "mean_vision_weight": round(sum(weights) / len(weights), 3),
                            "fold_vision_weights": weights,
                        },
                    )
                )
                if save_outputs:
                    lf_res.evaluation.per_subject_summary.to_csv(
                        subj_dir / f"m53_{task_name}_loso_{exp_id}.csv", index=False
                    )
                    oof_df = vis_ds.metadata.copy()
                    oof_df["y_true"] = lf_res.evaluation.oof_true
                    oof_df["y_pred"] = lf_res.evaluation.oof_pred
                    oof_df["y_score"] = lf_res.evaluation.oof_score
                    oof_df.to_csv(pred_dir / f"m53_{task_name}_loso_{exp_id}_oof.csv", index=False)

    # 2. Feature Selection & L1 Regularized Logistic Regression
    fs_cfg = exp_cfg["feature_selection"]
    for task_name in fs_cfg["tasks"]:
        mm_ds = prepare_task_dataset(df, m_cfg, task_name=task_name, modality=fs_cfg["modality"])
        for method in ("select_k_best", "logistic_l1"):
            fs_res = evaluate_feature_selection_cv(
                dataset=mm_ds,
                method=method,
                preprocessing_cfg=m_cfg.preprocessing,
                k_grid=fs_cfg["k_grid"],
                c_grid=fs_cfg["c_grid"],
                cv_strategy="loso",
                inner_nested_folds=int(fs_cfg.get("inner_nested_folds", 5)),
            )
            exp_id = f"m53_{method}"
            cls_rows.append(
                _cls_row("feature_selection", exp_id, task_name, mm_ds.modality, fs_res.evaluation)
            )
            fs_summary[f"{task_name}__{method}"] = {
                "selection_counts_across_14_folds": fs_res.feature_selection_counts,
                "fold_selections": [rec.__dict__ for rec in fs_res.fold_selections],
            }

    # 3. Subject-Baseline Normalization (strictly separate Trial 1 alert calibration -> evaluate Trials 2-3)
    bn_cfg = exp_cfg["baseline_normalization"]
    for mod in bn_cfg["modalities"]:
        comp = prepare_baseline_relative_datasets(
            df,
            m_cfg,
            task_name=bn_cfg["classification_task"],
            modality=mod,
            calib_trial_num=int(bn_cfg["calib_trial_num"]),
            max_calib_kss=int(bn_cfg["max_calib_kss"]),
        )
        for norm_mode, ds in (
            ("standard", comp.standard_eval_dataset),
            ("baseline_relative", comp.baseline_relative_dataset),
        ):
            for model_type, params in (
                ("logistic_regression", {"C": 1.0, "max_iter": 1000, "class_weight": "balanced", "random_state": 42}),
                ("rbf_svc", {"C": 1.0, "gamma": "scale", "class_weight": "balanced", "calibration_cv": 5, "random_state": 42}),
            ):
                res = evaluate_pipeline_cv(
                    ds,
                    estimator_factory=lambda mt=model_type, p=params: build_estimator(mt, p),
                    preprocessing_cfg=m_cfg.preprocessing,
                    cv_strategy="loso",
                )
                norm_rows.append(
                    {
                        "task": bn_cfg["classification_task"],
                        "modality": mod,
                        "normalization": norm_mode,
                        "model_type": model_type,
                        "n_subjects": len(comp.eligible_subjects),
                        "n_samples": res.total_samples,
                        "oof_macro_f1": round(res.aggregate_macro_f1, 4),
                        "oof_balanced_accuracy": round(res.aggregate_balanced_accuracy, 4),
                        "subj_mean_macro_f1": round(res.mean_subject_macro_f1, 4),
                        "subj_std_macro_f1": round(res.std_subject_macro_f1, 4),
                        "subj_mean_bal_acc": round(res.mean_subject_balanced_accuracy, 4),
                        "subj_std_bal_acc": round(res.std_subject_balanced_accuracy, 4),
                    }
                )

    # 4. PVT Regression (pvt_mean_rt_ms & pvt_lapse_rate, full 14-subject LOSO)
    reg_cfg = exp_cfg["pvt_regression"]
    alphas = reg_cfg["alpha_grid"]
    for task_name in reg_cfg["tasks"]:
        for mod in reg_cfg["modalities"]:
            ds = prepare_task_dataset(df, m_cfg, task_name=task_name, modality=mod)
            # Dummy baselines (once per task using multimodal ds)
            if mod == "multimodal":
                for d_strat in ("mean", "median"):
                    dres = evaluate_regression_cv(
                        ds,
                        estimator_factory=lambda s=d_strat: build_estimator("dummy_regressor", {"strategy": s}),
                        preprocessing_cfg=m_cfg.preprocessing,
                        cv_strategy="loso",
                    )
                    reg_rows.append(
                        {
                            "task": task_name,
                            "modality": "baseline",
                            "model_type": f"dummy_{d_strat}",
                            "n_samples": dres.total_samples,
                            "oof_mae": round(dres.oof_mae, 4),
                            "oof_rmse": round(dres.oof_rmse, 4),
                            "oof_r2": round(dres.oof_r2, 4),
                            "subj_mean_mae": round(dres.mean_subject_mae, 4),
                            "subj_std_mae": round(dres.std_subject_mae, 4),
                            "subj_mean_rmse": round(dres.mean_subject_rmse, 4),
                            "subj_std_rmse": round(dres.std_subject_rmse, 4),
                        }
                    )

            # Nested-tuned Ridge
            r_res = evaluate_regression_cv(
                ds,
                estimator_factory=lambda: build_estimator("ridge", {"alpha": 1.0}),
                preprocessing_cfg=m_cfg.preprocessing,
                cv_strategy="loso",
                alpha_candidates=alphas,
                estimator_from_alpha=lambda a: build_estimator("ridge", {"alpha": a}),
                inner_nested_folds=int(reg_cfg.get("inner_nested_folds", 5)),
            )
            reg_rows.append(
                {
                    "task": task_name,
                    "modality": mod,
                    "model_type": "ridge_nested",
                    "n_samples": r_res.total_samples,
                    "oof_mae": round(r_res.oof_mae, 4),
                    "oof_rmse": round(r_res.oof_rmse, 4),
                    "oof_r2": round(r_res.oof_r2, 4),
                    "subj_mean_mae": round(r_res.mean_subject_mae, 4),
                    "subj_std_mae": round(r_res.std_subject_mae, 4),
                    "subj_mean_rmse": round(r_res.mean_subject_rmse, 4),
                    "subj_std_rmse": round(r_res.std_subject_rmse, 4),
                }
            )

            # SVR RBF & RandomForestRegressor
            for mt, params in (
                ("svr_rbf", {"C": 1.0, "gamma": "scale"}),
                ("rf_regressor", {"n_estimators": 200, "max_depth": 8, "min_samples_leaf": 3, "random_state": 42, "n_jobs": 4}),
            ):
                m_res = evaluate_regression_cv(
                    ds,
                    estimator_factory=lambda t=mt, p=params: build_estimator(t, p),
                    preprocessing_cfg=m_cfg.preprocessing,
                    cv_strategy="loso",
                )
                reg_rows.append(
                    {
                        "task": task_name,
                        "modality": mod,
                        "model_type": mt,
                        "n_samples": m_res.total_samples,
                        "oof_mae": round(m_res.oof_mae, 4),
                        "oof_rmse": round(m_res.oof_rmse, 4),
                        "oof_r2": round(m_res.oof_r2, 4),
                        "subj_mean_mae": round(m_res.mean_subject_mae, 4),
                        "subj_std_mae": round(m_res.std_subject_mae, 4),
                        "subj_mean_rmse": round(m_res.mean_subject_rmse, 4),
                        "subj_std_rmse": round(m_res.std_subject_rmse, 4),
                    }
                )
                if save_outputs and mod == "multimodal" and mt == "rf_regressor":
                    oof_r = ds.metadata.copy()
                    oof_r["y_true"] = m_res.oof_true
                    oof_r["y_pred"] = m_res.oof_pred
                    oof_r.to_csv(pred_dir / f"m53_{task_name}_loso_{mod}_{mt}_oof.csv", index=False)

    cls_df = pd.DataFrame(cls_rows)
    norm_df = pd.DataFrame(norm_rows)
    reg_df = pd.DataFrame(reg_rows)

    summary_payload = {
        "classification_experiments": cls_rows,
        "normalization_comparison": norm_rows,
        "regression_experiments": reg_rows,
        "feature_selection": fs_summary,
    }

    if save_outputs:
        cls_df.to_csv(metrics_dir / "m53_classification_comparison.csv", index=False)
        norm_df.to_csv(metrics_dir / "m53_normalization_comparison.csv", index=False)
        reg_df.to_csv(metrics_dir / "m53_regression_comparison.csv", index=False)
        (metrics_dir / "m53_selected_features.json").write_text(
            json.dumps(fs_summary, indent=2), encoding="utf-8"
        )
        (metrics_dir / "m53_report.json").write_text(
            json.dumps(summary_payload, indent=2, default=str), encoding="utf-8"
        )
        (metrics_dir / "m53_config_snapshot.yaml").write_text(
            yaml.safe_dump(exp_cfg, sort_keys=False), encoding="utf-8"
        )

    return summary_payload


def main() -> int:
    payload = run_module53_suite(save_outputs=True)
    cls_df = pd.DataFrame(payload["classification_experiments"])
    norm_df = pd.DataFrame(payload["normalization_comparison"])
    reg_df = pd.DataFrame(payload["regression_experiments"])
    print("=== M5.3 CLASSIFICATION (14-FOLD LOSO) ===")
    print(
        cls_df[
            [
                "task",
                "experiment_id",
                "oof_macro_f1",
                "oof_balanced_accuracy",
                "subj_mean_macro_f1",
                "trial_macro_f1",
            ]
        ].to_string(index=False)
    )
    print("\n=== M5.3 NORMALIZATION (10-SUBJECT CALIBRATED COHORT, TRIALS 2-3) ===")
    print(norm_df.to_string(index=False))
    print("\n=== M5.3 PVT REGRESSION (14-FOLD LOSO) ===")
    print(reg_df.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
