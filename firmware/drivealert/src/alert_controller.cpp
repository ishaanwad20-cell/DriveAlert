#include "../include/alert_controller.hpp"

namespace drivealert::firmware {

AlertController::AlertController(
    IDisplayDriver& display,
    IBuzzerDriver& buzzer,
    IVibrationDriver& vibration,
    const AlertSafetyConfig& cfg
)
    : display_(display), buzzer_(buzzer), vibration_(vibration), cfg_(cfg) {}

void AlertController::begin() {
    buzzer_.off();
    vibration_.off();
    display_.begin();
    display_.show_status("DRIVEALERT", "READY / ALL OFF");
}

void AlertController::all_off(const std::string& display_reason) {
    buzzer_.off();
    vibration_.off();
    buzzer_on_ = false;
    vibration_on_ = false;
    remaining_repeats_ = 0;
    active_level_ = EmbeddedAlertLevel::INFO;
    display_.show_status("ALL OUTPUTS OFF", display_reason);
}

void AlertController::apply_command(const InboundAlertCommand& cmd, uint64_t now_ms) {
    last_cmd_ms_ = now_ms;
    if (!cmd.valid || cmd.cancel || cmd.level == EmbeddedAlertLevel::INFO) {
        all_off(cmd.oled_headline.empty() ? "MONITORING OK" : cmd.oled_headline);
        return;
    }

    display_.show_status(cmd.oled_headline, cmd.oled_detail);
    active_level_ = cmd.level;
    pulse_started_ms_ = now_ms;

    if (cmd.audio_cue_code != "NONE" && cmd.level != EmbeddedAlertLevel::INFO) {
        const uint16_t freq = (cmd.level == EmbeddedAlertLevel::HIGH_PRIORITY) ? 2800 : 2000;
        buzzer_.set_active(true, freq);
        buzzer_on_ = true;
    } else {
        buzzer_.off();
        buzzer_on_ = false;
    }

    if (cmd.haptic_cue_code != "NONE" &&
        (cmd.level == EmbeddedAlertLevel::WARNING || cmd.level == EmbeddedAlertLevel::HIGH_PRIORITY)) {
        const uint8_t duty = (cmd.level == EmbeddedAlertLevel::HIGH_PRIORITY) ? 80 : 50;
        vibration_.set_intensity(duty);
        vibration_on_ = true;
        remaining_repeats_ = (cmd.level == EmbeddedAlertLevel::HIGH_PRIORITY)
                                 ? (cfg_.repeat_cap > 0 ? cfg_.repeat_cap - 1 : 0)
                                 : 0;
    } else {
        vibration_.off();
        vibration_on_ = false;
        remaining_repeats_ = 0;
    }
}

void AlertController::tick(uint64_t now_ms, bool serial_connected) {
    if (!serial_connected || (last_cmd_ms_ > 0 && (now_ms - last_cmd_ms_) > cfg_.comms_loss_safe_off_ms)) {
        if (buzzer_on_ || vibration_on_) {
            all_off("COMMS TIMEOUT");
        }
        return;
    }

    if (buzzer_on_ && (now_ms - pulse_started_ms_) >= cfg_.max_buzzer_ms) {
        buzzer_.off();
        buzzer_on_ = false;
    }
    if (vibration_on_ && (now_ms - pulse_started_ms_) >= cfg_.max_vibration_ms) {
        vibration_.off();
        vibration_on_ = false;
        last_cycle_end_ms_ = now_ms;
    }
    if (!vibration_on_ && remaining_repeats_ > 0 &&
        (now_ms - last_cycle_end_ms_) >= cfg_.vibration_cooldown_ms) {
        const uint8_t duty = (active_level_ == EmbeddedAlertLevel::HIGH_PRIORITY) ? 80 : 50;
        vibration_.set_intensity(duty);
        vibration_on_ = true;
        pulse_started_ms_ = now_ms;
        --remaining_repeats_;
    }
}

}  // namespace drivealert::firmware
