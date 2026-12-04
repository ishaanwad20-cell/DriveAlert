# DriveAlert Hardware Validation Checklist

> [!WARNING]
> **Current Hardware Status:** **UNVERIFIED ON PHYSICAL HARDWARE.**
> All Module 8 tests (`tests/test_module8_embedded.py`) and Module 10.6 E2E tests (`tests/test_module10_6_e2e.py`) executed against simulated devices (`sim-esp32-01`) or recorded `DROZY` replay files (`1-1.mp4` / `1-1.edf`). Do **not** deploy DriveAlert to a vehicle until every item below is verified on physical bench hardware.

---

## 1. Board Identification & Pin Mapping Verification

Reference: [configs/embedded.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/embedded.yaml) and [firmware/drivealert/include/board_hal.hpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/include/board_hal.hpp)

- [ ] **Identify exact ESP32-CAM + Base board variant:** Replace placeholder `board.model: "UNCONFIRMED_ESP32_CAM_PLUS_BASE"`.
- [ ] **Assign and verify physical GPIO pins (`PIN_UNASSIGNED = -1`):** Confirm in `BoardPinPlaceholders`:
  - `ecg_adc_pin` (ADC1 channel only if Wi-Fi/BLE is ever enabled; verify no conflict with camera/PSRAM/SD pins)
  - `ecg_lo_plus_pin` and `ecg_lo_minus_pin` (`AD8232` LO+ / LO- lead-off indicators)
  - `oled_sda_pin` and `oled_scl_pin` (`IDisplayDriver` I2C bus, confirm pull-ups and address)
  - `buzzer_pin` (`IBuzzerDriver`) and `vibration_motor_pin` (`IVibrationDriver`)
  - `battery_adc_pin` (`IBatteryMonitor`, if voltage divider is installed on the board)
- [ ] **Verify `BoardPinPlaceholders::all_required_pins_assigned()` returns `true` cleanly.**
- [ ] **Set `board.gpio_confirmed: true` in `configs/embedded.yaml` only after physical continuity and pinout verification.**

---

## 2. Power, Battery & AD8232 Electrical Safety (Bench First)

- [ ] **Isolate human ECG testing from mains/USB:** When electrodes are attached to a human subject, disconnect direct mains chargers unless an isolated USB isolator and medically isolated power rail are verified. Prefer `18650` battery + `TP4056` isolation bench checks before attaching electrodes.
- [ ] **Verify `TP4056` charging behavior (if fitted):**
  - Confirm thermal limits during charging and confirm regulated `3.3V` MCU rail stability under camera/OLED/haptic peak draw.
  - Calibrate `battery_adc_pin` divider and compare `IBatteryMonitor::read_voltage_v()` against a multimeter (`±0.05V`).
- [ ] **Verify AD8232 analog front-end power & grounding:**
  - Confirm `AD8232` runs on clean `3.3V` rail compatible with ESP32 ADC input range (`0–3.3V`).
  - Confirm electrode leads (`RA`, `LA`, `RL`), right-leg drive, and series protection resistors are intact before any skin contact.

---

## 3. ADC Calibration & ECG Signal Quality

Reference: `ecg_stream` in [configs/embedded.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/embedded.yaml) and `configs/realtime.yaml`

- [ ] **Verify `board.adc_resolution_bits` (default `12`, range `0–4095`) and `board.adc_vref_volts` (currently `null`).**
- [ ] **Measure and set `ecg_stream.adc_zero_offset` (default `2048.0`) and `ecg_stream.adc_scale_to_mv` (currently `null`).** Using raw uncalibrated ADC counts instead of calibrated millivolts can distort threshold/saturation interpretation if hardware differs.
- [ ] **Verify `ecg_stream.sampling_rate_hz >= 200.0` (configured `250.0 Hz`)** with a function generator or calibrated ECG simulator (60 BPM / 90 BPM / 120 BPM) and confirm actual measured effective `fs_hz` in Module 6 (`ECGRollingBuffer`).
- [ ] **Verify Lead-Off (`LO+` / `LO-`) detection:**
  - Disconnect one electrode during bench test -> verify firmware sets `lead_off = true` and Module 6 reports degraded/unavailable ECG (`ecg_quality_ok = false`, Module 10.3A console shows `LEAD OFF / DEGRADED`).
  - Verify saturated rails (`adc_min_valid = 0.0`, `adc_max_valid = 4095.0`) and flatline conditions trigger quality degradation rather than passing garbage RR intervals to inference.

---

## 4. Serial Protocol (`v=1`) & Host Acquisition Verification

- [ ] **Verify host OS serial dependencies & port:** Install/verify `pyserial` in `.venv` if running live serial mode, set `serial.mode: "serial"` and explicit `serial.port` (`/dev/cu.*` on macOS or `/dev/ttyUSB*` on Linux) at `serial.baud_rate: 115200`.
- [ ] **Verify JSON-lines framing (`ecg_stream.protocol_version: 1`):**
  - Host connects -> receives `hello`, periodic `heartbeat`, and `ecg` sample chunks (`chunk_size_samples: 32`) without dropped lines or JSON decode errors over a 30+ minute soak test.
  - Check monotonic clock stability (`serial.heartbeat_timeout_sec: 5.0`) and reconnect behavior (`serial.reconnect_interval_sec: 2.0`, `max_consecutive_errors: 10`).

---

## 5. Alert Actuators, Bounded Cues & Fail-Safe Shutdown

Reference: `alerts` in [configs/embedded.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/embedded.yaml)

- [ ] **Verify `OLED` (`IDisplayDriver`) legibility and non-blocking I2C refresh under full ECG sampling rate.**
- [ ] **Verify bounded alert pulses (never continuous latched actuation):**
  - `alerts.max_vibration_ms` (`800 ms`)
  - `alerts.vibration_cooldown_ms` (`1500 ms`)
  - `alerts.max_buzzer_ms` (`500 ms`)
  - `alerts.repeat_cap` (`3`)
- [ ] **Verify disconnect fail-safe (`comms_loss_safe_off_sec: 5.0`):**
  - Trigger a `CRITICAL` / `ALERT_ACTIVE` cue, then unplug USB serial or kill the host process.
  - Confirm firmware forces both buzzer and vibration motor to `ALL_OFF` within `<= 5.0s` cleanly without hanging MCU.

---

## 6. Physical Optical Camera & Browser `getUserMedia()` Verification

- [ ] **Verify real cabin lighting extremes:** Test bright daylight glare, side shadows, dusk, and night IR/low-light illumination with CLAHE fallback (`configs/realtime.yaml`) on physical driver webcam / USB camera feeds.
- [ ] **Verify live browser (`Chrome` / `Safari`) `getUserMedia()` lifecycle on `/driver-console`:**
  - Explicit camera permission prompt -> active preview -> paired Local Bridge (`127.0.0.1`) -> real `MediaPipe` `FaceLandmarker` landmark detection (`EAR`, `MAR`, `PERCLOS`, head pose) -> manual camera stop + USB unplug recovery (`SENSOR_UNAVAILABLE`).
- [ ] **Verify driver-alert ergonomics:** Confirm acoustic buzzer and haptic vibration are perceptible yet non-startling in a stationary vehicle cockpit test before road trials.
