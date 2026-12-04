"""Unit tests for DriveAlert Module 5.3: calibration, late fusion, normalization, selection, regression."""

import unittest
import warnings

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression, Ridge

from src.ml.config import PreprocessingConfig, load_ml_config
from src.ml.dataset import prepare_task_dataset
from src.ml.feature_selection import evaluate_feature_selection_cv
from src.ml.fusion import evaluate_late_fusion_cv
from src.ml.models import build_estimator
from src.ml.normalization import prepare_baseline_relative_datasets
from src.ml.preprocessing import build_model_pipeline
from src.ml.regression import compute_regression_metrics, evaluate_regression_cv


def _make_synthetic_m53_df(n_subjects: int = 6) -> pd.DataFrame:
    """Create synthetic multimodal dataset with 3 trials per subject and calibration baseline."""
    rng = np.random.default_rng(7)
    cfg = load_ml_config("configs/ml.yaml")
    rows = []
    for subj in range(1, n_subjects + 1):
        subj_offset = subj * 0.5  # Subject-specific resting baseline shift
        for tnum in (1, 2, 3):
            kss_raw = 3 if tnum == 1 else (7 if tnum == 2 else 8)
            kss_bin = 0.0 if kss_raw <= 5 else 1.0
            kss_3 = 0.0 if kss_raw <= 4 else 2.0
            for win in range(5):
                is_lapse = 1.0 if (tnum > 1 and win >= 2) else 0.0
                signal_shift = 1.5 if is_lapse else 0.0
                rt_ms = 320.0 + 220.0 * is_lapse + float(rng.normal(0.0, 15.0))
                lapse_rate = (0.35 if is_lapse else 0.02) + float(rng.uniform(0.0, 0.05))
                row = {
                    "subject_id": subj,
                    "trial_num": tnum,
                    "trial_id": f"{subj}-{tnum}",
                    "window_idx": win,
                    "start_sec": win * 10.0,
                    "end_sec": win * 10.0 + 60.0,
                    "nominal_video_fps": 30.0,
                    "effective_video_fps": 29.8,
                    "n_video_frames": 1800,
                    "n_detected_frames": 1800,
                    "face_present_pct": 100.0,
                    "sync_ok": True,
                    "valid_rr_count": 60,
                    "rejected_rr_count": 0,
                    "vision_quality_ok": True,
                    "ecg_quality_ok": True,
                    "quality_ok": True,
                    "rejection_reason": "",
                    "trial_kss_raw": kss_raw,
                    "trial_kss_binary": kss_bin,
                    "trial_kss_3class": kss_3,
                    "kss_target_scope": "trial_level_pre_test",
                    "pvt_stim_count": 8,
                    "pvt_mean_rt_ms": rt_ms,
                    "pvt_median_rt_ms": rt_ms - 10.0,
                    "pvt_lapse_count": 2 if is_lapse else 0,
                    "pvt_lapse_rate": lapse_rate,
                    "pvt_has_lapse": is_lapse,
                }
                for col in cfg.feature_sets.vision:
                    row[col] = subj_offset + signal_shift + float(rng.normal(0.0, 0.25))
                for col in cfg.feature_sets.ecg:
                    row[col] = subj_offset - signal_shift + float(rng.normal(0.0, 0.25))
                rows.append(row)
    return pd.DataFrame(rows)


class TestCalibrationAndLateFusion(unittest.TestCase):
    """Tests for CalibratedClassifierCV replacement and late probability fusion."""

    def test_calibrated_rbf_svc_has_no_deprecation_warning(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        df = _make_synthetic_m53_df(n_subjects=5)
        ds = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="vision")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", FutureWarning)
            est = build_estimator(
                "rbf_svc",
                {"C": 1.0, "class_weight": "balanced", "calibration_cv": 3, "random_state": 42},
            )
            self.assertIsInstance(est, CalibratedClassifierCV)
            pipe = build_model_pipeline(est, cfg.preprocessing)
            pipe.fit(ds.X.iloc[:50], ds.y.iloc[:50])
            probs = pipe.predict_proba(ds.X.iloc[50:60])
            self.assertEqual(probs.shape, (10, 2))
            self.assertTrue(np.all((probs >= 0.0) & (probs <= 1.0)))
            svc_warnings = [w for w in caught if "probability" in str(w.message).lower()]
            self.assertEqual(len(svc_warnings), 0)

    def test_late_fusion_strategies_run_without_leakage(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        df = _make_synthetic_m53_df(n_subjects=6)
        vis_ds = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="vision")
        ecg_ds = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="ecg")

        for strat in ("weighted_equal", "weighted_nested_cv", "rule_max_confidence", "rule_or"):
            res = evaluate_late_fusion_cv(
                vision_ds=vis_ds,
                ecg_ds=ecg_ds,
                vision_estimator_factory=lambda: LogisticRegression(max_iter=500, class_weight="balanced"),
                ecg_estimator_factory=lambda: LogisticRegression(max_iter=500, class_weight="balanced"),
                preprocessing_cfg=cfg.preprocessing,
                fusion_strategy=strat,
                cv_strategy="loso",
                inner_nested_folds=3,
            )
            self.assertEqual(res.evaluation.n_folds, 6)
            self.assertEqual(res.evaluation.total_samples, len(vis_ds.y))
            self.assertEqual(len(res.fold_vision_weights), 6)
            if strat == "weighted_nested_cv":
                self.assertTrue(all(0.0 <= w <= 1.0 for w in res.fold_vision_weights))


class TestBaselineNormalizationAndFeatureSelection(unittest.TestCase):
    """Tests for alert-calibration normalization and nested-CV feature selection."""

    def test_baseline_relative_normalization_excludes_calibration_and_matches_exact_delta(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        df = _make_synthetic_m53_df(n_subjects=5)
        # Mark subject 5's trial 1 as KSS=6 (not alert) -> subject 5 must be excluded
        df.loc[(df["subject_id"] == 5) & (df["trial_num"] == 1), "trial_kss_raw"] = 6
        # Force int64 count columns to mirror real DROZY CSV dtypes
        df["blink_count"] = df["blink_count"].round().astype("int64")
        df["yawn_count"] = df["yawn_count"].round().astype("int64")

        comp = prepare_baseline_relative_datasets(
            df,
            cfg,
            task_name="pvt_lapse",
            modality="vision",
            calib_trial_num=1,
            max_calib_kss=5,
        )
        self.assertEqual(comp.eligible_subjects, [1, 2, 3, 4])
        self.assertEqual(comp.excluded_subjects, [5])
        # Only trial_num > 1 rows remain in evaluation sets (4 subjects * 2 trials * 5 windows = 40)
        self.assertEqual(len(comp.baseline_relative_dataset.y), 40)
        self.assertTrue((comp.baseline_relative_dataset.metadata["trial_num"] > 1).all())

        # Verify exact subtraction against Subject 1 Trial 1 mean
        subj1_calib_mean = df[(df["subject_id"] == 1) & (df["trial_num"] == 1)]["ear_mean"].mean()
        subj1_eval_raw = comp.standard_eval_dataset.X.iloc[0]["ear_mean"]
        subj1_eval_rel = comp.baseline_relative_dataset.X.iloc[0]["ear_mean"]
        self.assertAlmostEqual(subj1_eval_rel, subj1_eval_raw - subj1_calib_mean, places=6)

    def test_nested_feature_selection_records_fold_features(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        df = _make_synthetic_m53_df(n_subjects=6)
        ds = prepare_task_dataset(df, cfg, task_name="pvt_lapse", modality="multimodal")

        for method in ("select_k_best", "logistic_l1"):
            res = evaluate_feature_selection_cv(
                ds,
                method=method,
                preprocessing_cfg=cfg.preprocessing,
                k_grid=(5, 10),
                c_grid=(0.5, 1.0),
                cv_strategy="loso",
                inner_nested_folds=3,
            )
            self.assertEqual(len(res.fold_selections), 6)
            self.assertTrue(all(len(rec.selected_features) >= 1 for rec in res.fold_selections))
            self.assertGreater(len(res.feature_selection_counts), 0)


class TestPVTRegression(unittest.TestCase):
    """Tests for continuous PVT regression metrics and LOSO evaluation."""

    def test_compute_regression_metrics_and_loso_pipeline(self) -> None:
        m = compute_regression_metrics([100.0, 200.0, 300.0], [110.0, 190.0, 300.0])
        self.assertAlmostEqual(m["mae"], 20.0 / 3.0, places=5)
        self.assertGreater(m["r2"], 0.95)

        cfg = load_ml_config("configs/ml.yaml")
        df = _make_synthetic_m53_df(n_subjects=6)
        ds = prepare_task_dataset(df, cfg, task_name="pvt_mean_rt_ms", modality="multimodal")
        self.assertEqual(ds.target_col, "pvt_mean_rt_ms")

        res = evaluate_regression_cv(
            ds,
            estimator_factory=lambda: Ridge(alpha=1.0),
            preprocessing_cfg=cfg.preprocessing,
            cv_strategy="loso",
            alpha_candidates=(0.1, 1.0, 10.0),
            estimator_from_alpha=lambda a: Ridge(alpha=a),
            inner_nested_folds=3,
        )
        self.assertEqual(res.n_folds, 6)
        self.assertEqual(res.total_samples, len(ds.y))
        self.assertGreater(res.oof_r2, 0.5)
        self.assertEqual(len(res.per_subject_summary), 6)


if __name__ == "__main__":
    unittest.main()
