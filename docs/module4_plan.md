# DriveAlert — Module 4 Plan: Dataset Preparation & Synchronized Feature Extraction

> **Scope:** Preparation and engineering specification for Module 4 using the locally verified **DROZY** dataset (`data/external/drozy/raw/`). No ML model training is performed in this phase.

---

## 1. Verified Local Dataset Inventory & Missing Data

All extracted DROZY core files in `data/external/drozy/raw/` were verified directly:

| Component | Verified Count / Details | Notes & Limitations |
| :--- | :--- | :--- |
| **PSG Recordings (`psg/*.edf`)** | **36 / 36** readable (`512 Hz`) | 11 channels (`Fz`, `Cz`, `C3`, `C4`, `Pz`, `Cam-Sync`, `PVT`, `EOG-V`, `EOG-H`, `EMG`, `ECG`; `1-1` and `2-1` also include `Oz`). Missing trials from original ULg dataset: `7-1` (not held) and `9-1, 10-2, 12-2, 12-3, 13-3` (lost in ULg backup). |
| **NIR Videos (`videos_i8/*.mp4`)** | **36 / 36** readable (`512×424`, 8-bit) | 20 videos at `30.0 fps`; 16 videos at `15.0 fps` (dark-room trials 2 & 3 of subjects 1–8). |
| **Frame Timestamps (`timestamps/*.txt`)** | **36 / 36** files | `[Y, M, D, h, m, s, ms, elapsed_ms]` per frame (~600 s per trial). |
| **Interpolation Indices (`interpIndices/*.txt`)** | **36 / 36** files | 18,000-line uniform 30 Hz reference map for dropped frames. |
| **PVT Reaction Times (`pvt-rt/*.csv`)** | **36 / 36** files | Line 1 = trial start timestamp; remaining lines = `stimulus_ts;response_ts`. |
| **KSS Scores (`KSS.txt`)** | **14 × 3** matrix (36 valid trials) | Values `2–9` across valid trials (`0` placeholder for missing `7-1`). |
| **Camera Intrinsics (`kinect-intrinsics.yaml`)** | **1** file | Kinect v2 intrinsics and distortion nodes (`k`, `p`). |
| **Automatic Landmarks (`annotations-auto/`)** | **17 / 72** files (`55` missing) | `DROZY.zip` closed at `1.62 GB` near `13-2-s2.txt`. Trials `2-*` through `9-*`, `13-2`, `14-*`, and partial `11-*/12-*` lack precomputed `annotations-auto` files. |

### Handling Missing `annotations-auto/` Files
Because 55 of 72 `annotations-auto/` files are absent, Module 4 **must not** rely on `annotations-auto/`. Instead, facial landmarks will be extracted uniformly across all 36 `videos_i8/*.mp4` files using Module 2's `FaceLandmarkDetector` (MediaPipe `FaceLandmarker`, 478 landmarks).
- **Verified NIR Compatibility:** Spot checks on daytime (`1-1.mp4`, `3-1.mp4`) and dark-room (`1-2.mp4`) DROZY NIR videos showed `10/10` detection with `min_face_detection_confidence=0.25` (with optional CLAHE contrast enhancement fallback if raw detection fails on dark frames).
- **Camera Intrinsics:** `HeadPoseEstimator` can optionally load `kinect-intrinsics.yaml` for `512×424` projection instead of generic webcam intrinsics.

---

## 2. Synchronization & Labeling Caveats

### Synchronization Strategy
1. **Do NOT assume constant 30 fps:** 16 of 36 videos run at `15 fps`, and frame drops occur in all videos. Every video frame index $i$ must be mapped to real elapsed seconds using `timestamps/<trial>.txt` (column 8: `elapsed_ms / 1000.0`).
2. **EDF-to-Video Alignment:** The `.edf` header `start_datetime` aligns to the `pvt-rt` header timestamp (`yyyy-mm-dd_hh.mm.ss.mmm`) and `timestamps/*.txt` start time, and `Cam-Sync` + `PVT` square-wave channels inside `.edf` provide hardware-level verification of frame/stimulus timing at `512 Hz`.
3. **Common Time Axis:** Both vision frame metrics and ECG R-peak timestamps will be indexed in **trial elapsed seconds** `[0.0, 600.0]` before window aggregation.

### Labeling Limitations (Do NOT Assume Continuous KSS)
- **Pre-Trial KSS (`KSS.txt`):** Only **one** subjective score (1–9) was collected before each 10-minute PVT trial. KSS is **not** continuous or time-varying within a trial; assigning a trial's KSS to all 60-second windows is weak supervision and assumes approximate state stability across the 10-minute test.
- **PVT Event Labels (`pvt-rt/*.csv`):** Stimulus/response events occur at random `2–10 s` inter-stimulus intervals (roughly 6–10 stimuli per 60-second window). Window-local PVT reaction times (`mean_rt_ms`, `lapse_count` for `RT >= 500 ms`) provide an objective, time-localized vigilance target alongside trial-level KSS.

---

## 3. Windowing & Quality Control Strategy

- **Window Geometry:** `60.0 s` sliding windows with `10.0 s` step (`~55` windows per 600-second trial; up to `~1,980` windows across 36 trials).
  - Aligns directly with Module 2 `perclos.window_sec = 60.0` and Module 3 `hrv.window_sec = 60.0`.
- **Quality Gates (Never Fabricate Imputed Values):**
  - Track `face_present_pct` (fraction of frames in window with valid landmark detection) and `valid_rr_count` / `rejected_rr_count` from Module 3.
  - Flag windows with `face_present_pct < 70.0%` or `valid_rr_count < 20` (for example, noisy intervals in `6-1.edf`) via `quality_ok = False` so downstream ML experiments can filter cleanly without silent data corruption.

---

## 4. Subject-Wise Splitting (Preventing Data Leakage)

Adjacent `10 s`-stepped windows overlap by `50 s`, and trials from the same person share baseline facial geometry and resting HRV. Splitting randomly by window or trial would cause severe data leakage.

- **Mandatory Rule:** All splits must be grouped strictly by `subject_id` (`1..14`).
- **Primary Evaluation Protocol:** **Leave-One-Subject-Out (LOSO)** 14-fold cross-validation (`train = 13 subjects`, `test = 1 subject`), matching the protocol in Massoz et al. (WACV 2016), with an inner `GroupKFold` over the 13 training subjects for hyperparameter tuning.
- **Alternative Fast Holdout / Grouped 5-Fold:** Deterministic `GroupKFold(n_splits=5)` (or `StratifiedGroupKFold` grouped by `subject_id` and stratified by trial binary KSS) when running rapid ablations.

---

## 5. Proposed Feature & Label Schema

Target output table: `data/features/drozy_windows_60s_10s.csv` (gitignored).

| Group | Columns |
| :--- | :--- |
| **Identifiers & Quality** | `subject_id`, `trial_num`, `trial_id`, `window_idx`, `start_sec`, `end_sec`, `video_fps`, `n_video_frames`, `face_present_pct`, `valid_rr_count`, `rejected_rr_count`, `quality_ok` |
| **Vision Features (Module 2)** | `ear_mean`, `ear_std`, `ear_min`, `ear_p10`, `mar_mean`, `mar_std`, `mar_max`, `yawn_count`, `blink_count`, `blink_rate_bpm`, `prolonged_closure_pct`, `perclos_pct`, `pose_pitch_mean`, `pose_pitch_std`, `pose_yaw_mean`, `pose_yaw_std`, `pose_roll_mean`, `pose_roll_std`, `pose_valid_pct` |
| **ECG / HRV Features (Module 3)** | `hr_mean_bpm`, `rr_mean_ms`, `sdnn_ms`, `rmssd_ms`, `nn50_count`, `pnn50_pct` |
| **Labels (Separate Targets)** | `kss_raw` (`1–9`), `kss_binary` (`1` if `kss_raw >= 7` else `0` for `<= 5`, `NaN`/excluded for `6` or separate `>= 6` experiment), `kss_3class` (`0: <=4`, `1: 5-6`, `2: >=7`), `pvt_stim_count`, `pvt_mean_rt_ms`, `pvt_median_rt_ms`, `pvt_lapse_count`, `pvt_lapse_flag` |

---

## 6. Planned Module 4 Code Structure (`src/data/`)

```text
src/data/
├── __init__.py
├── drozy_index.py       # Discover valid trials, parse KSS.txt, pvt-rt/*.csv, timestamps/*.txt
├── sync.py              # Map frame indices to elapsed_sec and verify EDF Cam-Sync / start alignment
├── feature_extractor.py # Batch-extract synchronized 60s/10s vision + ECG/HRV feature rows
└── splits.py            # Deterministic subject-wise LOSO and Grouped K-Fold split definitions
```
