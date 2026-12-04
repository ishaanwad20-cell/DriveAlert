#pragma once

#include <cstdint>
#include "board_hal.hpp"
#include "protocol.hpp"

namespace drivealert::firmware {

struct AlertSafetyConfig {
    uint32_t max_vibration_ms = 800;
    uint32_t vibration_cooldown_ms = 1500;
    uint32_t max_buzzer_ms = 500;
    uint32_t comms_loss_safe_off_ms = 5000;
    uint8_t repeat_cap = 3;
};

/// Hardware-safe alert state machine: guarantees OFF at boot, comms loss, and shutdown.
class AlertController {
public:
    AlertController(
        IDisplayDriver& display,
        IBuzzerDriver& buzzer,
        IVibrationDriver& vibration,
        const AlertSafetyConfig& cfg = AlertSafetyConfig{}
    );

    void begin();
    void apply_command(const InboundAlertCommand& cmd, uint64_t now_ms);
    void tick(uint64_t now_ms, bool serial_connected);
    void all_off(const std::string& display_reason = "STANDBY");

private:
    IDisplayDriver& display_;
    IBuzzerDriver& buzzer_;
    IVibrationDriver& vibration_;
    AlertSafetyConfig cfg_;

    bool buzzer_on_ = false;
    bool vibration_on_ = false;
    uint64_t pulse_started_ms_ = 0;
    uint64_t last_cmd_ms_ = 0;
    uint8_t remaining_repeats_ = 0;
    uint64_t last_cycle_end_ms_ = 0;
    EmbeddedAlertLevel active_level_ = EmbeddedAlertLevel::INFO;
};

}  // namespace drivealert::firmware
