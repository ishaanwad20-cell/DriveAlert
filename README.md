# DriveAlert

**Low-Cost Multimodal Driver Drowsiness Monitoring Prototype**

> **Current Development Status:** **Modules 2–9 Software Complete (Physical Hardware Assembly Pending)**  
> Computer Vision (`src/vision/`), ECG/HRV (`src/ecg/`), Synchronized Dataset Preparation (`src/data/`), ML Experiments & Inference (`src/ml/`, `src/inference/`), Real-Time Integration (`src/realtime/`), Decision & Alert Engine (`src/decision/`), Embedded Protocol, HAL Scaffold & Simulator (`src/embedded/`, `firmware/drivealert/`), and Centralized Fleet Backend & Real-Time WebSocket Service (`src/backend/`) are implemented and verified.  
> **Pending Physical Hardware & UI Modules:** Confirmation of exact ESP32-CAM board variant/GPIO pinout, physical AD8232 hardware validation, and future frontend dashboard / dispatch modules (Modules 10–11).

---

## 1. Project Overview

**DriveAlert** is a low-cost multimodal driver drowsiness monitoring prototype designed to detect early signs of driver fatigue by combining real-time computer vision cues with physiological cardiac indicators. By integrating facial behavior analysis from a camera feed with heart-rate variability (HRV) metrics captured from an AD8232 ECG sensor, DriveAlert aims to achieve more reliable drowsiness detection than single-modality systems and deliver timely hardware alerts via an ESP32 microcontroller.

---

## 2. Problem Statement

Driver fatigue and drowsiness are major contributors to road accidents worldwide. Single-modality detection systems often suffer from environmental or physiological limitations:

- **Vision-only systems** can degrade under poor lighting, harsh shadows, occlusion (e.g., sunglasses), or rapid head movement.
- **Physiological-only systems** can be affected by motion artifacts, individual baseline differences, and delayed onset of single biometric indicators.

A multimodal approach that correlates visual drowsiness markers with autonomic physiological changes (ECG/HRV) provides a stronger, more resilient signal while keeping hardware costs accessible.

---

## 3. Project Objectives

1. Establish a clean, reproducible Python development environment for signal processing, computer vision, and machine learning.
2. Build a **Computer Vision** pipeline to extract ocular, oral, and head-pose drowsiness indicators from video frames.
3. Build a **Physiological Monitoring** pipeline to acquire ECG signals from an AD8232 sensor, detect R-peaks, and extract Heart Rate Variability (HRV) features.
4. Train and evaluate **Machine Learning** classifiers on individual modalities as well as fused multimodal feature sets.
5. Integrate an **ESP32-based embedded alerting unit** (OLED display, buzzer, and vibration motor) to communicate real-time drowsiness states and warnings.

---

## 4. System Architecture

The planned end-to-end processing pipeline is structured as follows:

```text
Camera + AD8232 ECG
        │
        ▼
Signal Acquisition
        │
        ▼
Feature Extraction (Vision Features + ECG/HRV Features)
        │
        ▼
ML Classification (Vision Model & ECG/HRV Model)
        │
        ▼
Multimodal Fusion
        │
        ▼
Drowsiness Decision
        │
        ▼
Embedded Alerts (ESP32 → OLED Display, Buzzer, Vibration Motor)
```

---

## 5. Module Descriptions

### Computer Vision Module (`src/vision/`)
Implemented in Module 2 ([Architecture & Math Details](docs/vision_module.md)):
- **Webcam Capture (`webcam.py`):** Opens the MacBook built-in camera via OpenCV `AVFoundation`, computes rolling FPS, and exits cleanly with `Q`.
- **Face & Landmark Detection (`face_detector.py`):** Uses MediaPipe `FaceLandmarker` Tasks API (`models/face_landmarker.task`) to extract 478 3D facial landmarks and handles missing faces safely.
- **Eye Aspect Ratio (`metrics.py`):** Computes left, right, and average EAR using $\text{EAR} = (\|P_2 - P_6\| + \|P_3 - P_5\|) / (2 \|P_1 - P_4\|)$ with configurable threshold in `configs/vision.yaml` (`0.20–0.25`).
- **Mouth Aspect Ratio & Yawn Indicator (`metrics.py`):** Computes inner-lip MAR with a configurable threshold (`0.50–0.70`) and sustained-duration filtering to avoid flagging normal speech as yawns.
- **Blink Detection (`blink_detector.py`):** State-machine (`OPEN`/`CLOSED`) blink counter requiring eye closure followed by reopening (preventing prolonged closures from counting as multiple blinks) and sliding-window blink rate (blinks/min).
- **PERCLOS (`perclos.py`):** Sliding-window percentage of time eyes are closed across valid face-detected frames, tracking face-detection coverage separately.
- **Head-Pose Estimation (`head_pose.py`):** Estimates pitch, yaw, and roll in degrees via 6-point `cv2.solvePnP` and `cv2.RQDecomp3x3`, rejecting degenerate or unreliable estimates.
- **Real-Time Visualization (`visualizer.py`):** Displays face box, landmarks, 3D head-pose axes, FPS, detection status, and color-coded behavioral indicators.

#### Known Limitations (Module 2)
- Behavioral indicators (low EAR, elevated PERCLOS, sustained high MAR, head tilt) do **not** alone establish that a driver is drowsy, and no labeled-dataset accuracy is claimed.
- Heuristic thresholds (`EAR = 0.23`, `MAR = 0.60`, `PERCLOS = 15%`) are not yet calibrated per individual.
- Landmark stability degrades under low light, harsh backlighting, sunglasses/occlusions, or extreme head turns.
- Head-pose estimation uses approximate pinhole camera intrinsics (`fx = fy = frame_width`) without lens-specific calibration.

### ECG and HRV Module (`src/ecg/`)
Implemented in Module 3 ([ECG Architecture & Math Details](docs/ecg_module.md)):
- **EDF & CSV Signal Loading (`loader.py`):** Loads single-lead ECG waveforms from DROZY `.edf` PSG files (`pyedflib`) or tabular `.csv` captures (`pandas`).
- **Signal Conditioning (`preprocessing.py`):** DC offset removal, zero-phase Butterworth bandpass (`0.5–40 Hz`), and configurable `50/60 Hz` mains notch filter.
- **R-Peak Detection (`r_peak_detector.py`):** Pan-Tompkins-style QRS enhancement (`5–15 Hz` bandpass, derivative, squaring, 150 ms moving integration) with adaptive prominence thresholding and polarity-aware R-peak refinement.
- **HRV Feature Extraction (`hrv.py`):** Physiological RR interval cleaning (`300–2000 ms` + optional local-median outlier filter) and overall/sliding-window `Mean HR`, `Mean RR`, `SDNN`, `RMSSD`, `NN50`, and `pNN50`.
- **CLI (`src/ecg/__main__.py`):** Analyze any EDF or CSV ECG recording via `python -m src.ecg --edf <path>`.

### Machine-Learning Module (`src/models/`, `src/evaluation/`)
Planned responsibilities:
- Dataset preparation, feature engineering, and normalization (`src/data/`).
- Training and evaluating vision-based classifiers.
- Training and evaluating ECG/HRV-based classifiers.
- Model serialization (`joblib`) and performance evaluation (metrics, plots, and predictions saved under `results/`).

### Multimodal Fusion (`src/models/`)
Planned responsibilities:
- Combining complementary features or prediction confidences from the computer vision and ECG/HRV pipelines (feature-level and/or decision-level fusion) to produce a final drowsiness classification decision with reduced false positives and missed detections.

---

## 6. Embedded Hardware Overview

The planned alerting subsystem uses an **ESP32** microcontroller connected to:
- **AD8232 ECG Sensor**: Captures electrical cardiac activity for physiological monitoring.
- **OLED Display**: Displays system status, heart rate / drowsiness state, and diagnostic messages.
- **Buzzer**: Provides an audible alert when drowsiness is detected.
- **Vibration Motor**: Provides tactile haptic feedback to warn the driver.

---

## 7. Software Technology Stack

- **Language:** Python 3.11 (Apple Silicon / macOS)
- **Numerical & Data Processing:** `numpy`, `pandas`
- **Signal Processing & EDF I/O:** `scipy`, `pyedflib`
- **Computer Vision & Landmarks:** `opencv-python`, `mediapipe` (`FaceLandmarker` Tasks API with official Google `face_landmarker.task`)
- **Machine Learning & Serialization:** `scikit-learn`, `joblib`
- **Visualization & Experimentation:** `matplotlib`, `jupyter`
- **Configuration Management:** `pyyaml`
- **Version Control:** Git
- **IDE:** Visual Studio Code

> **Note:** Heavyweight deep-learning training frameworks (TensorFlow and PyTorch) are intentionally excluded. `mediapipe` provides lightweight CPU/XNNPACK facial landmark inference on Apple Silicon.

---

## 8. Project Folder Structure

```text
DriveAlert/
│
├── data/
│   ├── raw/            # Unmodified acquired datasets and raw sensor recordings
│   ├── processed/      # Cleaned and synchronized signals/frames
│   ├── features/       # Extracted vision, ECG/HRV, and fused feature tables
│   └── external/       # Third-party or reference datasets
│
├── notebooks/          # Exploratory data analysis and prototyping notebooks
│
├── src/
│   ├── vision/         # Computer vision feature extraction modules
│   ├── ecg/            # ECG filtering, R-peak detection, and HRV extraction
│   ├── data/           # Data loading, synchronization, and preprocessing
│   ├── models/         # Vision, ECG, and multimodal fusion models
│   ├── evaluation/     # Validation, metrics, and error analysis scripts
│   └── utils/          # Shared helper utilities and configuration loaders
│
├── models/             # Serialized trained model artifacts
│
├── results/
│   ├── metrics/        # Quantitative evaluation reports
│   ├── plots/          # Diagnostic figures and performance curves
│   └── predictions/    # Saved inference outputs
│
├── configs/            # YAML configuration files (e.g., configs/vision.yaml)
├── docs/               # Module-specific architecture and mathematical documentation
├── tests/              # Unit and integration tests
│
├── requirements.txt    # Baseline Python dependencies
├── README.md           # Project documentation
└── .gitignore          # Git exclusion rules
```

---

## 9. Development Environment Setup

### Prerequisites
- macOS (Apple Silicon supported)
- Python 3.11 (recommended via Homebrew: `brew install python@3.11`)
- Git
- Visual Studio Code

### Clone / Navigate to the Project Directory
```bash
cd ~/Desktop/DriveAlert
```

### Create the Virtual Environment
```bash
python3.11 -m venv .venv
```

### Activate the Virtual Environment
On macOS / Linux (`zsh` or `bash`):
```bash
source .venv/bin/activate
```

Verify that Python resolves to the project virtual environment:
```bash
which python
python --version
```

### Install Dependencies
With `.venv` activated:
```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Download the Official Facial Landmark Model (Module 2)
Module 2 uses Google's official MediaPipe `FaceLandmarker` float16 task bundle (`models/face_landmarker.task`) for 478-point 3D facial landmark detection:
```bash
curl -L -o models/face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

### Granting macOS Camera Permissions
1. On first launch, macOS will prompt for camera access for the terminal app or VS Code launching Python. Click **Allow**.
2. To grant or verify access manually: open **System Settings → Privacy & Security → Camera** and enable **Terminal**, **iTerm**, or **Visual Studio Code** (whichever runs `.venv/bin/python`).
3. If macOS previously denied permission and does not re-prompt, reset the camera TCC entry from Terminal:
   ```bash
   tccutil reset Camera
   ```

### Running the Computer Vision Monitor (Module 2)
With `.venv` activated from the project root:
```bash
python -m src.vision --config configs/vision.yaml
```
Press **`Q`** (or close the window) to exit cleanly.

### Running Unit Tests
```bash
python -m unittest discover -s tests -v
```

---

## 10. Current Development Status

- **Phase 1 — Software Environment Setup:** **Complete**
  - Project directory structure, `.venv` (Python 3.11.14), `requirements.txt`, `.gitignore`, and Git repository established.
- **Module 2 — Computer Vision Development:** **Complete**
  - Modular webcam capture, MediaPipe `FaceLandmarker` detection, EAR, MAR/yawn detection, blink state machine & rate, sliding-window PERCLOS, `solvePnP` head pose, OpenCV live HUD, YAML config (`configs/vision.yaml`), documentation (`docs/vision_module.md`), and synthetic unit tests (`tests/`) implemented and verified.
- **Module 3 — ECG & HRV Signal Processing:** **Complete & Verified on DROZY**
  - Modular EDF/CSV ECG loading, bandpass/notch preprocessing, overlapping-window adaptive R-peak detection, RR cleaning, time-domain HRV (`Mean HR`, `SDNN`, `RMSSD`, `pNN50`), YAML config (`configs/ecg.yaml`), documentation (`docs/ecg_module.md`), unit tests (`tests/test_ecg_pipeline.py`), and batch verification across all 36 DROZY `.edf` recordings completed.
- **Module 4 — Dataset Preparation & Feature Extraction:** **Complete & Verified on DROZY**
  - Trial indexing (`drozy_index.py`), timestamp/EDF/PVT sync validation (`sync.py`), synchronized 60s/10s multimodal feature extraction (`feature_extractor.py`), and leakage-free subject-wise LOSO/GroupedKFold splitting (`splits.py`) implemented ([Module 4 Plan & Results](docs/module4_plan.md)).
  - Extracted `1,980` windows (`1,961` `quality_ok`, `19` rejected in `6-1`) across all `36` DROZY trials.
- **Modules 5.1–5.4 — ML Pipeline, Experiments, Model Export & Inference Interface:** **Complete & Verified**
  - Leakage-safe LOSO/GroupedKFold pipeline (`src/ml/`), Module 5.2 baseline & Module 5.3 advanced fusion/calibration/normalization/selection/regression experiments ([Module 5 Plan](docs/module5_plan.md)), and Module 5.4 model export + SHA-256 verified `src/inference/` API ([Model Export & Feature Contract](docs/module5_4_model_export.md)).
- **Module 6 — Real-Time Multimodal Integration:** **Complete (Replay-Verified)**
  - Concurrent `CameraWorker` (`src/vision/`) + `ECGWorker` (`src/ecg/` serial & EDF/CSV replay adapters), monotonic `60 s`/`10 s` rolling buffers, Module 4 feature-compatible `WindowBuilder`, Module 5.4 `RealtimeInferenceEngine`, and optional OpenCV telemetry dashboard (`src/realtime/`, `configs/realtime.yaml`, [Module 6 Architecture](docs/module6_realtime_integration.md)).
- **Module 7 — Multimodal Fusion, Fatigue Decision Engine & Alert Management:** **Complete (Replay-Verified)**
  - Isolated quality gate (`QualityGate`), task- and margin-preserving `EvidenceFusion`, timestamp-aware EMA/hysteresis `TemporalFilter`, hardware-agnostic `AlertManager` (`INFO`/`WARNING`/`HIGH_PRIORITY`/`SYSTEM` + `HardwareAlertCue`), JSONL `DecisionEventLogger`, and Module 6 callback integration (`src/decision/`, `configs/decision.yaml`, [Module 7 Architecture](docs/module7_decision_engine.md)).
- **Module 8 — Embedded Deployment & Hardware Integration Preparation:** **Software & Simulator Complete (Physical Hardware Pending)**
  - Board-agnostic C++ HAL scaffold (`firmware/drivealert/`, zero guessed GPIOs), `v=1` JSON serial protocol compatible with Module 6 `SerialECGAdapter`, `AlertBridge`, bidirectional `EmbeddedDeviceClient` / `EmbeddedDeviceManager`, and host-side `SimulatedEmbeddedDevice` (`src/embedded/`, `configs/embedded.yaml`, [Module 8 Architecture](docs/module8_embedded_architecture.md)). Physical ESP32-CAM board verification, wiring, and AD8232 bench tests remain pending.
- **Module 9 — Centralized Fleet Backend & Real-Time Communication:** **Complete & Verified**
  - FastAPI REST API + SQLAlchemy ORM (`drivers`, `devices`, `monitoring_sessions`, `monitoring_events`, `alerts`), `/ws/fleet` multi-client WebSocket broadcaster, manager-authorized alert acknowledge/resolve workflow, non-blocking Module 6/7/8 integration adapters, and multi-device fleet simulator (`src/backend/`, `configs/backend.yaml`, [Module 9 Fleet Backend](docs/module9_fleet_backend.md)).
- **Next Planned Modules:** Physical hardware bring-up (once ESP32-CAM variant is confirmed) and future fleet dashboard/dispatch modules.
