#include "../include/app_coordinator.hpp"
#include <sstream>

namespace drivealert::firmware {

AppCoordinator::AppCoordinator(
    std::string device_id,
    IAdcReader& adc,
    ISerialTransport& serial,
    IDisplayDriver& display,
    IBuzzerDriver& buzzer,
    IVibrationDriver& vibration,
    IBatteryMonitor& battery,
    const ITimeSource& clock,
    float sampling_rate_hz
)
    : device_id_(std::move(device_id)),
      sampler_(adc, clock, sampling_rate_hz),
      serial_(serial),
      battery_(battery),
      clock_(clock),
      alerts_(display, buzzer, vibration) {}

void AppCoordinator::begin() {
    alerts_.begin();
}

void AppCoordinator::step() {
    const uint64_t now_ms = clock_.millis();
    const bool connected = serial_.is_connected();

    const ECGSample sample = sampler_.poll();
    if (sample.valid && connected) {
        std::ostringstream oss;
        oss << "{\"v\":" << PROTOCOL_VERSION
            << ",\"type\":\"ecg\""
            << ",\"device_id\":\"" << device_id_ << "\""
            << ",\"seq\":" << sample.seq
            << ",\"timestamp\":" << sample.timestamp_ms
            << ",\"ecg\":" << sample.raw_adc
            << ",\"adc_bits\":" << static_cast<int>(sample.adc_bits)
            << ",\"lead_off\":" << (sample.lead_off ? "true" : "false")
            << "}";
        serial_.write_line(oss.str());
    }

    if (connected && (now_ms - last_health_ms_) >= 2000) {
        last_health_ms_ = now_ms;
        std::ostringstream hss;
        hss << "{\"v\":" << PROTOCOL_VERSION
            << ",\"type\":\"health\""
            << ",\"device_id\":\"" << device_id_ << "\""
            << ",\"seq\":" << (++health_seq_)
            << ",\"timestamp\":" << now_ms
            << ",\"uptime_ms\":" << now_ms
            << ",\"lead_off\":" << (sample.lead_off ? "true" : "false")
            << ",\"battery_supported\":" << (battery_.supported() ? "true" : "false");
        if (battery_.supported()) {
            hss << ",\"battery_v\":" << battery_.read_voltage_v()
                << ",\"battery_pct\":" << battery_.read_percent()
                << ",\"charging\":" << (battery_.is_charging() ? "true" : "false");
        }
        hss << "}";
        serial_.write_line(hss.str());
    }

    // Inbound alert commands from host are decoded by board-specific JSON parser before
    // forwarding into alerts_.apply_command(...); always enforce safety timeout tick.
    alerts_.tick(now_ms, connected);
}

void AppCoordinator::shutdown() {
    alerts_.all_off("SHUTDOWN");
}

}  // namespace drivealert::firmware
