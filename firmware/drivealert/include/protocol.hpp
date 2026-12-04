#pragma once

#include <cstdint>
#include <string>

namespace drivealert::firmware {

constexpr int PROTOCOL_VERSION = 1;
constexpr uint32_t DEFAULT_BAUD_RATE = 115200;
constexpr float DEFAULT_SAMPLING_RATE_HZ = 250.0f;

/// Symbolic alert levels mirroring src/decision/types.py AlertLevel.
enum class EmbeddedAlertLevel {
    INFO = 0,
    WARNING = 1,
    HIGH_PRIORITY = 2,
    SYSTEM = 3
};

struct InboundAlertCommand {
    bool valid = false;
    uint64_t seq = 0;
    EmbeddedAlertLevel level = EmbeddedAlertLevel::INFO;
    std::string decision_state;
    std::string oled_headline;
    std::string oled_detail;
    std::string audio_cue_code = "NONE";
    std::string haptic_cue_code = "NONE";
    bool cancel = false;
    uint32_t max_duration_ms = 800;
};

}  // namespace drivealert::firmware
