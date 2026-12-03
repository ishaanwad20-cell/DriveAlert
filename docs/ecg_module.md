# DriveAlert Module 3 — ECG & HRV Signal Processing

> **Scope Notice:** Module 3 implements raw ECG loading (`.edf` and `.csv`), signal conditioning, QRS/R-peak detection, RR-interval filtering, and time-domain HRV feature extraction (`Mean HR`, `Mean RR`, `SDNN`, `RMSSD`, `NN50`, `pNN50`).

---

## 1. Architecture Overview

```text
load_edf_ecg / load_csv_ecg (src/ecg/loader.py)
   │  ECGRecording (signal, fs, timestamps)
   ▼
preprocess_ecg (src/ecg/preprocessing.py)
   │  DC removal + zero-phase Butterworth bandpass (0.5–40 Hz) + optional 50/60 Hz notch
   ▼
detect_r_peaks (src/ecg/r_peak_detector.py)
   │  5–15 Hz QRS bandpass -> derivative -> squaring -> 150 ms MWI -> adaptive peak find -> local R-peak snap
   ▼
filter_rr_intervals & compute_hrv_metrics / compute_windowed_hrv (src/ecg/hrv.py)
   │  Mean HR, Mean RR, SDNN, RMSSD, NN50, pNN50
   ▼
ECGProcessor (src/ecg/pipeline.py) & CLI (src/ecg/__main__.py)
```

---

## 2. Module Responsibilities

| File | Responsibility |
| :--- | :--- |
| `src/ecg/config.py` | Loads and validates `configs/ecg.yaml` into typed dataclasses. |
| `src/ecg/loader.py` | Loads ECG waveforms from `.edf` PSG files (`pyedflib`) or `.csv` files (`pandas`). |
| `src/ecg/preprocessing.py` | Applies DC offset removal, zero-phase Butterworth bandpass (`sosfiltfilt`), and optional `iirnotch` mains-hum filtering. |
| `src/ecg/r_peak_detector.py` | Pan-Tompkins-style QRS enhancement, adaptive prominence peak detection with 300 ms refractory period, and polarity-aware R-peak refinement. |
| `src/ecg/hrv.py` | Physiological RR interval cleaning (`300–2000 ms` + optional local median outlier filter) and overall/sliding-window time-domain HRV calculation. |
| `src/ecg/pipeline.py` | Orchestrates end-to-end EDF/CSV ECG processing and sliding-window HRV extraction. |
| `src/ecg/__main__.py` | CLI entry point (`python -m src.ecg --edf <path>` or `--csv <path>`). |

---

## 3. Time-Domain HRV Metrics

Given $N$ cleaned RR intervals $\{RR_1, \dots, RR_N\}$ in milliseconds:

- **Mean RR (ms):** $\overline{RR} = \frac{1}{N}\sum_{i=1}^{N} RR_i$
- **Mean HR (bpm):** $\text{HR} = \frac{60000}{\overline{RR}}$
- **SDNN (ms):** Sample standard deviation of RR intervals ($\text{ddof}=1$)
- **RMSSD (ms):** $\sqrt{\frac{1}{N-1}\sum_{i=1}^{N-1} (RR_{i+1} - RR_i)^2}$
- **pNN50 (%):** Percentage of successive RR differences $|RR_{i+1} - RR_i| > 50\text{ ms}$
