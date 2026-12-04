# DriveAlert Firmware Architecture (`firmware/drivealert/`)

> **STATUS: Hardware-Agnostic Architecture & Safety Scaffold Only.**  
> **BOARD NOT YET CONFIRMED:** The BOM lists `ESP32-CAM + Base` without confirming the exact silicon/carrier variant (e.g., AI Thinker ESP32-CAM, ESP32-S3-CAM, CH340 base, etc.).  
> **ZERO GPIO PIN ASSIGNMENTS** are encoded here. A verified `board_pins.hpp` implementation must be supplied only after confirming physical pinouts, ADC1 vs ADC2 Wi-Fi constraints, strapping pins, camera bus conflicts, and microSD conflicts.

---

## Architecture Separation

- `include/board_hal.hpp` — Pure abstract hardware interfaces (`IAdcReader`, `ISerialTransport`, `IDisplayDriver`, `IBuzzerDriver`, `IVibrationDriver`, `IBatteryMonitor`, `ITimeSource`). All board pins default to `-1` (`PIN_UNASSIGNED`).
- `include/protocol.hpp` — Versioned (`v=1`) newline-delimited JSON serial wire protocol shared verbatim with `src/embedded/device_protocol.py` and compatible with Module 6 `SerialECGAdapter`.
- `include/ecg_sampler.hpp` — Samples analog AD8232 output at configurable frequency without computing HRV on-device (HRV extraction remains in Module 3 on the host).
- `include/alert_controller.hpp` & `src/alert_controller.cpp` — Safe actuator state machine enforcing:
  - Outputs `OFF` at startup.
  - Outputs `OFF` upon serial heartbeat/command timeout (`comms_loss_safe_off_ms`).
  - Outputs `OFF` cleanly at shutdown.
  - Bounded pulse widths and repetition caps (`max_vibration_pulse_ms`, `max_buzzer_pulse_ms`) preventing continuous uncontrolled motor/buzzer operation.
- `include/app_coordinator.hpp` & `src/app_coordinator.cpp` — Main coordinator polling `ECGSampler`, emitting `ecg` and `health` JSON lines, and parsing inbound host `alert` / `ack` / `cancel` commands.

---

## Pre-Assembly Verification Checklist

Before flashing any board or soldering onto Zero PCB:
1. Confirm exact ESP32-CAM + Base schematic and confirm free `ADC1` channel (never `ADC2` if Wi-Fi is later enabled) plus unused non-strapping GPIOs for I2C OLED (`SDA`/`SCL`) and PWM/digital outputs.
2. Verify AD8232 `VCC` (`3.3V` regulated — never `5V`), `OUTPUT` dynamic range vs MCU ADC attenuation, and `LO+`/`LO-` lead-off pin assignments.
3. Verify `3.7V 18650` cell protection, TP4056 load-sharing / charging thermal behavior, slide switch isolation, and `3.3V` regulator headroom before connecting any load.
4. Verify transistor base current limiting (`1K` resistor on `2N2222`), `1N4007` flyback diode orientation across coin vibration motor, and inductive kickback suppression on breadboard prior to Zero PCB assembly.
5. **Human Safety:** Use **battery-isolated power ONLY** whenever body-connected AD8232 electrodes are attached. Never plug USB/mains-grounded chargers into the circuit during body-worn ECG testing.
