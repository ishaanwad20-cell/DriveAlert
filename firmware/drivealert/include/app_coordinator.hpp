#pragma once

#include <cstdint>
#include <string>
#include "alert_controller.hpp"
#include "board_hal.hpp"
#include "ecg_sampler.hpp"

namespace drivealert::firmware {

/// Board-agnostic coordinator connecting ECG acquisition, serial telemetry, and alert outputs.
class AppCoordinator {
public:
    AppCoordinator(
        std::string device_id,
        IAdcReader& adc,
        ISerialTransport& serial,
        IDisplayDriver& display,
        IBuzzerDriver& buzzer,
        IVibrationDriver& vibration,
        IBatteryMonitor& battery,
        const ITimeSource& clock,
        float sampling_rate_hz = 250.0f
    );

    void begin();
    void step();
    void shutdown();

private:
    std::string device_id_;
    ECGSampler sampler_;
    ISerialTransport& serial_;
    IBatteryMonitor& battery_;
    const ITimeSource& clock_;
    AlertController alerts_;
    uint64_t last_health_ms_ = 0;
    uint64_t health_seq_ = 0;
};

}  // namespace drivealert::firmware
