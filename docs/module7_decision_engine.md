# DriveAlert — Module 7: Multimodal Fusion, Fatigue Decision Engine, and Alert Management

> **Status:** **Module 7 Complete (Replay-Integrated & Unit-Tested).**  
> **Safety & Scientific Disclaimer:** DriveAlert is an experimental student prototype trained on `14` DROZY laboratory participants. It is **not** a medical-grade device or a certified automotive safety system. Model outputs (`kss_binary` subjective drowsiness proxy; `pvt_lapse` reaction-time lapse proxy) are never equivalent, never determine legal fitness to drive, and do not establish real-world driving safety. All thresholds in [configs/decision.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/decision.yaml) are experimental defaults.

---

## 1. Architecture & Separation of Concerns

Module 7 (`src/decision/`) sits cleanly downstream of Module 6 (`src/realtime/`) without modifying ML models or Modules 2–5.4:

1. **ML Prediction (`Module 5.4 / Module 6`):** Raw statistical model outputs (`RealtimePredictionOutput` with `positive_probability` or `decision_margin`).
2. **Fatigue Decision (`Module 7 QualityGate + EvidenceFusion + TemporalFilter`):** Evaluates evidence freshness, signal quality, multimodal agreement, and temporal persistence to produce a `DecisionState`.
3. **Alert Action (`Module 7 AlertManager`):** Manages human/system alert severity (`AlertLevel`), lifecycle (`UNACKNOWLEDGED` / `ACKNOWLEDGED` / `RESOLVED`), cooldowns, escalation, and hardware-agnostic `HardwareAlertCue` messages for future Module 8 ESP32/OLED/buzzer/haptic hardware (zero GPIO control inside Module 7).

```text
Module 6 RealtimePipeline ──▶ register_callback(engine.as_callback())
                                        │
                                        ▼
                            QualityGate (order, dup, staleness, sensor quality)
                                        │
                                        ▼
                            EvidenceFusion (quality-weighted, preserves margin vs prob & KSS vs PVT)
                                        │
                                        ▼
                            TemporalFilter (EMA + consecutive persistence + hysteresis + gap reset)
                                        │
                                        ▼
                            AlertManager (INFO/WARNING/HIGH_PRIORITY/SYSTEM, cooldown, ack, resolve)
                                        │
                                        ▼
                    DecisionEvent ──▶ DecisionEventLogger (JSONL) + HardwareAlertCue + Monitor HUD
```

---

## 2. Decision States, Quality Gating & Fusion Logic

### Interpretable `DecisionState` Semantics
- `NORMAL_MONITORING`: Both vision and ECG are usable (`GOOD`/`DEGRADED`) and temporal evidence remains nominal.
- `LIMITED_MONITORING`: Strictly one modality (vision-only or ECG-only fallback) is usable while remaining nominal.
- `FATIGUE_SUSPECTED`: Temporal evidence crosses suspect threshold (`>= 0.50` prob or `>= 0.0` margin) for `>= min_consecutive_suspect` (`2`) windows.
- `HIGH_PRIORITY_REVIEW`: Persistent high evidence (`>= 0.70` prob or `>= 0.50` margin) for `>= min_consecutive_high` (`3`) windows — prompts human review rather than claiming unfitness to drive.
- `INSUFFICIENT_DATA`: Upstream window failed quality (`face_detection_pct < 70%`, `valid_rr_count < 20`, ECG flatline, high artifact ratio), warm-up incomplete, non-finite features, or prediction stale (`age > 15s`). Missing data is **never** treated as alertness.
- `SENSOR_UNAVAILABLE`: Required modality disconnected (`SensorHealthStatus.UNAVAILABLE`).

### Explainable Fusion Strategy ([src/decision/fusion.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/decision/fusion.py))
- Preserves task semantics (`kss_binary` vs `pvt_lapse` isolated cleanly) and never fabricates calibrated probabilities from `kss_multimodal_rbf_svc` uncalibrated `decision_margin` (`evidence_kind = "uncalibrated_decision_margin"`).
- For `pvt_late_fusion_logreg`, combines branch probabilities via quality-weighted priors (`vision_late_fusion_weight: 0.55`, `ecg_late_fusion_weight: 0.45`, discounted by `degraded_modality_weight: 0.65`) plus bounded `concordance_boost: 0.05` when both heads exceed `0.50`, explicitly flagging `concordant_positive`, `concordant_negative`, `divergent`, or `single_modality_only`.
- For early-fusion multimodal models, rejects single-modality failures explicitly (`SENSOR_UNAVAILABLE` / `INSUFFICIENT_DATA`).

---

## 3. Temporal Filtering & Alert Lifecycle

- **Temporal Filtering ([src/decision/temporal_filter.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/decision/temporal_filter.py)):**
  - Out-of-order timestamps and duplicate window IDs/timestamps are ignored before mutating persistence counters.
  - Gaps exceeding `max_gap_sec: 35.0` reset stale streaks and EMA accumulators cleanly.
  - Exponential smoothing (`ema_alpha: 0.45`), persistence (`min_consecutive_suspect: 2`, `min_consecutive_high: 3`), and hysteresis (`recovery_prob_threshold: 0.40` / `recovery_margin_threshold: -0.25` for `min_consecutive_recovery: 2` windows) prevent isolated spikes or rapid alert toggling.
- **Alert Lifecycle ([src/decision/alert_manager.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/decision/alert_manager.py)):**
  - `AlertLevel`: `INFO`, `WARNING`, `HIGH_PRIORITY`, `SYSTEM` (`>= system_alert_after_failures: 2` consecutive missing/error cycles).
  - Supports operator acknowledgement (`engine.acknowledge_active_alert(actor)`), escalation (`WARNING` → `HIGH_PRIORITY`), auto-resolution on recovery, duplicate suppression while active, and configurable cooldown (`cooldown_sec: 60.0`) without silencing severity upgrades.
- **Event Logging ([src/decision/event_logger.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/decision/event_logger.py)):** Appends compact structured JSONL audit records to gitignored `results/predictions/module7_events.jsonl` (`event_id`, `session_id`, `timestamp`, `decision_state`, `alert_level`, `explanation`, `contributing_modalities`, `signal_quality`, `model_outputs`, `acknowledgement_status`) with no raw video or ECG waveforms.

---

## 4. Module 6 Integration, Configuration & Commands

Module 7 connects via `RealtimePipeline.register_callback(engine.as_callback())`, keeping acquisition threads non-blocking and exception-isolated. Optional dashboard integration in [src/realtime/monitor.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/realtime/monitor.py) (`RealtimeMonitor(pipeline, decision_engine=engine)`) displays current decision state, alert level, contributing modalities, signal quality, state duration, and last alert explanation.

```bash
# Headless integrated Module 6 + Module 7 DROZY dual-replay
MPLCONFIGDIR=/tmp/mpl_cache .venv/bin/python -m src.decision \
  --headless --playback-speed 4.0 --duration 17.0 \
  --video-replay data/external/drozy/raw/videos_i8/1-1.mp4 \
  --ecg-replay data/external/drozy/raw/psg/1-1.edf

# Focused Module 7 engineering & replay tests
MPLCONFIGDIR=/tmp/mpl_cache .venv/bin/python -m unittest tests.test_module7_decision -v
```

---

## 5. Known Limitations

1. Experimental DROZY (`14` participants) proxies only — persistence and EMA parameters represent engineering stabilization logic, not clinically validated thresholds.
2. Live MacBook webcam (TCC-restricted inside headless subprocesses) and physical AD8232/ESP32 serial hardware remain unverified in this environment; replay tests validate full software execution.
3. No physical GPIO buzzer/vibration output is triggered in Module 7; Module 8 will consume `HardwareAlertCue` cleanly.
