# DriveAlert — Module 10.6 End-to-End Validation & Integration Hardening Plan

**Generated before Stage 2–5 changes**  
**Scope:** Full-system audit and validation across Modules 1–10.5 (`src/`, `configs/`, `firmware/`, `frontend/`, `tests/`).

---

## 1. Repository & Architecture Baseline

- **Git Branch:** `main` (latest commit `9857527`: Module 9 fleet backend; working tree adds untracked Module 10.5 files: `configs/local_bridge.yaml`, `src/local_bridge/`, `tests/test_module10_5_local_bridge.py`, and `frontend/`).
- **End-to-End Data Flow Map:**

```text
[Browser /driver-console]
  ├── Local getUserMedia() ──▶ <video muted autoPlay playsInline> (Local Preview Only)
  └── Canvas JPEG @ 10 FPS ──▶ ws://127.0.0.1:8765/ws/camera (Pair Token + Origin Check)
                                      │
                                      ▼
                        [src/local_bridge/]
                          ├── LocalCameraBridgeServer (127.0.0.1, max 1 conn, 1 MB/1280x720)
                          ├── BoundedCameraFrameQueue (maxsize=5, seq & ts monotonic)
                          └── BridgeFrameSource (Module 6 FrameSource adapter)
                                      │
                                      ▼
    [Serial / Replay ECG] ──▶ [Module 6: RealtimePipeline]
      (Module 3 / 8)            ├── CameraWorker ──▶ Module 2 EAR/MAR/PERCLOS/Blink/Pose ──▶ VisionRollingBuffer
                                ├── ECGWorker    ──▶ Module 3 Filter/R-peak/HRV           ──▶ ECGRollingBuffer
                                ├── MultimodalSynchronizer (60s window / 10s step / 60s warmup)
                                └── RealtimeInferenceEngine (Module 5.4 joblib SHA-256 models)
                                      │
                                      ▼ RealtimePredictionOutput
                        [Module 7: FatigueDecisionEngine]
                          ├── QualityGate (staleness >15s, >=70% face, >=20 RR, no flatline)
                          ├── EvidenceFusion (preserves KSS/PVT & calibrated prob vs SVC margin)
                          ├── TemporalFilter (EMA alpha=0.45, persistence >=2/3, hysteresis)
                          └── AlertManager (INFO / WARNING / HIGH_PRIORITY / SYSTEM)
                                      │
                                      ▼ DecisionEvent (Compact derived metadata ONLY — zero raw media)
                        [Module 9: FastAPI + SQLAlchemy Backend]
                          ├── POST /api/monitoring/events (idempotent event_id)
                          ├── REST (/api/drivers, /devices, /sessions, /alerts, /health)
                          └── WS /ws/fleet (broadcasts events, alerts, session/device/driver state)
                                      │
                                      ▼
                        [Module 10: Fleet Dashboard & Driver Console (React + TS + Vite)]
                          ├── /overview (REST snapshot + WS updates + 30s fallback poll)
                          ├── /drivers & /devices (CRUD, registration, assignment)
                          ├── /monitoring & /events (Live sessions/events + REST ack/resolve)
                          └── /driver-console (Local preview + Local Bridge + M6/7/9 transparency)
```

---

## 2. Verification Status & Provenance Classification (Pre-Validation Audit)

| Component | Current Verification Evidence | Requires Hardware / Browser Confirmation |
|---|---|---|
| **Module 2 (`src/vision/`)** | Synthetic tests + DROZY `.mp4` replay | Live browser/macOS physical webcam interactive run |
| **Module 3 (`src/ecg/`)** | Synthetic EDF/CSV tests + all 36 DROZY `.edf` recordings | Physical AD8232 electrode acquisition (battery-isolated only) |
| **Module 4 (`src/data/`)** | Full 36-trial DROZY sync & `1,961` clean windows | — |
| **Module 5.1–5.4 (`src/ml/`, `src/inference/`)** | 14-subject LOSO/GroupedKFold + SHA-256 exported `models/final/` | External multi-driver prospective generalization |
| **Module 6 (`src/realtime/`)** | DROZY `.mp4`+`.edf` replay (`hr_mean_bpm`, `sdnn_ms`, `rmssd_ms` parity) | Live simultaneous physical webcam + serial AD8232 run |
| **Module 7 (`src/decision/`)** | Replay-integrated & synthetic temporal/fusion/alert tests | Real human-factors threshold calibration |
| **Module 8 (`src/embedded/`, `firmware/`)** | Bidirectional protocol, fault injection, `SimulatedEmbeddedDevice` | Unconfirmed `ESP32-CAM + Base` pinout, Vref, ADC calibration, C++ build/flash |
| **Module 9 (`src/backend/`)** | `TestClient` SQLite + `/ws/fleet` multi-client + Node WS + fleet sim | PostgreSQL deployment & multi-host TLS stress test |
| **Module 10.1–10.5 (`frontend/`, `src/local_bridge/`)** | `tsc`, Vite build, Node mocked tests, loopback WS Python test | Real browser interactive `getUserMedia()` + local bridge DOM test |

---

## 3. Initial Audit Findings & Candidate Hardening Items

1. **Stale Derived Vision Metrics on Camera Disconnect (`src/local_bridge/runner.py`):**
   - `build_derived_status()` currently reads the last `VisionObservation` near `cam_status.last_monotonic_sec` even after `cam_status.connected` flips to `False` (`last_error` set), AND `RealtimePipeline.build_status_snapshot()` reports `WARMING_UP` while `warmup_remaining_sec > 0` even if the camera disconnected.
   - **Hardening Target:** When `not cam_status.connected` and an acquisition timeout/error occurred, report `vision_pipeline_status = "SENSOR_UNAVAILABLE"` and clear `face_detected` / `derived_metrics` to `None` so stale biometrics are never displayed as active.
2. **Multimodal Wiring Extensibility (`src/local_bridge/runner.py`):**
   - `LocalBridgeSessionRunner` currently constructs `RealtimePipeline` without accepting optional `ecg_worker`, `predictor`, or `start_monotonic_sec`.
   - **Hardening Target:** Add optional keyword parameters (`ecg_worker`, `predictor`, `start_monotonic_sec`) to `LocalBridgeSessionRunner` (preserving backward compatibility) so Camera + ECG multimodal end-to-end validation runs directly through the runner.
3. **Frontend Vision Pipeline Offline Accuracy (`frontend/src/utils/driverConsoleStatus.ts`):**
   - When `bridgeState === "CONNECTED"` and `bridgeStatus.camera_worker_connected === false && bridgeStatus.camera_health === "UNAVAILABLE"`, align `deriveAiMonitoringStatus` to report `SENSOR_UNAVAILABLE` rather than `WARMING_UP`.
4. **Overview WS Session Counter Deduplication (`frontend/src/hooks/useOverviewSnapshot.ts`):**
   - Ensure `session_started` checks `recentItems.some(s => s.session_id === msg.data.session_id)` before incrementing `sessions.data.total`.
5. **Hardware Readiness Documentation (`docs/hardware_validation_checklist.md`):**
   - Produce explicit pre-wiring, battery isolation, ADC calibration, serial, and actuator verification checklist for pending `ESP32-CAM + Base` and `AD8232` integration.

---

## 4. Staged Execution Matrix

1. **Stage 2:** Execute all existing Python suites (sandboxed + loopback-enabled Module 10.5), frontend `typecheck`, Node tests, and Vite production build; log exact counts/failures.
2. **Stage 3:** Apply minimal, targeted hardening fixes listed above without altering Modules 2–9 core behavior or contracts.
3. **Stage 4:** Implement and run automated end-to-end tests (`tests/test_module10_6_e2e.py`) covering all 13 required scenarios from the Module 10.6 specification (Camera-only, ECG-only, Camera+ECG, Camera disconnected, ECG disconnected, Both disconnected, Backend disconnected, WebSocket disconnected + reconciliation, Invalid frames, Poor signal quality, Alert generated, Alert acknowledged, Monitoring stopped) plus real latency/memory/CPU measurements.
4. **Stage 5:** Verify live frontend + backend + local bridge HTTP/WebSocket integration and capture honest browser verification status.
5. **Stage 6:** Produce `docs/hardware_validation_checklist.md` and `docs/module10_6_validation_report.md` with strict readiness classifications.
