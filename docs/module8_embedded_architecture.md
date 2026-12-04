# DriveAlert — Module 8: Embedded Deployment & Hardware Integration Preparation

> **Status:** **Module 8 Software Architecture, Protocol, Alert Bridge, and Simulator Complete (Host-Verified). Physical Hardware Integration Pending Board Confirmation.**  
> **Critical Hardware Constraint:** The physical BOM lists `ESP32-CAM + Base` without confirming the exact silicon/carrier variant. **No GPIO pin assignments, ADC Vref values, or board-specific wiring configurations are assumed or committed.**

---

## 1. Hardware vs. Software Boundary

- **Physical BOM Inventory:** `ESP32-CAM + Base` (`1`), `AD8232` ECG analog front-end (`1`), `0.96"` OLED (`1`), MicroSD card (`1`), `1N4007` diodes (`2`), coin vibration motor (`1`), `2N2222` NPN transistors (`5`), `3.7V 18650` cell + holder (`1`), `1K`/`10R` resistors, `TP4056` charger (`1`), slide switch (`1`), Zero PCB (`1`), jumpers.
- **Role of AD8232 & MCU:** The AD8232 outputs an **analog ECG waveform**, NOT HRV metrics. The microcontroller samples raw ADC counts cleanly at a configured sampling frequency (default `250.0 Hz`) and transmits packets over serial; R-peak detection, outlier rejection, and time-domain HRV (`Mean HR`, `SDNN`, `RMSSD`, `NN50`, `pNN50`) remain strictly inside **Module 3** on the Mac host.
- **Role of Module 8 Preparation:** Prepares portable C++ HAL abstractions (`firmware/drivealert/`), a versioned Python device interface (`src/embedded/`), and a deterministic host-side hardware simulator (`SimulatedEmbeddedDevice`) so physical hardware attaches later with minimal integration changes.

---

## 2. Firmware Architecture (`firmware/drivealert/`)

Board-specific drivers are decoupled behind pure virtual HAL interfaces (`include/board_hal.hpp`, all pin constants set to `PIN_UNASSIGNED = -1` until board confirmation):

| File | Responsibility |
| :--- | :--- |
| [firmware/drivealert/README.md](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/README.md) | Hardware boundary, unconfirmed board notice, and pre-wiring checklist. |
| [include/board_hal.hpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/include/board_hal.hpp) | Abstract `IAdcReader`, `ISerialTransport`, `IDisplayDriver`, `IBuzzerDriver`, `IVibrationDriver`, `IBatteryMonitor`, `ITimeSource`, plus `-1` pin sentinels. |
| [include/protocol.hpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/include/protocol.hpp) | Versioned (`v=1`) wire constants and `InboundAlertCommand` structure. |
| [include/ecg_sampler.hpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/include/ecg_sampler.hpp) | Interval-driven raw ADC polling with sequence numbering and lead-off flag. |
| [include/alert_controller.hpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/include/alert_controller.hpp) & [src/alert_controller.cpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/src/alert_controller.cpp) | Safe actuator state machine enforcing boot `OFF`, comms-timeout `OFF`, shutdown `OFF`, bounded pulse widths, and repeat caps. |
| [include/app_coordinator.hpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/include/app_coordinator.hpp) & [src/app_coordinator.cpp](file:///Users/ishaananandwad/Desktop/DRIVEALERT/firmware/drivealert/src/app_coordinator.cpp) | Coordinates ECG packet streaming, periodic health telemetry, and alert safety ticks. |

---

## 3. Bidirectional Serial Protocol (`v = 1`)

Implemented in [src/embedded/device_protocol.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/embedded/device_protocol.py) and compatible with Module 6 `SerialECGAdapter(packet_format="json_line", channel="ecg", timestamp_unit="ms")`:

- **Device → Host (`ecg` sample):**
  ```json
  {"v":1,"type":"ecg","device_id":"drivealert-node-01","seq":1024,"timestamp":2001500,"ecg":2048,"adc_bits":12,"lead_off":false,"simulated":false}
  ```
- **Device → Host (`health` telemetry):**
  ```json
  {"v":1,"type":"health","device_id":"drivealert-node-01","seq":12,"timestamp":24000,"uptime_ms":24000,"lead_off":false,"battery_supported":true,"battery_v":3.98,"battery_pct":88.0,"charging":false,"simulated":false}
  ```
- **Host → Device (`alert` / `cancel` command):**
  ```json
  {"v":1,"type":"alert","seq":5,"level":"HIGH_PRIORITY","decision_state":"HIGH_PRIORITY_REVIEW","oled_headline":"PROMPT REVIEW","oled_detail":"Persistent fatigue proxy evidence","audio_cue_code":"DOUBLE_CHIME","haptic_cue_code":"PERSISTENT_PULSE","max_vibration_ms":800,"max_buzzer_ms":500,"repeat_cap":3,"cancel":false,"alert_id":"alert-1234"}
  ```
- **ADC Count-to-Voltage Conversion:** `scaled = (raw_adc - adc_zero_offset) * adc_scale_to_mv`. Until exact MCU `Vref`, attenuation, and AD8232 gain are measured on the physical board, `adc_scale_to_mv` remains `null` in [configs/embedded.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/embedded.yaml) and data units are explicitly marked `"adc_counts"`.
- **Integrity Guards:** Rejects malformed JSON, wrong protocol `v`, missing fields, booleans/NaN/Inf, out-of-range counts (`[0, 4095]`), duplicate `seq <= last_seq`, and logs missing `seq > last_seq + 1` as `sequence_gaps`.

---

## 4. Python Device Interface, Alert Bridge & Integration (`src/embedded/`)

- **`EmbeddedDeviceClient`** ([src/embedded/serial_client.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/embedded/serial_client.py)): Thread-safe bidirectional client supporting both `RealPySerialTransport` (fails clearly via `DeviceConnectionError` if `port` unset or `pyserial` absent) and `InMemorySerialTransport`.
- **`AlertBridge`** ([src/embedded/alert_bridge.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/embedded/alert_bridge.py)): Translates Module 7 `HardwareAlertCue` (`INFO`, `WARNING`, `HIGH_PRIORITY`, `SYSTEM`) into bounded commands without touching GPIO, guaranteeing `ALL_OFF` on boot, comms loss, cancellation, and shutdown.
- **`EmbeddedDeviceManager`** ([src/embedded/device_manager.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/embedded/device_manager.py)): Exposes `as_ecg_adapter()` (implementing Module 6's `ECGInputAdapter` directly inside `ECGWorker`), `as_decision_callback()` (receiving Module 7 `DecisionEvent` updates), `cancel_alerts()`, and `get_status()` (`DeviceHealthStatus` for Module 9).

---

## 5. Host-Side Simulator Usage ([src/embedded/simulator.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/embedded/simulator.py))

`SimulatedEmbeddedDevice` generates explicitly flagged (`is_simulated = True`) synthetic ECG packets, battery telemetry, and fault-injection hooks (packet loss, duplicates, corrupt JSON, out-of-range ADC values, disconnect/reconnect, lead-off), while processing real Module 7 alert commands on simulated OLED/buzzer/vibration states. **Simulator output must never be interpreted as physiological AD8232 validation.**

```bash
# Run simulated embedded node + Module 6 ECGWorker + Module 7 alert bridge (stationary demo)
MPLCONFIGDIR=/tmp/mpl_cache .venv/bin/python -m src.embedded --duration 1.5 --speed 25.0 --simulate-fatigue

# Run Module 8 unit & integration tests
MPLCONFIGDIR=/tmp/mpl_cache .venv/bin/python -m unittest tests.test_module8_embedded -v
```

---

## 6. Pending Board Decisions & Electrical Safety Checklist

### Board-Specific Decisions Pending Confirmation
1. Identify exact `ESP32-CAM + Base` board SKU and USB-UART chip (`CH340`/`CP2102` + macOS driver/device path).
2. Map free `ADC1` channel (do NOT use `ADC2` alongside future Wi-Fi), non-strapping I2C pins for `0.96"` OLED, free pins for buzzer/`2N2222` motor base drive, and optional `LO+`/`LO-`/MicroSD pins without camera or flash conflicts.
3. Measure actual `ADC` attenuation/reference voltage (`Vref`) and DC bias offset of AD8232 on `3.3V` rail before setting `adc_scale_to_mv`.

### Electrical & Body-Connected Safety Requirements
1. **Battery Isolation Mandatory:** Body-connected ECG electrodes require strictly battery-powered isolated hardware. Never connect USB mains chargers, mains-powered laptops, or grounded bench supplies directly to body-worn AD8232 circuitry.
2. **Power & Charging Verification:** Verify `18650` cell protection circuitry, `TP4056` charging behavior, load-sharing isolation when charging, and `3.3V` rail regulation before attaching load.
3. **Motor & Buzzer Driver Checks:** Verify `1K` base current-limiting resistor on `2N2222` NPN drivers and reverse-biased `1N4007` flyback diode across the coin vibration motor before powering external loads on Zero PCB.
4. **Experimental Prototype Scope:** Stationary, supervised, consent-based testing only; never claim medical certification or test during driving.
