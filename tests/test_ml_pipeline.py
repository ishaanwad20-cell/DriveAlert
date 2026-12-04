"""Unit tests for DriveAlert Module 5.1: leakage-safe ML preprocessing, separation, and evaluation."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression

from src.ml.config import (
    DatasetMLConfig,
    FeatureSetsConfig,
    MLConfig,
    PreprocessingConfig,
    TaskConfig,
    load_ml_config,
    validate_ml_config,
)
from src.ml.dataset import load_feature_table, prepare_task_dataset, resolve_feature_columns
from src.ml.evaluator import evaluate_pipeline_cv
from src.ml.metrics import aggregate_trial_level_predictions, compute_classification_metrics
from src.ml.models import build_estimator
from src.ml.preprocessing import build_model_pipeline, build_preprocessing_pipeline
from src.ml.runner import load_experiment_suite_config, run_baseline_suite


def _build_synthetic_drozy_like_df(cfg: MLConfig, n_subjects: int = 5) -> pd.DataFrame:
    """Create a synthetic feature DataFrame matching the DROZY schema (no model training on real data)."""
    rng = np.random.default_rng(42)
    rows = []
    for subj in range(1, n_subjects + 1):
        for tnum in (1, 2):
            kss_raw = 3 if tnum == 1 else (8 if subj != 3 else 6)  # Subject 3 trial 2 has KSS=6
            kss_bin = 0.0 if kss_raw <= 5 else (1.0 if kss_raw >= 7 else np.nan)
            kss_3 = 0.0 if kss_raw <= 4 else (1.0 if kss_raw <= 6 else 2.0)
            for win in range(4):
                is_drowsy = 1 if (tnum == 2 and win >= 1) else 0
                row = {
                    "subject_id": subj,
                    "trial_num": tnum,
                    "trial_id": f"{subj}-{tnum}",
                    "window_idx": win,
                    "start_sec": win * 10.0,
                    "end_sec": win * 10.0 + 60.0,
                    "nominal_video_fps": 30.0 if tnum == 1 else 15.0,
                    "effective_video_fps": 29.8 if tnum == 1 else 14.8,
                    "n_video_frames": 1800 if tnum == 1 else 900,
                    "n_detected_frames": 1790 if tnum == 1 else 895,
                    "face_present_pct": 99.4,
                    "sync_ok": True,
                    "valid_rr_count": 60,
                    "rejected_rr_count": 1,
                    "vision_quality_ok": True,
                    "ecg_quality_ok": True,
                    "quality_ok": not (subj == 1 and tnum == 1 and win == 3),  # 1 rejected row
                    "rejection_reason": "insufficient_valid_rr" if (subj == 1 and tnum == 1 and win == 3) else "",
                    "trial_kss_raw": kss_raw,
                    "trial_kss_binary": kss_bin,
                    "trial_kss_3class": kss_3,
                    "kss_target_scope": "trial_level_pre_test",
                    "pvt_stim_count": 8,
                    "pvt_mean_rt_ms": 540.0 if is_drowsy else 320.0,
                    "pvt_median_rt_ms": 520.0 if is_drowsy else 310.0,
                    "pvt_lapse_count": 2 if is_drowsy else 0,
                    "pvt_lapse_rate": 0.25 if is_drowsy else 0.0,
                    "pvt_has_lapse": float(is_drowsy),
                }
                for col in cfg.feature_sets.vision:
                    row[col] = float(rng.normal(loc=1.5 if is_drowsy else 0.0, scale=0.4))
                for col in cfg.feature_sets.ecg:
                    row[col] = float(rng.normal(loc=-1.0 if is_drowsy else 0.5, scale=0.4))
                rows.append(row)

    df = pd.DataFrame(rows)
    # Inject a missing feature value to test fold-only imputation
    df.loc[0, cfg.feature_sets.vision[0]] = np.nan
    return df


class TestMLConfigAndDatasetSeparation(unittest.TestCase):
    """Tests for ML config validation and strict feature/target separation."""

    def test_load_ml_config_and_forbidden_leakage_guard(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        self.assertEqual(len(resolve_feature_columns(cfg, "vision")), 19)
        self.assertEqual(len(resolve_feature_columns(cfg, "ecg")), 6)
        self.assertEqual(len(resolve_feature_columns(cfg, "multimodal")), 25)

        # Injecting a forbidden column into vision features must fail validation
        bad_cfg = MLConfig(
            dataset=DatasetMLConfig(),
            feature_sets=FeatureSetsConfig(vision=["ear_mean", "subject_id"], ecg=["rmssd_ms"]),
            forbidden_columns=list(cfg.forbidden_columns),
            tasks=cfg.tasks,
        )
        with self.assertRaises(ValueError):
            validate_ml_config(bad_cfg)

    def test_prepare_task_dataset_excludes_ids_and_cross_targets(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        df = _build_synthetic_drozy_like_df(cfg, n_subjects=5)

        kss_ds = prepare_task_dataset(df, cfg, task_name="kss_binary", modality="multimodal")
        pvt_ds = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="vision")

        self.assertEqual(kss_ds.target_scope, "trial_level_pre_test")
        self.assertEqual(pvt_ds.target_scope, "window_level_objective")

        # Verify rejected row (1) and KSS=6 rows (4) were excluded from kss_binary
        self.assertEqual(len(kss_ds.y), len(df) - 1 - 4)
        # Verify rejected row (1) excluded from pvt_lapse, while KSS=6 rows remain
        self.assertEqual(len(pvt_ds.y), len(df) - 1)

        for forbidden in cfg.forbidden_columns:
            self.assertNotIn(forbidden, kss_ds.X.columns)
            self.assertNotIn(forbidden, pvt_ds.X.columns)

        self.assertEqual(list(pvt_ds.X.columns), cfg.feature_sets.vision)


class TestFoldOnlyPreprocessingAndMetrics(unittest.TestCase):
    """Tests verifying preprocessing fits strictly on training folds and metrics handle edge cases."""

    def test_imputer_and_scaler_fit_only_on_training_fold(self) -> None:
        prep_cfg = PreprocessingConfig(imputation_strategy="median", scaler="standard")
        pipe = build_preprocessing_pipeline(prep_cfg)

        X_train = pd.DataFrame({"f1": [1.0, 2.0, 3.0, np.nan], "f2": [10.0, 20.0, 30.0, 20.0]})
        # Extreme test outliers must NEVER shift training imputer/scaler statistics
        X_test = pd.DataFrame({"f1": [10000.0, np.nan], "f2": [-50000.0, 99999.0]})

        pipe.fit(X_train)
        imputer = pipe.named_steps["imputer"]
        scaler = pipe.named_steps["scaler"]

        # Train median of f1 is 2.0; imputed train f1 = [1, 2, 3, 2] -> mean = 2.0
        np.testing.assert_allclose(imputer.statistics_, [2.0, 20.0])
        np.testing.assert_allclose(scaler.mean_, [2.0, 20.0])

        transformed_test = pipe.transform(X_test)
        self.assertEqual(transformed_test.shape, (2, 2))
        self.assertAlmostEqual(float(transformed_test[1, 0]), 0.0, places=6)  # Imputed to train mean 2.0 -> 0.0

    def test_metrics_computation_and_single_class_fold_handling(self) -> None:
        res = compute_classification_metrics(
            y_true=[0, 0, 1, 1],
            y_pred=[0, 1, 1, 1],
            labels=[0, 1],
        )
        self.assertAlmostEqual(res["balanced_accuracy"], 0.75, places=6)  # type: ignore[arg-type]
        self.assertEqual(res["confusion_matrix"].tolist(), [[1, 1], [0, 2]])  # type: ignore[union-attr]

        single_cls = compute_classification_metrics(
            y_true=[0, 0, 0],
            y_pred=[0, 0, 1],
            labels=[0, 1],
        )
        self.assertIsNone(single_cls["balanced_accuracy"])


class TestLeakageSafeCVEvaluator(unittest.TestCase):
    """Tests for subject-wise LOSO and GroupedKFold CV evaluation on synthetic data."""

    def test_loso_and_grouped_kfold_with_synthetic_data(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        df = _build_synthetic_drozy_like_df(cfg, n_subjects=6)
        ds = prepare_task_dataset(df, cfg, task_name="kss_binary", modality="multimodal")

        prep_cfg = PreprocessingConfig(imputation_strategy="median", scaler="standard", select_k_best=10)

        loso_res = evaluate_pipeline_cv(
            ds,
            estimator_factory=lambda: LogisticRegression(max_iter=500, random_state=42),
            preprocessing_cfg=prep_cfg,
            cv_strategy="loso",
        )
        self.assertEqual(loso_res.n_folds, 6)
        self.assertEqual(loso_res.total_samples, len(ds.y))
        self.assertEqual(int(np.sum(loso_res.aggregate_confusion_matrix)), len(ds.y))
        self.assertEqual(len(loso_res.per_subject_summary), 6)
        # Subject 3 in synthetic dataset only had KSS=3 (single class in kss_binary)
        subj3_row = loso_res.per_subject_summary[loso_res.per_subject_summary["subject_id"] == 3].iloc[0]
        self.assertEqual(subj3_row["n_unique_true_classes"], 1)

        gkf_res = evaluate_pipeline_cv(
            ds,
            estimator_factory=lambda: DummyClassifier(strategy="most_frequent"),
            preprocessing_cfg=prep_cfg,
            cv_strategy="grouped_kfold",
            n_splits=3,
        )
        self.assertEqual(gkf_res.n_folds, 3)
        self.assertEqual(int(np.sum(gkf_res.aggregate_confusion_matrix)), len(ds.y))


class TestDROZYSchemaAlignmentReadOnly(unittest.TestCase):
    """Read-only schema verification against Module 4 feature table (no model training)."""

    def test_drozy_feature_table_separates_cleanly_without_training(self) -> None:
        feat_path = Path("data/features/drozy_windows_60s_10s.csv")
        if not feat_path.exists():
            self.skipTest("Extracted DROZY feature CSV not present.")

        cfg = load_ml_config("configs/ml.yaml")
        df = load_feature_table(feat_path, require_quality_ok=True)
        self.assertEqual(len(df), 1961)

        kss_ds = prepare_task_dataset(df, cfg, task_name="kss_binary", modality="multimodal")
        pvt_ds = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="multimodal")
        self.assertEqual(len(kss_ds.y), 1686)
        self.assertEqual(len(pvt_ds.y), 1961)
        self.assertEqual(kss_ds.X.shape[1], 25)
        self.assertEqual(pvt_ds.X.shape[1], 25)


class TestModule52BaselineSuite(unittest.TestCase):
    """Unit tests for trial-level aggregation, estimator factory, and baseline suite runner."""

    def test_build_estimator_factory(self) -> None:
        self.assertIsInstance(build_estimator("dummy", {"strategy": "most_frequent"}), DummyClassifier)
        self.assertIsInstance(build_estimator("logistic_regression", {"max_iter": 200}), LogisticRegression)
        svc_est = build_estimator("rbf_svc", {"probability": True})
        self.assertIsInstance(svc_est, CalibratedClassifierCV)
        self.assertEqual(svc_est.estimator.kernel, "rbf")  # type: ignore[attr-defined]
        self.assertEqual(build_estimator("random_forest", {"n_estimators": 10}).n_estimators, 10)  # type: ignore[attr-defined]
        with self.assertRaises(ValueError):
            build_estimator("xgboost")

    def test_trial_level_aggregation_and_error_guard(self) -> None:
        meta = pd.DataFrame(
            {
                "subject_id": [1, 1, 1, 1, 2, 2, 2, 2],
                "trial_id": ["1-1", "1-1", "1-2", "1-2", "2-1", "2-1", "2-2", "2-2"],
            }
        )
        y_true = np.array([0, 0, 1, 1, 0, 0, 1, 1])
        y_pred = np.array([0, 1, 1, 1, 0, 0, 0, 1])
        y_score = np.array([0.2, 0.55, 0.8, 0.9, 0.1, 0.3, 0.45, 0.65])
        te = aggregate_trial_level_predictions(meta, y_true, y_pred, y_score, labels=[0, 1])
        self.assertEqual(te.n_trials, 4)
        self.assertEqual(te.n_subjects, 2)
        # 1-1 mean=0.375->0 (true 0); 1-2 mean=0.85->1 (true 1); 2-1 mean=0.2->0 (true 0); 2-2 mean=0.55->1 (true 1)
        self.assertAlmostEqual(te.macro_f1, 1.0, places=6)
        self.assertAlmostEqual(te.balanced_accuracy, 1.0, places=6)

        # Non-constant y_true within a trial must raise ValueError
        with self.assertRaises(ValueError):
            aggregate_trial_level_predictions(meta, np.array([0, 1, 1, 1, 0, 0, 1, 1]), y_pred, y_score, [0, 1])

    def test_run_baseline_suite_synthetic_saves_reproducible_outputs(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        suite_cfg = load_experiment_suite_config("configs/experiments.yaml")
        df = _build_synthetic_drozy_like_df(cfg, n_subjects=5)

        with tempfile.TemporaryDirectory() as tmpdir:
            suite_cfg.metrics_dir = str(Path(tmpdir) / "metrics")
            suite_cfg.predictions_dir = str(Path(tmpdir) / "predictions")
            suite_cfg.per_subject_dir = str(Path(tmpdir) / "metrics" / "per_subject")
            suite_cfg.grouped_k_folds = 3

            summary_df, report = run_baseline_suite(
                ml_cfg=cfg,
                suite_cfg=suite_cfg,
                feature_df=df,
                save_outputs=True,
            )

            # 11 experiments x 2 tasks x 2 CV strategies = 44 rows
            self.assertEqual(len(summary_df), 44)
            self.assertIn("delta_f1_vs_best_dummy", summary_df.columns)
            kss_rows = summary_df[summary_df["task"] == "kss_binary"]
            self.assertTrue(kss_rows["trial_macro_f1"].notna().all())
            pvt_rows = summary_df[summary_df["task"] == "pvt_lapse"]
            self.assertTrue(pvt_rows["trial_macro_f1"].isna().all())

            self.assertTrue((Path(suite_cfg.metrics_dir) / "baseline_comparison.csv").exists())
            self.assertTrue((Path(suite_cfg.metrics_dir) / "baseline_report.json").exists())
            self.assertTrue((Path(suite_cfg.metrics_dir) / "experiment_config_snapshot.yaml").exists())
            self.assertEqual(report["n_experiments"], 44)


if __name__ == "__main__":
    unittest.main()
