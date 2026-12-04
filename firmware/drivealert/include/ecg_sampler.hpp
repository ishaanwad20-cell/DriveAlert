#pragma once

#include <cstdint>
#include "board_hal.hpp"

namespace drivealert::firmware {

struct ECGSample {
    uint64_t seq = 0;
    uint64_t timestamp_ms = 0;
    uint16_t raw_adc = 0;
    uint8_t adc_bits = 12;
    bool lead_off = false;
    bool valid = false;
};

/// Acquires raw analog AD8232 samples at a configured interval (HRV stays on host).
class ECGSampler {
public:
    ECGSampler(IAdcReader& adc, const ITimeSource& clock, float sampling_rate_hz = 250.0f)
        : adc_(adc), clock_(clock), sampling_rate_hz_(sampling_rate_hz) {
        if (sampling_rate_hz_ <= 0.0f) {
            sampling_rate_hz_ = 250.0f;
        }
        interval_ms_ = static_cast<uint64_t>(1000.0f / sampling_rate_hz_);
        if (interval_ms_ == 0) {
            interval_ms_ = 1;
        }
    }

    ECGSample poll() {
        ECGSample out;
        if (!adc_.is_ready()) {
            return out;
        }
        const uint64_t now = clock_.millis();
        if (has_last_ && (now - last_sample_ms_) < interval_ms_) {
            return out;
        }
        last_sample_ms_ = now;
        has_last_ = true;

        out.seq = ++seq_counter_;
        out.timestamp_ms = now;
        out.raw_adc = adc_.read_raw();
        out.adc_bits = adc_.resolution_bits();
        out.lead_off = adc_.is_lead_off();
        out.valid = true;
        return out;
    }

private:
    IAdcReader& adc_;
    const ITimeSource& clock_;
    float sampling_rate_hz_;
    uint64_t interval_ms_ = 4;
    uint64_t seq_counter_ = 0;
    uint64_t last_sample_ms_ = 0;
    bool has_last_ = false;
};

}  // namespace drivealert::firmware
