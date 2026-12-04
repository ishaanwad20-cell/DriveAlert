# DriveAlert — Module 6: Real-Time Multimodal Integration

> **Status:** **Module 6 Complete (Host-Based Real-Time Backend & Replay Verified).**  
> **Hardware Disclosure:** MacBook webcam hardware (`WebcamCapture`) could not be opened inside the headless sandbox due to macOS TCC Camera access restrictions (`OpenCV: camera access has been denied`), and physical AD8232/ESP32 serial hardware is not connected (`pyserial` not installed in `.venv`). Full multi-threaded live integration was verified end-to-end using deterministic DROZY `.mp4` + `.edf` replay and synthetic fixtures; physical webcam & AD8232 serial verification must be executed on the local macOS host terminal with hardware attached.  
> **Safety Boundary:** Experimental DROZY-trained proxy output (`14` subjects only); not a validated driver-fatigue monitor or automotive/medical system.

---

## 1. System Architecture & Threading Design

Module 6 (`src/realtime/`) implements a host-based, decoupled multi-threaded architecture reusing Modules 2, 3, 4 definitions, and 5.4 inference without modifying upstream modules:

```text
Webcam / VideoReplay ──▶ CameraWorker (Thread) ──▶ VisionRollingBuffer (90s lock-guarded)
                                                            │
                                                            ▼
Serial / EDF/CSV Replay ─▶ ECGWorker (Thread) ──▶ ECGRollingBuffer (90s lock-guarded)
                                                            │
                                                            ▼
                                     MultimodalSynchronizer (60s window / 10s step / 60s warmup)
                                                            │
                                                            ▼
                                            WindowBuilder (Exact M4 Vision + M3 ECG/HRV)
                                                            │
                                                            ▼
                                            FeatureAdapter (M5.4 feature_schema.json check)
                                                            │
                                                            ▼
                                     RealtimeInferenceEngine (Module 5.4 DriveAlertPredictor)
                                                            │
                                                            ▼
                                  RealtimePredictionOutput ──▶ Callbacks (Module 7 Decision Layer)
```

### Thread Safety & Memory Bounds
- **`VisionRollingBuffer` & `ECGRollingBuffer`** ([src/realtime/buffers.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/buffers.py)): Protected by `threading.RLock`, bounded by both time retention (`90.0 s`) and hard element limits (`4,500` vision frames, `90,000` ECG samples). Out-of-order samples are binary-inserted in monotonic order (`bisect_left`), duplicate timestamps are dropped (`duplicate_count`), and expired entries are rejected (`dropped_stale_count`).
- **Sensor Isolation:** `CameraWorker` and `ECGWorker` run in independent daemon threads and never block each other. Bounded `preview_queue` (`maxsize=8`) drops old GUI frames without delaying landmark detection. Disconnection or packet timeout sets `SensorHealthStatus.UNAVAILABLE` / `DEGRADED` on that worker alone.

---

## 2. Camera Acquisition (`CameraWorker`)

Implemented in [src/realtime/camera_worker.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/camera_worker.py):
- Reuses Module 2's `WebcamCapture`, `FaceLandmarkDetector` (`MediaPipe Tasks` `models/face_landmarker.task`), `compute_ear`, `compute_mar`, `BlinkDetector`, `YawnDetector`, `PERCLOSCalculator`, and `HeadPoseEstimator` directly.
- Applies optional CLAHE contrast fallback on low-light/NIR frames (`camera.use_clahe_fallback: true`) matching Module 4.
- Missing faces, occlusion, or degenerate head pose emit explicit `face_detected=False` / `None` measurements (never `0.0`).
- Supports both live webcam (`source_mode: "webcam"`, MacBook index `0` default via AVFoundation) and recorded video (`source_mode: "video_replay"` via `VideoReplaySource`).

---

## 3. ECG Acquisition (`ECGWorker` & Input Adapters)

Implemented in [src/realtime/ecg_worker.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/ecg_worker.py):
- **`SerialECGAdapter`:** Configurable serial driver (`port`, `baud_rate`, `packet_format` in `{"value_per_line", "timestamp_value_csv", "json_line"}`, `channel`, `timestamp_unit`, `adc_saturation_min/max`, `flatline_std_epsilon`). Makes zero hardcoded COM port, ESP32 board, or GPIO pin assumptions; raises clear `ECGAcquisitionError` if `port` is unset, hardware is unplugged, or `pyserial` is not installed.
- **`ReplayECGAdapter`:** Deterministic replay over Module 3 `.edf` (`load_edf_ecg`), `.csv` (`load_csv_ecg`), or in-memory `ECGRecording` chunks paced at configurable `playback_speed` (`1.0` = real-time, `>1.0` = accelerated replay, `0.0` = unthrottled synchronous tests).
- **Artifact Detection:** Tracks ADC saturation/clipping fraction (`saturated_fraction`) and flatline conditions (`std <= flatline_std_epsilon`).

---

## 4. Buffering, Synchronization & Exact Feature Compatibility

Implemented in [src/realtime/synchronizer.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/synchronizer.py), [src/realtime/window_builder.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/window_builder.py), and [src/realtime/feature_adapter.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/feature_adapter.py):
- **Sliding Window Defaults:** `window_duration_sec = 60.0`, `step_interval_sec = 10.0`, `warmup_sec = 60.0` (configurable in [configs/realtime.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/realtime.yaml)). Windows never emit prematurely during warm-up (`PipelineStatus.WARMING_UP`).
- **Staleness & Coverage Gates:** Rejects windows with `staleness > 3.0 s`, `face_detection_pct < 70.0%`, `ecg_coverage_pct < 70.0%`, `ecg_flatline`, `ecg_saturated_pct >= 20%`, `valid_rr_count < 20`, or high ectopic rejection (`> 40%`) as `PipelineStatus.INSUFFICIENT_DATA` rather than forcing predictions.
- **Module 4 Feature Parity (`25` features):**
  - **Vision (`19` features):** `ear_mean`, `ear_std`, `ear_min`, `ear_p10`, `mar_mean`, `mar_std`, `mar_max`, `yawn_count`, `blink_count`, `blink_rate_bpm` (`blink_count * 60.0 / window_sec`), `prolonged_closure_pct`, `perclos_pct`, `pose_pitch_mean`, `pose_pitch_std`, `pose_yaw_mean`, `pose_yaw_std`, `pose_roll_mean`, `pose_roll_std`, `pose_valid_pct`.
  - **ECG / HRV (`6` features via uniform resampling + Module 3 `preprocess_ecg` → `detect_r_peaks` → `compute_hrv_metrics`):** `hr_mean_bpm`, `rr_mean_ms`, `sdnn_ms`, `rmssd_ms`, `nn50_count`, `pnn50_pct`.
  - Verified on DROZY trial `1-1` (`1-1.mp4` + `1-1.edf`): reproduced `hr_mean_bpm = 55.1507`, `rr_mean_ms = 1087.9282`, `sdnn_ms = 109.8782`, `rmssd_ms = 119.9515`, `nn50_count = 35`, `pnn50_pct = 68.6275`, and `valid_rr_count = 52` matching `data/features/drozy_windows_60s_10s.csv` row `0`.

---

## 5. Inference Integration & Structured Output

Implemented in [src/realtime/inference_engine.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/inference_engine.py):
- Consumes Module 5.4 `DriveAlertPredictor` directly without duplicating `joblib`/sklearn code.
- Supports all 5 exported registry models: `kss_multimodal_calibrated` (default probability demo), `kss_multimodal_rbf_svc` (exposes `decision_margin` with `probabilities: null`), `kss_multimodal_rf`, `pvt_vision_logreg`, and `pvt_late_fusion_logreg` (optional missing-modality unimodal fallback via `allow_missing_modality_fallback`).
- Emits explicit `PipelineStatus` states: `WARMING_UP`, `PROCESSING`, `INSUFFICIENT_DATA`, `SENSOR_UNAVAILABLE`, `INFERENCE_ERROR`, `PREDICTION_READY`.

### Monitoring Dashboard ([src/realtime/monitor.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/monitor.py))
Displays live camera feed + Module 2 landmark HUD, EAR trend sparkline, ECG waveform sparkline, face coverage / valid RR counts, PERCLOS / Blink rate / HR / RMSSD / SDNN, warm-up countdown, prediction label + clearly distinguished probability vs. decision margin, and inference latency (`ms`). Does not trigger buzzer/vibration alerts (deferred to Module 7).

---

## 6. Running Instructions & Module 7 Integration

```bash
# Headless deterministic DROZY dual-replay (4x speed for 17s -> emits win-00001 JSON)
MPLCONFIGDIR=/tmp/mpl_cache .venv/bin/python -m src.realtime \
  --headless --playback-speed 4.0 --duration 17.0 \
  --video-replay data/external/drozy/raw/videos_i8/1-1.mp4 \
  --ecg-replay data/external/drozy/raw/psg/1-1.edf

# Local OpenCV GUI monitor with live webcam + serial ECG hardware (requires macOS Camera TCC + pyserial + connected port)
MPLCONFIGDIR=/tmp/mpl_cache .venv/bin/python -m src.realtime \
  --config configs/realtime.yaml --serial-port /dev/cu.<your_device>
```

### Module 7 Consumption Interface
Module 7 attaches downstream alert/temporal smoothing logic via `RealtimePipeline.register_callback(handler)` without touching acquisition or ML code:

```python
from src.realtime import RealtimePipeline, RealtimePredictionOutput, PipelineStatus

def module7_handler(out: RealtimePredictionOutput) -> None:
    if out.status == PipelineStatus.PREDICTION_READY:
        # Consume out.prediction, out.quality, out.modalities, and out.timestamp
        pass

pipeline = RealtimePipeline(on_prediction=module7_handler)
```

---

## 7. Known Hardware & Model Limitations

1. **Physical AD8232/ESP32 Hardware Unverified:** No physical serial ECG device or `pyserial` dependency is attached in the current host environment; serial acquisition has been tested up to explicit port/import error guards.
2. **Headless Sandbox Camera TCC Denial:** Live AVFoundation webcam capture must be launched from an interactive macOS Terminal / VS Code process granted Camera access.
3. **Proxy Target Limits:** KSS models predict repeated trial-level subjective reports and PVT models predict laboratory reaction-time lapses over `14` DROZY participants; neither is clinically or automotively certified.
