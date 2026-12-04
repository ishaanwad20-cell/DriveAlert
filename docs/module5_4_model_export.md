# DriveAlert — Module 5.4: Final Model Selection, Export, and Inference Contract

> **Status:** **Module 5.4 Complete.** Frozen model artifacts, metadata/checksum registry, feature contract, decoupled decision policy, and stable Python inference API (`src/inference/`) are verified and ready for Module 6 real-time integration.  
> **Important Boundary:** Laboratory evaluation across `14` DROZY participants does **not** establish real-world automotive driving safety.

---

## 1. Final Model Selection & Candidate Comparison

All candidate selection metrics below come exclusively from **held-out 14-fold subject-wise Leave-One-Subject-Out (LOSO)** cross-validation saved in [results/metrics/baseline_comparison.csv](file:///Users/ishaananandwad/Desktop/DRIVEALERT/results/metrics/baseline_comparison.csv) and [results/metrics/m53_classification_comparison.csv](file:///Users/ishaananandwad/Desktop/DRIVEALERT/results/metrics/m53_classification_comparison.csv).

### A. Subjective Drowsiness (`kss_binary` — Trial-Level Target, `1,686` Windows / `31` Trials / `14` Subjects)

| Model ID (Exported) | Source Experiment | Role | Features | OOF Macro-F1 | OOF Bal-Acc | Subj Mean ± Std Bal-Acc | Trial F1 (`31` trials) | Probabilities / Score |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `kss_multimodal_rbf_svc` | M5.2 `multimodal_rbf_svc` | **Primary** | `25` | **`0.6767`** | **`0.6769`** | `0.7048 ± 0.1689` | `0.6771` (`[[10,6],[4,11]]`) | Margin (`decision_function`) |
| `kss_multimodal_calibrated` | M5.3 `m53_early_calibrated_rbf_svc` | **Probability-enabled alternative** | `25` | `0.6738` | `0.6741` | **`0.7074 ± 0.1751`** | `0.6452` (`[[10,6],[5,10]]`) | Calibrated Platt probs |
| `kss_multimodal_rf` | M5.2 `multimodal_rf` | **Trial-level alternative** | `25` | `0.6284` | `0.6283` | `0.6455 ± 0.1265` | **`0.7085`** (`[[12,4],[5,10]]`) | Tree class probs |

*Rationale:* Early multimodal fusion in a shared RBF space outperformed all unimodal (`0.5228–0.5393` OOF F1) and late-fusion (`0.4438–0.5344`) models on `kss_binary`. `kss_multimodal_rbf_svc` is exported as a pure margin `SVC` (avoiding deprecated `SVC(probability=True)`), while `kss_multimodal_calibrated` provides calibrated probability estimates via shuffled 5-fold `StratifiedKFold` ensemble Platt scaling. `kss_multimodal_rf` is preserved for workflows aggregating window probabilities at trial scale.

### B. Objective Attention Lapses (`pvt_lapse` — Window-Level Target, `1,961` Windows / `36` Trials / `14` Subjects)

| Model ID (Exported) | Source Experiment | Role | Features | OOF Macro-F1 | OOF Bal-Acc | Subj Mean ± Std Bal-Acc | Consistency / Trade-Off |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `pvt_vision_logreg` | M5.2 `vision_logreg` | **Primary** | `19` | `0.5604` | `0.5603` | **`0.6013 ± 0.0906`** | **`12/14`** subjects `> 0.50` Bal-Acc; recall `655/1,078` (`60.8%`), false alarms `430/883` (`48.7%`) |
| `pvt_late_fusion_logreg` | M5.3 `late_logreg_rule_or` | **High-recall alternative** | `25` (`19`+`6`) | `0.5632` | **`0.5757`** | `0.5654 ± 0.0999` | High recall **`864/1,078`** (`80.1%`), false-alarm trade-off `574/883` (`65.0%`) |

*Rationale:* Although M5.2 `ecg_logreg` scored `0.5667` pooled OOF F1, its per-subject balanced accuracy averaged only `0.5122` (`6/14` subjects `> 0.50`), reflecting inter-subject base-rate reliance rather than within-subject lapse generalization. `pvt_vision_logreg` generalizes most consistently across subjects (`12/14 > 0.50`) and requires only vision inputs. `pvt_late_fusion_logreg` is retained as a structured dual-pipeline `rule_or` bundle (`vision_threshold=0.5`, `ecg_threshold=0.5`, `score = max(p_vis, p_ecg)`) when higher lapse sensitivity is preferred over precision.

### C. Continuous PVT Regression (Excluded from Export)

- `pvt_mean_rt_ms` (best LOSO $R^2 = -0.0248$, `ecg svr_rbf`) and `pvt_lapse_rate` (best LOSO $R^2 = +0.0589$, `vision rf_regressor`) remain research outputs only and are **not exported** as production models.

---

## 2. Offline Training vs. Validation Transparency

- **Out-of-Fold Evaluation Only:** All generalization numbers in `model_registry.json` come from held-out 14-fold LOSO splits (`Modules 5.2` and `5.3`).
- **Full-Data Refit for Inference Only:** `src/ml/export_final.py` fits the five frozen pipeline specifications on the full eligible DROZY tables (`n = 1,686` for KSS; `n = 1,961` for PVT) strictly to maximize training data for exported inference artifacts. Resubstitution metrics on these full-data models are **never** computed or presented as generalization accuracy.
- **Preserved Preprocessing Inside Pipelines:** Every single-modality/early-fusion `.joblib` artifact wraps `SimpleImputer(strategy="median")` → `VarianceThreshold(threshold=0.0)` → `StandardScaler()` → frozen estimator (`random_state=42`). No `forbidden_columns` (IDs, timestamps, `face_present_pct`, `valid_rr_count`, KSS/PVT targets) enter `X`.

---

## 3. Exported Artifacts (`models/final/`, gitignored)

Generated via `.venv/bin/python -m src.ml.export_final`:

| Artifact | Size (Bytes) | Format | Features | Contents |
| :--- | :---: | :--- | :---: | :--- |
| `kss_multimodal_rbf_svc.joblib` | `62,946` | sklearn `Pipeline` | `25` | `SVC(C=1.0, gamma="scale", class_weight="balanced", kernel="rbf")` |
| `kss_multimodal_calibrated.joblib` | `277,823` | sklearn `Pipeline` | `25` | `CalibratedClassifierCV(SVC(...), method="sigmoid", cv=StratifiedKFold(5, shuffle=True), ensemble=True)` |
| `kss_multimodal_rf.joblib` | `379,932` | sklearn `Pipeline` | `25` | `RandomForestClassifier(n_estimators=200, max_depth=8, min_samples_leaf=3, class_weight="balanced")` |
| `pvt_vision_logreg.joblib` | `2,006` | sklearn `Pipeline` | `19` | `LogisticRegression(C=1.0, max_iter=1000, class_weight="balanced")` |
| `pvt_late_fusion_logreg.joblib` | `2,863` | Dual-pipeline bundle dict | `25` (`19`+`6`) | Independent `vision_pipeline` + `ecg_pipeline` (`LogisticRegression`), `rule_or` thresholds (`0.5`/`0.5`) |
| `model_registry.json` | `16,917` | JSON | — | Selected defaults, alternatives, LOSO CV metrics, SHA-256 digests, training counts |
| `feature_schema.json` | `101,221` | JSON | — | Ordered per-model contracts, units, ranges, window specs, forbidden leakage list |
| `training_metadata.json` | `3,177` | JSON | — | Python/sklearn/numpy/pandas versions, git SHA, dataset SHA-256, seed, timestamps |

---

## 4. Module 6 Real-Time Feature Contract

All 25 features are **window-derived** over a **`60.0 s` sliding window** evaluated every **`10.0 s`** (`configs/data.yaml`, `src/data/feature_extractor.py`). None are instantaneous single-frame snapshots; Module 6 must maintain `60 s` rolling buffers matching the definitions below before querying inference.

### Vision Features (Index `0–18` in `multimodal` & `pvt_vision_logreg`, `window_sec = 60.0`)

| Order | Name | Dtype | Units | Window Definition & Historical Requirement | Missing-Data / Inference Policy |
| :---: | :--- | :--- | :--- | :--- | :--- |
| `0` | `ear_mean` | `float64` | ratio | Mean left/right average EAR (`configs/vision.yaml`) over face-detected frames in `60s` buffer. | Reject NaN/Inf at inference; gate via `face_present_pct >= 70.0%`. |
| `1` | `ear_std` | `float64` | ratio | Population std (`ddof=0`) of average EAR across valid frames in `60s` window. | Reject NaN/Inf at inference. |
| `2` | `ear_min` | `float64` | ratio | Minimum average EAR across valid frames in `60s` window. | Reject NaN/Inf at inference. |
| `3` | `ear_p10` | `float64` | ratio | 10th percentile of average EAR across valid frames in `60s` window. | Reject NaN/Inf at inference. |
| `4` | `mar_mean` | `float64` | ratio | Mean 8-point inner-lip MAR across valid frames in `60s` window. | Reject NaN/Inf at inference. |
| `5` | `mar_std` | `float64` | ratio | Population std (`ddof=0`) of inner-lip MAR across `60s` window. | Reject NaN/Inf at inference. |
| `6` | `mar_max` | `float64` | ratio | Maximum inner-lip MAR across `60s` window. | Reject NaN/Inf at inference. |
| `7` | `yawn_count` | `int64` | count | Completed sustained yawns (`MAR >= 0.60` for `>= 1.2 s`) inside `60s` window (`YawnDetector`). | Numeric count `>= 0`; reject bool/NaN. |
| `8` | `blink_count` | `int64` | count | Completed `OPEN->CLOSED(>=2 frames)->OPEN` transitions (`ear_threshold=0.23`) inside `60s` (`BlinkDetector`). | Numeric count `>= 0`; reject bool/NaN. |
| `9` | `blink_rate_bpm` | `float64` | blinks/min | `blink_count * (60.0 / window_sec)` inside `60s` window. | Reject NaN/Inf at inference. |
| `10` | `prolonged_closure_pct` | `float64` | `%` | `%` of valid EAR frames inside `60s` belonging to closures `>= 0.8 s`. | Reject NaN/Inf at inference. |
| `11` | `perclos_pct` | `float64` | `%` | `%` of valid EAR frames inside `60s` with `EAR < 0.23`. | Reject NaN/Inf at inference. |
| `12` | `pose_pitch_mean` | `float64` | deg | Mean valid `HeadPoseEstimator` pitch (`solvePnP`, EMA `alpha=0.35`) in `60s` window. | Reject NaN/Inf at inference. |
| `13` | `pose_pitch_std` | `float64` | deg | Std (`ddof=0`) of valid pitch across `60s` window. | Reject NaN/Inf at inference. |
| `14` | `pose_yaw_mean` | `float64` | deg | Mean valid head yaw across `60s` window. | Reject NaN/Inf at inference. |
| `15` | `pose_yaw_std` | `float64` | deg | Std (`ddof=0`) of valid head yaw across `60s` window. | Reject NaN/Inf at inference. |
| `16` | `pose_roll_mean` | `float64` | deg | Mean valid head roll across `60s` window. | Reject NaN/Inf at inference. |
| `17` | `pose_roll_std` | `float64` | deg | Std (`ddof=0`) of valid head roll across `60s` window. | Reject NaN/Inf at inference. |
| `18` | `pose_valid_pct` | `float64` | `%` | `%` of all video frames in `60s` with geometrically valid `solvePnP` output. | Reject NaN/Inf at inference. |

### ECG / HRV Features (Index `19–24` in `multimodal` & `pvt_late_fusion_logreg`, `window_sec = 60.0`)

Computed from R-peak intervals inside the `60 s` buffer via `src.ecg.hrv.compute_hrv_metrics` (`min_rr_ms=350`, `max_rr_ms=2000`, `25%` local-median ectopic filter):

| Order | Name | Dtype | Units | Window Definition & Historical Requirement | Missing-Data / Inference Policy |
| :---: | :--- | :--- | :--- | :--- | :--- |
| `19` | `hr_mean_bpm` | `float64` | bpm | `60000.0 / rr_mean_ms` across cleaned RR intervals in `60s` buffer. | Gate upstream via `valid_rr_count >= 20`; reject NaN/Inf. |
| `20` | `rr_mean_ms` | `float64` | ms | Arithmetic mean of cleaned RR intervals in `60s` buffer. | Reject NaN/Inf at inference. |
| `21` | `sdnn_ms` | `float64` | ms | Sample std (`ddof=1`) of cleaned RR intervals in `60s` buffer. | Reject NaN/Inf at inference. |
| `22` | `rmssd_ms` | `float64` | ms | Root mean square of successive cleaned RR differences in `60s` buffer. | Reject NaN/Inf at inference. |
| `23` | `nn50_count` | `int64` | count | Count of consecutive cleaned RR pairs with `\|ΔRR\| > 50 ms` in `60s` buffer. | Numeric count `>= 0`; reject bool/NaN. |
| `24` | `pnn50_pct` | `float64` | `%` | `nn50_count / len(ΔRR) * 100.0` across cleaned RR intervals in `60s` buffer. | Reject NaN/Inf at inference. |

**Companion Upstream Quality Context (Required for Decision Layer, NOT in `X`):**
- `face_present_pct` (`float`, threshold `>= 70.0%`), `valid_rr_count` (`int`, threshold `>= 20`), `vision_quality_ok` (`bool`), `ecg_quality_ok` (`bool`), `observation_age_sec` (`float`, threshold `<= 15.0 s`).

---

## 5. Inference API & Decision Layer Usage

### Python API Example

```python
from src.inference import DriveAlertPredictor, QualityContext

predictor = DriveAlertPredictor(models_dir="models/final", verify_checksums=True)
quality = QualityContext(
    face_present_pct=98.0,
    valid_rr_count=65,
    vision_quality_ok=True,
    ecg_quality_ok=True,
    observation_age_sec=1.2,
)

# 1. Subjective drowsiness (defaults to kss_multimodal_rbf_svc; pass model_id="kss_multimodal_calibrated" for probs)
kss_res = predictor.predict_kss(window_features_25, quality=quality, include_decisions=True)
print(kss_res.to_dict())

# 2. Objective PVT lapse (defaults to pvt_vision_logreg on 19 vision features)
pvt_res = predictor.predict_pvt_lapse(vision_features_19, quality=quality, include_decisions=True)

# 3. Late-fusion OR screening with optional graceful missing-modality degradation
pvt_or = predictor.predict_pvt_lapse(
    vision_features_19,
    model_id="pvt_late_fusion_logreg",
    quality=quality,
    include_decisions=True,
    allow_missing_modality=True,
)
```

### CLI Verification & Inference Commands

```bash
# Verify registry, SHA-256 checksums, and artifact compatibility
.venv/bin/python -m src.inference --verify

# Run inference from JSON or CSV features with decision states
.venv/bin/python -m src.inference --model kss_multimodal_calibrated --input window_features.json --decisions
```

### Example JSON Output (`pvt_late_fusion_logreg`, single observation)

```json
{
  "index": 0,
  "model_id": "pvt_late_fusion_logreg",
  "model_version": "1.0.0",
  "task": "pvt_lapse",
  "modality": "multimodal",
  "predicted_class": 0,
  "predicted_label": "No Lapse (RT < 500 ms)",
  "positive_probability": 0.45974751539655007,
  "probabilities": {"0": 0.5402524846034499, "1": 0.45974751539655007},
  "decision_score": null,
  "available_modalities": ["vision", "ecg"],
  "missing_modalities": [],
  "decision": {
    "state": "WARNING",
    "reasons": ["degraded_or_near_threshold -> low_confidence_near_threshold"],
    "low_confidence": true,
    "degraded_modality": false,
    "score_used": 0.45974751539655007,
    "thresholds_experimental": true
  }
}
```

### Decision Policy (`DecisionPolicy` in [src/inference/decision.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/inference/decision.py))

The decision layer strictly separates ML outputs from runtime alert logic using **explicitly experimental, uncalibrated thresholds** (`DecisionThresholds`):
- **`INSUFFICIENT_DATA`:** Triggered immediately if `observation_valid=False`, `observation_age_sec > 15.0`, active `face_present_pct < 70.0%` or `vision_quality_ok=False`, active `valid_rr_count < 20` or `ecg_quality_ok=False`, non-finite scores, or missing required modalities.
- **`DROWSY`:** Predicted positive (`1`) with `positive_probability >= 0.70` (or `decision_score >= 0.50` for margin SVC).
- **`WARNING`:** Predicted positive below drowsy confidence cutoff, probability `>= 0.50`, low-confidence margin (`|p - 0.5| < 0.05` or `|margin| < 0.15`), or degraded single-modality late fusion fallback (`allow_degraded_modality_warning=True`).
- **`ALERT`:** Full valid sensor quality and confident class `0` prediction outside uncertainty margin.

---

## 6. Known Limitations & Module 6 Consumption Notes

1. **Small Cohort (`N = 14`):** All DROZY models show noticeable subject-to-subject variance (`±0.09–0.18` Bal-Acc); threshold calibration in live subjects may require per-driver vision baselines (Module 5.3 showed Trial-1 vision calibration improved `vision_logreg` `+0.0601` F1 on `pvt_lapse`).
2. **Cold-Start `60 s` Buffer:** Module 6 must accumulate `60 s` of valid frames (`>= 70%` face coverage) and ECG R-peaks (`>= 20` cleaned RR intervals) before calling `predict_kss` / `predict_pvt_lapse`, passing `QualityContext` so warm-up or noisy windows map cleanly to `INSUFFICIENT_DATA`.
3. **Never Fabricate Missing Sensors:** Any missing/NaN feature raises `FeatureValidationError` at inference. During ECG dropouts, Module 6 can switch to `pvt_vision_logreg` (vision-only primary) or call `pvt_late_fusion_logreg` with `allow_missing_modality=True`.
