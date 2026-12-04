"""Comprehensive tests for Module 5.4: model export, registry, validation, inference, and decisions."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.inference import (
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    DecisionPolicy,
    DecisionState,
    DecisionThresholds,
    DriveAlertPredictor,
    FeatureValidationError,
    ModelLoader,
    QualityContext,
    RegistryError,
    build_feature_contract,
    compute_sha256,
)
from src.ml.config import load_ml_config
from src.ml.export_final import export_final_models, verify_exported_artifacts_fresh_process


def _make_synthetic_export_df(n_subjects: int = 5) -> pd.DataFrame:
    """Create minimal synthetic quality-approved DROZY-like DataFrame covering all 25 features."""
    rng = np.random.default_rng(123)
    cfg = load_ml_config("configs/ml.yaml")
    rows = []
    for subj in range(1, n_subjects + 1):
        for tnum in (1, 2):
            kss_bin = 0.0 if tnum == 1 else 1.0
            for win in range(6):
                shift = 1.8 if tnum == 2 else 0.0
                row = {
                    "subject_id": subj,
                    "trial_num": tnum,
                    "trial_id": f"{subj}-{tnum}",
                    "window_idx": win,
                    "start_sec": win * 10.0,
                    "end_sec": win * 10.0 + 60.0,
                    "quality_ok": True,
                    "trial_kss_binary": kss_bin,
                    "pvt_has_lapse": 1.0 if (tnum == 2 and win >= 2) else 0.0,
                }
                for col in cfg.feature_sets.vision:
                    row[col] = shift + float(rng.normal(0.5, 0.25))
                for col in cfg.feature_sets.ecg:
                    row[col] = 60.0 - 2.0 * shift + float(rng.normal(0.0, 1.5))
                rows.append(row)
    return pd.DataFrame(rows)


def _dummy_cv_metrics() -> dict:
    base = {
        "oof_macro_f1": 0.6,
        "oof_balanced_accuracy": 0.6,
        "oof_precision_macro": 0.6,
        "oof_recall_macro": 0.6,
        "subj_mean_macro_f1": 0.6,
        "subj_std_macro_f1": 0.1,
        "subj_mean_bal_acc": 0.6,
        "subj_std_bal_acc": 0.1,
        "confusion_matrix": [[5, 2], [2, 5]],
        "trial_macro_f1": None,
        "trial_balanced_accuracy": None,
        "trial_confusion_matrix": None,
    }
    return {
        mid: dict(base)
        for mid in (
            "kss_multimodal_rbf_svc",
            "kss_multimodal_calibrated",
            "kss_multimodal_rf",
            "pvt_vision_logreg",
            "pvt_late_fusion_logreg",
        )
    }


class TestModule54ExportAndLoading(unittest.TestCase):
    """Tests for final model export, registry schema checks, missing artifacts, and SHA-256."""

    def test_synthetic_export_creates_all_artifacts_and_verifies_checksums(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        df = _make_synthetic_export_df(n_subjects=5)
        with tempfile.TemporaryDirectory() as tmp:
            export_final_models(
                ml_cfg=cfg,
                feature_df=df,
                output_dir=tmp,
                cv_metrics_override=_dummy_cv_metrics(),
            )
            predictor = DriveAlertPredictor(models_dir=tmp, verify_checksums=True)
            self.assertEqual(
                set(predictor.list_available_models()),
                {
                    "kss_multimodal_rbf_svc",
                    "kss_multimodal_calibrated",
                    "kss_multimodal_rf",
                    "pvt_vision_logreg",
                    "pvt_late_fusion_logreg",
                },
            )
            # 2. Tamper check -> ArtifactIntegrityError
            target_art = Path(tmp) / "pvt_vision_logreg.joblib"
            target_art.write_bytes(target_art.read_bytes() + b"\x00corrupt")
            loader = ModelLoader(models_dir=tmp, verify_checksums=True)
            with self.assertRaises(ArtifactIntegrityError):
                loader.load("pvt_vision_logreg")

    def test_missing_directory_missing_artifact_and_bad_metadata(self) -> None:
        with self.assertRaises(ArtifactNotFoundError):
            ModelLoader(models_dir="/tmp/definitely_nonexistent_drivealert_dir_xyz")

        cfg = load_ml_config("configs/ml.yaml")
        df = _make_synthetic_export_df(n_subjects=4)
        with tempfile.TemporaryDirectory() as tmp:
            export_final_models(
                ml_cfg=cfg,
                feature_df=df,
                output_dir=tmp,
                cv_metrics_override=_dummy_cv_metrics(),
            )
            # Missing .joblib file
            (Path(tmp) / "kss_multimodal_rf.joblib").unlink()
            loader = ModelLoader(models_dir=tmp, verify_checksums=True)
            with self.assertRaises(ArtifactNotFoundError):
                loader.load("kss_multimodal_rf")

            # Unknown model ID -> RegistryError
            with self.assertRaises(RegistryError):
                loader.load("unknown_model")

            # Mismatched feature schema between registry and feature_schema.json -> ArtifactIntegrityError
            schema_path = Path(tmp) / "feature_schema.json"
            schema_data = json.loads(schema_path.read_text(encoding="utf-8"))
            schema_data["models"]["pvt_vision_logreg"]["features"].pop()
            schema_path.write_text(json.dumps(schema_data), encoding="utf-8")
            loader2 = ModelLoader(models_dir=tmp, verify_checksums=True)
            with self.assertRaises(ArtifactIntegrityError):
                loader2.load("pvt_vision_logreg")


class TestModule54InferenceValidationAndFusion(unittest.TestCase):
    """Tests for input validation, ordering, single/batch inference, probabilities, and late fusion."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.cfg = load_ml_config("configs/ml.yaml")
        self.df = _make_synthetic_export_df(n_subjects=5)
        export_final_models(
            ml_cfg=self.cfg,
            feature_df=self.df,
            output_dir=self.tmpdir.name,
            cv_metrics_override=_dummy_cv_metrics(),
        )
        self.predictor = DriveAlertPredictor(models_dir=self.tmpdir.name, verify_checksums=True)
        self.mm_cols = self.cfg.feature_sets.vision + self.cfg.feature_sets.ecg
        self.vis_cols = list(self.cfg.feature_sets.vision)
        self.ecg_cols = list(self.cfg.feature_sets.ecg)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_feature_ordering_single_and_batch_inference(self) -> None:
        row_mm = self.df[self.mm_cols].iloc[0].to_dict()
        # Reverse key insertion order and shuffled DataFrame columns
        reversed_dict = {k: row_mm[k] for k in reversed(self.mm_cols)}
        batch_df = self.df[self.mm_cols].iloc[:4].copy()
        shuffled_df = batch_df[list(reversed(self.mm_cols))].copy()

        r1 = self.predictor.predict_kss(row_mm, model_id="kss_multimodal_calibrated")
        r2 = self.predictor.predict_kss(reversed_dict, model_id="kss_multimodal_calibrated")
        self.assertTrue(r1.is_single_observation)
        self.assertEqual(r1.n_observations, 1)
        self.assertEqual(r1.predictions, r2.predictions)
        self.assertAlmostEqual(r1.positive_scores[0], r2.positive_scores[0], places=10)
        pdict = r1.probabilities[0]
        self.assertAlmostEqual(pdict[0] + pdict[1], 1.0, places=6)
        self.assertIn(r1.predicted_labels[0], {"Alert/Low-Sleepiness (KSS <= 5)", "Drowsy (KSS >= 7)"})

        # Margin SVC (primary): decision scores present, probabilities None
        r_svc = self.predictor.predict_kss(batch_df)
        r_svc_shuf = self.predictor.predict_kss(shuffled_df)
        self.assertFalse(r_svc.is_single_observation)
        self.assertEqual(r_svc.n_observations, 4)
        self.assertIsNone(r_svc.probabilities)
        self.assertIsNotNone(r_svc.decision_scores)
        np.testing.assert_allclose(r_svc.decision_scores, r_svc_shuf.decision_scores, rtol=1e-9)

        # List of dicts batch for default PVT vision_logreg
        vis_batch = self.df[self.vis_cols].iloc[:3].to_dict(orient="records")
        r_pvt = self.predictor.predict_pvt_lapse(vis_batch)
        self.assertFalse(r_pvt.is_single_observation)
        self.assertEqual(r_pvt.n_observations, 3)
        self.assertIn(r_pvt.predicted_labels[0], {"No Lapse (RT < 500 ms)", "Lapse (RT >= 500 ms)"})

    def test_rejects_missing_unexpected_and_invalid_numeric_inputs(self) -> None:
        row_vis = self.df[self.vis_cols].iloc[0].to_dict()

        # Missing feature
        missing_row = dict(row_vis)
        missing_row.pop("ear_mean")
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(missing_row)

        # Unexpected / forbidden column
        extra_row = dict(row_vis)
        extra_row["subject_id"] = 1
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(extra_row)

        # Non-finite NaN & Inf
        nan_row = dict(row_vis)
        nan_row["perclos_pct"] = float("nan")
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(nan_row)

        inf_row = dict(row_vis)
        inf_row["ear_std"] = float("inf")
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(inf_row)

        # Boolean or string value
        bool_row = dict(row_vis)
        bool_row["ear_mean"] = True
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(bool_row)

        str_row = dict(row_vis)
        str_row["ear_mean"] = "bad_value"
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(str_row)

        # Empty DataFrame or empty dict
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse({})
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(pd.DataFrame(columns=self.vis_cols))

    def test_late_fusion_rule_or_and_missing_modality_handling(self) -> None:
        art = self.predictor.get_model("pvt_late_fusion_logreg")
        bundle = art.fusion_bundle
        assert bundle is not None

        batch = self.df[self.mm_cols].iloc[:6].copy()
        res = self.predictor.predict_pvt_lapse(batch, model_id="pvt_late_fusion_logreg")
        p_vis_direct = bundle["vision_pipeline"].predict_proba(batch[self.vis_cols])[:, 1]
        p_ecg_direct = bundle["ecg_pipeline"].predict_proba(batch[self.ecg_cols])[:, 1]
        expected_scores = np.maximum(p_vis_direct, p_ecg_direct)
        expected_preds = ((p_vis_direct >= 0.5) | (p_ecg_direct >= 0.5)).astype(int).tolist()

        np.testing.assert_allclose(res.positive_scores, expected_scores, rtol=1e-9)
        self.assertEqual(res.predictions, expected_preds)
        self.assertEqual(res.available_modalities, ["vision", "ecg"])
        self.assertEqual(res.missing_modalities, [])

        # Missing ECG rejected by default
        vis_only_row = self.df[self.vis_cols].iloc[0].to_dict()
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(
                vis_only_row, model_id="pvt_late_fusion_logreg", allow_missing_modality=False
            )

        # Allowed graceful unimodal fallback preserves prediction without fabricating ECG
        res_fallback = self.predictor.predict_pvt_lapse(
            vis_only_row,
            model_id="pvt_late_fusion_logreg",
            allow_missing_modality=True,
            include_decisions=True,
        )
        self.assertEqual(res_fallback.available_modalities, ["vision"])
        self.assertEqual(res_fallback.missing_modalities, ["ecg"])
        self.assertTrue(res_fallback.fusion_details["degraded_unimodal_fallback"])
        self.assertTrue(res_fallback.decisions[0].degraded_modality)

        # Partial modality columns still rejected even when allow_missing_modality=True
        partial = dict(vis_only_row)
        partial["hr_mean_bpm"] = 70.0
        with self.assertRaises(FeatureValidationError):
            self.predictor.predict_pvt_lapse(
                partial, model_id="pvt_late_fusion_logreg", allow_missing_modality=True
            )


class TestModule54DecisionPolicyAndRealArtifacts(unittest.TestCase):
    """Tests for DecisionState policy transitions, quality gating, and real exported artifacts."""

    def test_decision_state_transitions_and_insufficient_data_guards(self) -> None:
        policy = DecisionPolicy(DecisionThresholds())
        ok_q = QualityContext(
            face_present_pct=95.0,
            valid_rr_count=60,
            vision_quality_ok=True,
            ecg_quality_ok=True,
            observation_age_sec=2.0,
            observation_valid=True,
        )

        # Normal ALERT / WARNING / DROWSY probability states
        self.assertEqual(
            policy.evaluate(predicted_class=0, positive_probability=0.15, quality=ok_q).state,
            DecisionState.ALERT,
        )
        low_conf = policy.evaluate(predicted_class=0, positive_probability=0.47, quality=ok_q)
        self.assertEqual(low_conf.state, DecisionState.WARNING)
        self.assertTrue(low_conf.low_confidence)
        self.assertEqual(
            policy.evaluate(predicted_class=1, positive_probability=0.58, quality=ok_q).state,
            DecisionState.WARNING,
        )
        self.assertEqual(
            policy.evaluate(predicted_class=1, positive_probability=0.85, quality=ok_q).state,
            DecisionState.DROWSY,
        )

        # Quality failure cases -> INSUFFICIENT_DATA
        self.assertEqual(
            policy.evaluate(
                predicted_class=1,
                positive_probability=0.90,
                quality=QualityContext(face_present_pct=50.0, valid_rr_count=60),
            ).state,
            DecisionState.INSUFFICIENT_DATA,
        )
        self.assertEqual(
            policy.evaluate(
                predicted_class=1,
                positive_probability=0.90,
                quality=QualityContext(face_present_pct=95.0, valid_rr_count=10),
            ).state,
            DecisionState.INSUFFICIENT_DATA,
        )
        self.assertEqual(
            policy.evaluate(
                predicted_class=0,
                positive_probability=0.10,
                quality=QualityContext(observation_age_sec=30.0),
            ).state,
            DecisionState.INSUFFICIENT_DATA,
        )
        self.assertEqual(
            policy.evaluate(
                predicted_class=0,
                positive_probability=0.10,
                quality=QualityContext(observation_valid=False),
            ).state,
            DecisionState.INSUFFICIENT_DATA,
        )

        # Strict degraded-modality policy
        strict_policy = DecisionPolicy(DecisionThresholds(allow_degraded_modality_warning=False))
        self.assertEqual(
            strict_policy.evaluate(
                predicted_class=0,
                positive_probability=0.10,
                used_modalities=["vision"],
                missing_modalities=["ecg"],
                quality=ok_q,
            ).state,
            DecisionState.INSUFFICIENT_DATA,
        )

    def test_feature_contract_covers_all_ml_yaml_features(self) -> None:
        cfg = load_ml_config("configs/ml.yaml")
        contract = build_feature_contract()
        expected = set(cfg.feature_sets.vision) | set(cfg.feature_sets.ecg)
        self.assertEqual(set(contract.keys()), expected)
        self.assertEqual(len(contract), 25)

    def test_real_exported_models_reproducibility_smoke_test(self) -> None:
        models_dir = Path("models/final")
        if not (models_dir / "model_registry.json").exists():
            self.skipTest("models/final not exported yet.")

        probe = verify_exported_artifacts_fresh_process(output_dir=models_dir)
        self.assertEqual(
            set(probe.keys()),
            {
                "kss_multimodal_rbf_svc",
                "kss_multimodal_calibrated",
                "kss_multimodal_rf",
                "pvt_vision_logreg",
                "pvt_late_fusion_logreg",
            },
        )
        # Re-load twice in current process and assert deterministic identical output
        cfg = load_ml_config("configs/ml.yaml")
        df = pd.read_csv(cfg.dataset.features_path)
        df = df[df["quality_ok"].astype(bool)].reset_index(drop=True)
        row_mm = df[cfg.feature_sets.vision + cfg.feature_sets.ecg].iloc[0].to_dict()

        p1 = DriveAlertPredictor(models_dir=models_dir, verify_checksums=True)
        p2 = DriveAlertPredictor(models_dir=models_dir, verify_checksums=True)
        out1 = p1.predict_kss(row_mm, model_id="kss_multimodal_calibrated", include_decisions=True)
        out2 = p2.predict_kss(row_mm, model_id="kss_multimodal_calibrated", include_decisions=True)
        self.assertEqual(out1.predictions, out2.predictions)
        self.assertAlmostEqual(out1.positive_scores[0], out2.positive_scores[0], places=12)
        self.assertEqual(out1.decisions[0].state, out2.decisions[0].state)
