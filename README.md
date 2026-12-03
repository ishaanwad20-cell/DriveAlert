# DriveAlert

**Low-Cost Multimodal Driver Drowsiness Monitoring Prototype**

> **Current Development Status:** **Phase 1 — Software Environment Setup (In Progress / Foundation Established)**  
> No computer vision pipelines, ECG processing algorithms, machine-learning models, or ESP32 firmware have been implemented or trained yet. The system is not yet operational.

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
Planned responsibilities:
- Face detection and facial landmark detection.
- **Eye Aspect Ratio (EAR)** calculation for blink and eye-closure tracking.
- **Mouth Aspect Ratio (MAR)** calculation for yawn detection.
- **Percentage of Eye Closure (PERCLOS)** over sliding time windows.
- **Blink rate** estimation.
- **Head-pose estimation** (pitch, yaw, roll) to detect nodding or distraction.

### ECG and HRV Module (`src/ecg/`)
Planned responsibilities:
- ECG signal acquisition from the **AD8232** single-lead heart rate monitor.
- Signal filtering, baseline wander removal, and noise reduction.
- **R-peak detection** and **RR interval** extraction.
- **Heart Rate Variability (HRV)** feature extraction, including time-domain metrics such as **RMSSD**, **SDNN**, and **mean heart rate**.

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
- **Signal Processing:** `scipy`
- **Computer Vision:** `opencv-python`
- **Machine Learning & Serialization:** `scikit-learn`, `joblib`
- **Visualization & Experimentation:** `matplotlib`, `jupyter`
- **Configuration Management:** `pyyaml`
- **Version Control:** Git
- **IDE:** Visual Studio Code

> **Note:** Heavyweight frameworks (such as MediaPipe, TensorFlow, or PyTorch) are intentionally excluded during Phase 1 and will be evaluated in later phases when specific modeling and landmark requirements are finalized.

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
├── configs/            # YAML configuration files for experiments and hardware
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

---

## 10. Current Development Status

- **Phase 1 — Software Environment Setup:** **Complete / Active Milestone**
  - Project directory structure established.
  - Isolated Python 3.11 virtual environment (`.venv`) configured.
  - Baseline scientific, vision, and ML dependencies listed in `requirements.txt`.
  - Git repository initialized with `.gitignore` and project documentation (`README.md`).
- **Next Planned Phase (Phase 2):** Individual hardware component testing (camera capture verification, AD8232 ECG signal acquisition, and ESP32 peripheral interfacing).
