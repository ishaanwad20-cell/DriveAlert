# DriveAlert — Module 5 Plan: Leakage-Safe ML Evaluation Pipeline

> **Status:** **Modules 5.1, 5.2, 5.3, and 5.4 Complete.** Leakage-safe ML pipeline, experiments, final model export (`src/ml/export_final.py`), inference API (`src/inference/`), and Module 6 feature contract ([docs/module5_4_model_export.md](file:///Users/ishaananandwad/Desktop/DRIVEALERT/docs/module5_4_model_export.md)) are complete and verified. Real-time orchestration / ESP32 deployment is deferred to Module 6+.

---

## 1. Verified Dataset Input (`data/features/drozy_windows_60s_10s.csv`)

- **Total Quality-Approved Windows:** **`1,961`** (from `1,980` extracted windows across `36` trials and `14` subjects; `19` noisy ECG windows in trial `6-1` excluded by `quality_ok == True`).
- **Predictive Feature Sets (`25` numeric columns total):**
  - **Vision (`19` columns):** `ear_mean`, `ear_std`, `ear_min`, `ear_p10`, `mar_mean`, `mar_std`, `mar_max`, `yawn_count`, `blink_count`, `blink_rate_bpm`, `prolonged_closure_pct`, `perclos_pct`, `pose_pitch_mean`, `pose_pitch_std`, `pose_yaw_mean`, `pose_yaw_std`, `pose_roll_mean`, `pose_roll_std`, `pose_valid_pct` *(note: `face_present_pct` is a quality/coverage metric and kept in `forbidden_columns`)*.
  - **ECG / HRV (`6` columns):** `hr_mean_bpm`, `rr_mean_ms`, `sdnn_ms`, `rmssd_ms`, `nn50_count`, `pnn50_pct`.
- **Separate Prediction Tasks:**
  - `kss_binary` (`trial_kss_binary`, scope: `trial_level_pre_test`): `1,686` windows (`861` Alert `KSS <= 5`, `825` Drowsy `KSS >= 7`; `275` intermediate `KSS = 6` windows excluded). Note: `4` of `14` subjects (`3, 9, 12, 13`) have only 1 class in `kss_binary`.
  - `kss_3class` (`trial_kss_3class`, scope: `trial_level_pre_test`): `1,961` windows (`806` `<=4`, `330` `5–6`, `825` `>=7`).
  - `pvt_lapse` (`pvt_has_lapse`, scope: `window_level_objective`): `1,961` windows (`1,078` lapse windows `RT >= 500 ms`, `883` non-lapse windows; all `14/14` subjects contain both classes).

---

## 2. Architecture (`src/ml/` & `configs/ml.yaml`)

| File | Responsibility |
| :--- | :--- |
| [configs/ml.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/ml.yaml) | Defines feature sets, `forbidden_columns`, fold-only preprocessing, task targets, and CV defaults. |
| [src/ml/config.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/config.py) | Typed config dataclasses and `validate_ml_config` guard rejecting any feature/forbidden overlap. |
| [src/ml/dataset.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/dataset.py) | Loads feature CSV, filters `quality_ok`, drops missing targets, and enforces strict `X` / `y` / `groups` / `metadata` separation. |
| [src/ml/preprocessing.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/preprocessing.py) | Builds unfitted `sklearn.pipeline.Pipeline` (`SimpleImputer` -> `VarianceThreshold` -> `StandardScaler`/`RobustScaler` -> optional `SelectKBest`). |
| [src/ml/metrics.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/metrics.py) | Computes Macro-F1, Balanced Accuracy (handling single-class LOSO folds safely), Macro Precision/Recall, Confusion Matrix, and per-subject summaries. |
| [src/ml/evaluator.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/evaluator.py) | Executes subject-wise LOSO and `GroupedKFold` CV (`src.data.splits`) with per-fold fresh pipeline fitting and pooled out-of-fold aggregation. |
| [src/ml/models.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/models.py) | Estimator factory for baselines, `logistic_l1`, `CalibratedClassifierCV`-wrapped `rbf_svc` (shuffled 5-fold `StratifiedKFold`, `ensemble=True`), and regressors. |
| [src/ml/fusion.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/fusion.py) | Calibrated late probability fusion (`weighted_equal`, fold-nested `weighted_nested_cv`, `rule_max_confidence`, `rule_or`). |
| [src/ml/normalization.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/normalization.py) | Strict Trial-1 (`KSS <= 5`) alert-baseline-relative normalization evaluating only held-out post-calibration trials (`Trials 2–3`). |
| [src/ml/feature_selection.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/feature_selection.py) | Fold-only nested `GroupKFold` selection (`SelectKBest`, `logistic_l1`) with per-fold selected-feature audit logs. |
| [src/ml/regression.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/regression.py) | Continuous `pvt_mean_rt_ms` and `pvt_lapse_rate` LOSO regression (`MAE`, `RMSE`, `$R^2$`). |
| [configs/experiments_m53.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/experiments_m53.yaml) & [src/ml/m53_runner.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/m53_runner.py) | Reproducible Module 5.3 experiment configuration and CLI runner (`python -m src.ml.m53_runner`). |

---

## 3. Leakage Safeguards

1. **No Random Window Splitting:** Overlapping `60 s` / `10 s` windows are never split randomly; `evaluate_pipeline_cv` exclusively uses `generate_loso_splits` (primary) and `generate_grouped_kfold_splits` (secondary) grouped by `subject_id`, verified on every run via `verify_split_integrity`.
2. **Fold-Only Stateful Preprocessing:** `SimpleImputer`, `VarianceThreshold`, `StandardScaler`/`RobustScaler`, and optional `SelectKBest` live inside a fresh `sklearn.pipeline.Pipeline` cloned and fit only on `(X_train, y_train)` per fold.
3. **Strict Column Whitelist + Blacklist:** `validate_ml_config` and `prepare_task_dataset` enforce zero overlap between `X.columns` and `forbidden_columns` (all subject/trial/window IDs, timestamps, frame/RR quality counts, KSS columns, and PVT columns).
4. **Target Isolation:** KSS targets and PVT targets are completely isolated in separate task configs; neither appears in `X` when predicting the other.

---

## 4. Module 5.2 Baseline Experiment Results (14-Fold LOSO & 5-Fold GroupedKFold)

Executed via `python -m src.ml`; reproducible outputs saved under gitignored `results/metrics/` (`baseline_comparison.csv`, `baseline_report.json`, `experiment_config_snapshot.yaml`, `per_subject/`) and `results/predictions/`.

### Key Observed Results (14-Fold Subject-Wise LOSO — Primary)
- **`kss_binary` (`1,686` windows / `31` trials / `14` subjects):**
  - Best Dummy (`stratified`): OOF Macro-F1 `0.4615`, Trial-level Macro-F1 `0.2742`.
  - Best Vision-only (`vision_rf`): OOF Macro-F1 `0.5393`, Trial-level Macro-F1 `0.5441`.
  - Best ECG-only (`ecg_logreg`): OOF Macro-F1 `0.5260`, Trial-level Macro-F1 `0.4790`.
  - Multimodal Early Fusion: `multimodal_rbf_svc` reached **OOF Macro-F1 `0.6767`** (`+0.2152` vs best dummy, Trial Macro-F1 `0.6771`), and `multimodal_rf` reached **Trial Macro-F1 `0.7085`** (`22/31` trials correct, OOF Macro-F1 `0.6284`).
- **`pvt_lapse` (`1,961` windows / `36` trials / `14` subjects):**
  - Best Dummy (`stratified`): OOF Macro-F1 `0.5057`.
  - Best Unimodal: `ecg_logreg` (`0.5667`) and `vision_logreg` (`0.5604`).
  - Multimodal Early Fusion (`0.5052–0.5235`) did not beat unimodal linear baselines, indicating higher noise in window-level lapse labels and inter-subject baseline drift across 25 unnormalized features.

---

## 5. Module 5.3 Experiments: Calibration, Fusion, Normalization, Selection, and Regression

Executed via `python -m src.ml.m53_runner` with reproducible outputs saved under gitignored `results/metrics/` (`m53_classification_comparison.csv`, `m53_normalization_comparison.csv`, `m53_regression_comparison.csv`, `m53_selected_features.json`, `m53_report.json`, `m53_config_snapshot.yaml`, `per_subject/`) and `results/predictions/`.

### 5.1 Probability Calibration & Late vs. Early Fusion (14-Fold LOSO)

- **Calibration Compatibility:** Deprecated `SVC(probability=True)` was replaced with `CalibratedClassifierCV(estimator=SVC(...), method="sigmoid", cv=StratifiedKFold(5, shuffle=True, random_state=42), ensemble=True)` inside training folds (zero `FutureWarning` under scikit-learn `1.9.1`). Shuffled stratified ensemble calibration avoided Platt sigmoid inversion seen on subject-ordered overlapping windows under unshuffled `cv=3, ensemble=False`. Native-probability estimators (`LogisticRegression`, `RandomForestClassifier`) are used directly without redundant re-calibration.

| Task | Experiment | Mode | OOF Macro-F1 | OOF Bal-Acc | Subj Mean ± Std F1 | Subj Mean ± Std Bal-Acc | Trial F1 (`31` trials) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `kss_binary` | `dummy_stratified` (M5.2) | Baseline | `0.4615` | `0.4619` | `0.5109 ± 0.0757` | `0.4776 ± 0.0140` | `0.2742` |
| `kss_binary` | `multimodal_rbf_svc` (M5.2) | Early | **`0.6767`** | **`0.6769`** | **`0.6222 ± 0.2984`** | `0.7048 ± 0.1689` | `0.6771` |
| `kss_binary` | `multimodal_rf` (M5.2) | Early | `0.6284` | `0.6283` | `0.6062 ± 0.2622` | `0.6455 ± 0.1265` | **`0.7085`** |
| `kss_binary` | `m53_early_calibrated_rbf_svc` | Early (Cal) | `0.6738` | `0.6741` | `0.6097 ± 0.3209` | **`0.7074 ± 0.1751`** | `0.6452` |
| `kss_binary` | `late_logreg_weighted_equal` | Late (`w=0.5`) | `0.5344` | `0.5348` | `0.5699 ± 0.2398` | `0.6305 ± 0.1318` | `0.4790` |
| `kss_binary` | `late_logreg_rule_max_confidence` | Late (Rule) | `0.5344` | `0.5348` | `0.5699 ± 0.2398` | `0.6305 ± 0.1318` | `0.5141` |
| `kss_binary` | `late_logreg_weighted_nested_cv` | Late (Nested) | `0.4965` | `0.4972` | `0.5217 ± 0.2602` | `0.5745 ± 0.1418` | `0.4423` |
| `kss_binary` | `late_rbf_svc_weighted_equal` | Late (`w=0.5`) | `0.5170` | `0.5189` | `0.5573 ± 0.2228` | `0.5649 ± 0.1955` | `0.4423` |
| `kss_binary` | `late_rf_weighted_equal` | Late (`w=0.5`) | `0.5082` | `0.5132` | `0.5157 ± 0.2324` | `0.5816 ± 0.1257` | `0.4790` |
| `pvt_lapse` | `dummy_stratified` (M5.2) | Baseline | `0.5057` | `0.5064` | `0.4665 ± 0.0512` | `0.5325 ± 0.0545` | — |
| `pvt_lapse` | `ecg_logreg` (M5.2) | Unimodal | **`0.5667`** | `0.5687` | `0.4175 ± 0.1028` | `0.5122 ± 0.0855` | — |
| `pvt_lapse` | `vision_logreg` (M5.2) | Unimodal | `0.5604` | `0.5603` | **`0.4945 ± 0.1256`** | **`0.6013 ± 0.0906`** | — |
| `pvt_lapse` | `late_logreg_rule_or` | Late (`OR`) | `0.5632` | **`0.5757`** | `0.4509 ± 0.1227` | `0.5654 ± 0.0999` | — |
| `pvt_lapse` | `late_logreg_weighted_equal` | Late (`w=0.5`) | `0.5425` | `0.5436` | `0.4468 ± 0.1095` | `0.5694 ± 0.1085` | — |
| `pvt_lapse` | `late_logreg_weighted_nested_cv` | Late (Nested) | `0.5194` | `0.5225` | `0.4148 ± 0.1017` | `0.5348 ± 0.1037` | — |
| `pvt_lapse` | `late_rf_weighted_nested_cv` | Late (Nested) | `0.5110` | `0.5157` | `0.4530 ± 0.1631` | `0.5907 ± 0.1025` | — |
| `pvt_lapse` | `m53_early_calibrated_rbf_svc` | Early (Cal) | `0.4971` | `0.5114` | `0.4166 ± 0.1541` | `0.5694 ± 0.0846` | — |

**Key Takeaways (Fusion & Consistency):**
- On `kss_binary`, joint multimodal early fusion (`0.6738–0.6767`) clearly outperforms all late-fusion variants (`0.4438–0.5344`), demonstrating that cross-modal interactions (facial EAR/PERCLOS/pose combined with ECG HR/HRV in a shared RBF space) carry discriminative structure lost by independent modality heads.
- On `pvt_lapse`, `late_logreg_rule_or` (`0.5632` OOF Macro-F1, `0.5757` OOF balanced accuracy, `864/1,078` lapse windows detected) and `late_logreg_weighted_equal` (`0.5425`) outperform M5.2 multimodal early fusion (`0.5052–0.5235`), but do not exceed unimodal `ecg_logreg` on pooled F1 (`0.5667`) or `vision_logreg` on cross-subject balanced accuracy (`0.6013`, with `12/14` subjects `> 0.50`, vs. `6/14` subjects `> 0.50` for `ecg_logreg` whose pooled score is inflated by inter-subject base rates).
- Fold-nested vision weights (`weighted_nested_cv`) swung sharply (`0.0–1.0` across folds), degrading generalization relative to fixed `w=0.5` in almost every configuration due to inner validation variance across only 13 subjects.

### 5.2 Fold-Only Feature Selection (`select_k_best`, `logistic_l1`)

| Task | Method | OOF Macro-F1 | OOF Bal-Acc | Subj Mean ± Std F1 | Trial F1 | Median Selected Features |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `kss_binary` | `m53_select_k_best` | `0.5678` | `0.5723` | `0.5812 ± 0.2793` | `0.6026` | `25` (range `5–25`; selected `14/14` folds: `ear_mean`, `ear_p10`, `perclos_pct`, `pose_pitch_mean`, `prolonged_closure_pct`) |
| `kss_binary` | `m53_logistic_l1` | `0.6030` | `0.6054` | `0.5724 ± 0.3194` | `0.6392` | `24.5` (`14/14` folds: `blink_count`, `blink_rate_bpm`, `ear_min`, `ear_p10`, `mar_mean`, `mar_std`, `pose_pitch_mean`, `pose_roll_std`, `rmssd_ms`, `rr_mean_ms`) |
| `pvt_lapse` | `m53_select_k_best` | `0.5206` | `0.5207` | `0.4446 ± 0.1146` | — | `25` (`14/14` folds: `ear_mean`, `ear_min`, `mar_std`, `perclos_pct`, `pose_pitch_mean`, `pose_roll_std`, `prolonged_closure_pct`) |
| `pvt_lapse` | `m53_logistic_l1` | `0.5265` | `0.5267` | `0.4515 ± 0.1312` | — | `22.5` (`14/14` folds: `blink_count`, `blink_rate_bpm`, `ear_mean`, `ear_min`, `ear_std`, `mar_std`, `pose_pitch_mean`, `pose_roll_std`, `pose_yaw_mean`, `pose_yaw_std`, `sdnn_ms`, `yawn_count`) |

Feature selection did not surpass full 25-feature multimodal RBF SVC (`kss_binary`) or unimodal linear baselines (`pvt_lapse`), and nested CV usually retained `>= 22` features.

### 5.3 Subject-Baseline-Relative Normalization (10-Subject Alert-Calibrated Cohort)

Strictly using `trial_num == 1` with `KSS <= 5` as an out-of-test alert calibration baseline (`10` eligible subjects `1,2,3,4,5,6,8,10,11,14`; `4` subjects `7,9,12,13` excluded for missing Trial 1 or `KSS > 5`) and evaluating held-out `Trials 2–3` (`n = 1,045` windows, `pvt_lapse`):
- **Vision benefited:** subtracting the subject's Trial-1 mean raised `vision` `logistic_regression` OOF F1 from `0.4590` -> **`0.5191`** and `vision` `rbf_svc` from `0.4864` -> **`0.5214`** (subj Bal-Acc `0.5081` -> `0.5433`), absorbing static inter-subject facial landmark and camera-pose offsets.
- **ECG & Multimodal degraded:** `ecg` `logistic_regression` dropped from `0.5889` -> `0.3981` and `multimodal` `logistic_regression` dropped from `0.5546` -> `0.4108` (`multimodal` `rbf_svc`: `0.5046` -> `0.5220`). Single-trial resting HRV varies substantially across sessions, so subtracting Trial 1 adds baseline noise to ECG ratios. Because Trial 1 is also the only Alert (`0`) class for most subjects in `kss_binary`, baseline-relative normalization cannot be applied without label leakage to KSS classification.

### 5.4 Continuous PVT Regression (14-Fold LOSO, `n = 1,961`)

| Target | Modality | Model | OOF MAE | OOF RMSE | OOF $R^2$ | Subj Mean ± Std MAE |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| `pvt_mean_rt_ms` | Baseline | `dummy_mean` | `88.45` | `142.04` | `-0.0613` | `90.56 ± 50.95` |
| `pvt_mean_rt_ms` | Baseline | `dummy_median` | `82.79` | `144.25` | `-0.0945` | `83.46 ± 59.71` |
| `pvt_mean_rt_ms` | `vision` | `svr_rbf` | **`81.10`** | `141.10` | `-0.0473` | **`81.61 ± 59.13`** |
| `pvt_mean_rt_ms` | `ecg` | `svr_rbf` | `82.45` | **`139.58`** | **`-0.0248`** | `83.49 ± 55.79` |
| `pvt_mean_rt_ms` | `multimodal` | `svr_rbf` | `82.03` | `141.22` | `-0.0490` | `83.08 ± 58.39` |
| `pvt_lapse_rate` | Baseline | `dummy_mean` | `0.1696` | `0.2261` | `-0.0728` | `0.1698 ± 0.0716` |
| `pvt_lapse_rate` | Baseline | `dummy_median` | **`0.1511`** | `0.2302` | `-0.1120` | **`0.1499 ± 0.0978`** |
| `pvt_lapse_rate` | `vision` | **`rf_regressor`** | `0.1525` | **`0.2118`** | **`+0.0589`** | `0.1511 ± 0.0626` |
| `pvt_lapse_rate` | `multimodal` | `rf_regressor` | `0.1652` | `0.2213` | `-0.0274` | `0.1638 ± 0.0690` |

Linear (`ridge_nested`) and ECG-only regressors severely overfit across subjects ($R^2 = -0.045$ to $-0.637$). Only `vision` `rf_regressor` achieved positive out-of-fold variance explained ($R^2 = +0.0589$) on `pvt_lapse_rate`.

---

## 6. Scientifically Defensible Model Recommendations

1. **Subjective Drowsiness (`kss_binary`):** Retain **Module 5.2 multimodal early-fusion `RBF SVC`** (`0.6767` OOF Macro-F1, `0.6771` Trial F1), or use its **Module 5.3 calibrated equivalent `m53_early_calibrated_rbf_svc`** (`0.6738` OOF F1, `0.7074` mean subject balanced accuracy) whenever calibrated risk probabilities are needed; pair with `multimodal_rf` (`0.7085` Trial F1) for trial-level aggregation.
2. **Objective Attention Lapses (`pvt_lapse`):** Prefer **Module 5.2 `vision_logreg`** (`0.5604` OOF Macro-F1, best cross-subject balanced accuracy `0.6013`, exceeding chance on `12/14` subjects), with **`late_logreg_rule_or`** (`0.5632` OOF Macro-F1, `864/1,078` lapses detected) as a high-sensitivity safety screening alternative. Acknowledge high subject variance (`±0.10–0.13` Bal-Acc) across only `14` participants.
3. **Continuous PVT Targets (`pvt_mean_rt_ms`, `pvt_lapse_rate`):** Not recommended for deployment (`R^2 <= +0.0589`). Coarse 60-second window aggregates track sustained drowsiness states better than fine-grained continuous RT prediction.

---

## 7. Module 5.4 Final Model Export & Inference Interface

- Offline full-eligible-data export pipeline implemented in [src/ml/export_final.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/ml/export_final.py), saving versioned `.joblib` models, `model_registry.json`, `feature_schema.json`, and `training_metadata.json` under gitignored `models/final/`.
- Stable inference API and decoupled experimental decision policy (`ALERT` / `WARNING` / `DROWSY` / `INSUFFICIENT_DATA`) implemented in `src/inference/`. Full documentation and Module 6 contract in [docs/module5_4_model_export.md](file:///Users/ishaananandwad/Desktop/DRIVEALERT/docs/module5_4_model_export.md).
