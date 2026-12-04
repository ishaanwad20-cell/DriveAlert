#pragma once

#include <cstdint>
#include <string>

namespace drivealert::firmware {

/// Sentinel marking unconfirmed/unassigned physical GPIO pins until board variant is verified.
constexpr int PIN_UNASSIGNED = -1;

/// Board-agnostic hardware configuration placeholders (no guessed ESP32-CAM pins).
struct BoardPinPlaceholders {
    int ecg_adc_pin = PIN_UNASSIGNED;
    int ecg_lo_plus_pin = PIN_UNASSIGNED;
    int ecg_lo_minus_pin = PIN_UNASSIGNED;
    int oled_sda_pin = PIN_UNASSIGNED;
    int oled_scl_pin = PIN_UNASSIGNED;
    int buzzer_pin = PIN_UNASSIGNED;
    int vibration_motor_pin = PIN_UNASSIGNED;
    int battery_adc_pin = PIN_UNASSIGNED;

    bool all_required_pins_assigned() const {
        return ecg_adc_pin != PIN_UNASSIGNED && oled_sda_pin != PIN_UNASSIGNED &&
               oled_scl_pin != PIN_UNASSIGNED && buzzer_pin != PIN_UNASSIGNED &&
               vibration_motor_pin != PIN_UNASSIGNED;
    }
};

class ITimeSource {
public:
    virtual ~ITimeSource() = default;
    virtual uint64_t millis() const = 0;
};

class IAdcReader {
public:
    virtual ~IAdcReader() = default;
    virtual bool is_ready() const = 0;
    virtual uint16_t read_raw() = 0;
    virtual uint8_t resolution_bits() const = 0;
    /// Optional lead-off status; return false if LO+/LO- monitoring is not wired.
    virtual bool is_lead_off() const = 0;
};

class ISerialTransport {
public:
    virtual ~ISerialTransport() = default;
    virtual bool is_connected() const = 0;
    virtual bool write_line(const std::string& json_line) = 0;
    virtual bool read_line(std::string& out_line) = 0;
};

class IDisplayDriver {
public:
    virtual ~IDisplayDriver() = default;
    virtual bool begin() = 0;
    virtual void show_status(const std::string& headline, const std::string& detail) = 0;
    virtual void clear() = 0;
};

class IBuzzerDriver {
public:
    virtual ~IBuzzerDriver() = default;
    virtual void set_active(bool on, uint16_t freq_hz = 0) = 0;
    virtual void off() { set_active(false, 0); }
};

class IVibrationDriver {
public:
    virtual ~IVibrationDriver() = default;
    virtual void set_intensity(uint8_t duty_pct) = 0;  // 0 = OFF, 1..100 = PWM/drive
    virtual void off() { set_intensity(0); }
};

class IBatteryMonitor {
public:
    virtual ~IBatteryMonitor() = default;
    virtual bool supported() const = 0;
    virtual float read_voltage_v() const = 0;
    virtual float read_percent() const = 0;
    virtual bool is_charging() const = 0;
};

}  // namespace drivealert::firmware
