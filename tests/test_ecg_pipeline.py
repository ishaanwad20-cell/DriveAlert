"""Unit tests for DriveAlert Module 3: ECG preprocessing, R-peak detection, and HRV."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pyedflib

from src.ecg.config import ECGConfig, HRVConfig, PreprocessingConfig, load_ecg_config
from src.ecg.hrv import compute_hrv_metrics, compute_windowed_hrv, filter_rr_intervals
from src.ecg.loader import ECGRecording, load_csv_ecg, load_edf_ecg
from src.ecg.pipeline import ECGProcessor
from src.ecg.preprocessing import preprocess_ecg
from src.ecg.r_peak_detector import detect_r_peaks


def _make_synthetic_ecg(
    duration_sec: float = 20.0,
    fs: float = 512.0,
    beat_times_sec: np.ndarray | None = None,
    polarity: float = 1.0,
    baseline_drift_amp: float = 0.25,
    hum_50hz_amp: float = 0.15,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate a synthetic ECG waveform with known R-peak locations, drift, and 50 Hz hum."""
    n = int(round(duration_sec * fs))
    t = np.arange(n, dtype=np.float64) / fs
    if beat_times_sec is None:
        # Default 60 bpm starting at t=1.0s
        beat_times_sec = np.arange(1.0, duration_sec - 0.5, 1.0)

    ecg = np.zeros_like(t)
    sigma_r = 0.012  # ~12 ms sharp QRS complex
    for bt in beat_times_sec:
        dt = t - bt
        # Biphasic QRS-like pulse: negative Q, strong R, negative S
        ecg += polarity * (
            1.2 * np.exp(-0.5 * (dt / sigma_r) ** 2)
            - 0.25 * np.exp(-0.5 * ((dt + 0.025) / 0.010) ** 2)
            - 0.30 * np.exp(-0.5 * ((dt - 0.025) / 0.010) ** 2)
        )

    # Add slow baseline wander (0.2 Hz), DC offset, and 50 Hz mains interference
    ecg += 0.5 + baseline_drift_amp * np.sin(2.0 * np.pi * 0.2 * t)
    ecg += hum_50hz_amp * np.sin(2.0 * np.pi * 50.0 * t)
    return t, ecg


class TestECGPreprocessingAndRPeaks(unittest.TestCase):
    """Tests for ECG filtering and R-peak detection on synthetic signals."""

    def test_preprocessing_removes_dc_drift_and_50hz_hum(self) -> None:
        fs = 512.0
        t = np.arange(int(10 * fs), dtype=np.float64) / fs
        raw = 2.0 + 1.5 * np.sin(2.0 * np.pi * 0.1 * t) + 1.0 * np.sin(2.0 * np.pi * 50.0 * t)
        cfg = PreprocessingConfig(
            remove_dc_offset=True,
            bandpass_low_hz=0.5,
            bandpass_high_hz=40.0,
            notch_freq_hz=50.0,
        )
        filtered = preprocess_ecg(raw, sampling_rate_hz=fs, config=cfg)
        # Interior segment should have near-zero residual energy
        interior = filtered[int(2 * fs) : int(8 * fs)]
        self.assertLess(float(np.std(interior)), 0.05)

    def test_r_peak_detection_known_heart_rate(self) -> None:
        fs = 512.0
        # 75 bpm -> RR = 0.80 s
        true_beats = np.arange(1.0, 19.0, 0.80)
        _, raw = _make_synthetic_ecg(duration_sec=20.0, fs=fs, beat_times_sec=true_beats)
        filtered = preprocess_ecg(raw, sampling_rate_hz=fs)
        result = detect_r_peaks(filtered, sampling_rate_hz=fs)

        self.assertEqual(len(result.peak_indices), len(true_beats))
        max_err_ms = float(np.max(np.abs(result.peak_times_sec - true_beats)) * 1000.0)
        self.assertLess(max_err_ms, 10.0)
        self.assertAlmostEqual(float(np.mean(result.rr_intervals_ms)), 800.0, delta=2.0)

    def test_r_peak_detection_handles_inverted_lead_polarity(self) -> None:
        fs = 512.0
        true_beats = np.arange(1.0, 15.0, 1.0)
        _, raw = _make_synthetic_ecg(
            duration_sec=16.0, fs=fs, beat_times_sec=true_beats, polarity=-1.0
        )
        filtered = preprocess_ecg(raw, sampling_rate_hz=fs)
        result = detect_r_peaks(filtered, sampling_rate_hz=fs)
        self.assertEqual(len(result.peak_indices), len(true_beats))
        max_err_ms = float(np.max(np.abs(result.peak_times_sec - true_beats)) * 1000.0)
        self.assertLess(max_err_ms, 10.0)

    def test_invalid_signals_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            preprocess_ecg(None, 512.0)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            preprocess_ecg(np.zeros(5), 512.0)
        bad = np.ones(512)
        bad[10] = np.nan
        with self.assertRaises(ValueError):
            preprocess_ecg(bad, 512.0)


class TestHRVMetrics(unittest.TestCase):
    """Tests for RR filtering, analytical HRV metrics, and sliding-window HRV."""

    def test_exact_time_domain_hrv_formulas(self) -> None:
        # Alternating 800 ms and 860 ms across 7 intervals:
        # mean RR = (4*800 + 3*860)/7 = 825.714286 ms -> HR = 60000 / mean_rr
        # consecutive diffs are all +/- 60 ms -> RMSSD = 60.0 ms, NN50 = 6, pNN50 = 100.0%
        rr = np.array([800.0, 860.0, 800.0, 860.0, 800.0, 860.0, 800.0])
        cfg = HRVConfig(min_valid_rr_count=5, outlier_filter_enabled=False)
        hrv = compute_hrv_metrics(rr, config=cfg)

        self.assertTrue(hrv.valid)
        self.assertAlmostEqual(hrv.mean_rr_ms, float(np.mean(rr)), places=6)  # type: ignore[arg-type]
        self.assertAlmostEqual(hrv.mean_hr_bpm, 60000.0 / float(np.mean(rr)), places=6)  # type: ignore[arg-type]
        self.assertAlmostEqual(hrv.sdnn_ms, float(np.std(rr, ddof=1)), places=6)  # type: ignore[arg-type]
        self.assertAlmostEqual(hrv.rmssd_ms, 60.0, places=6)  # type: ignore[arg-type]
        self.assertEqual(hrv.nn50_count, 6)
        self.assertAlmostEqual(hrv.pnn50_pct, 100.0, places=6)  # type: ignore[arg-type]

    def test_rr_outlier_rejection_and_insufficient_count(self) -> None:
        # Includes non-physiological 120 ms, 3500 ms, NaN, and an ectopic 1400 ms spike
        rr = np.array([800.0, 810.0, 120.0, 795.0, 1400.0, 3500.0, np.nan, 805.0, 790.0])
        valid, rejected = filter_rr_intervals(
            rr, min_rr_ms=300.0, max_rr_ms=2000.0, outlier_filter_enabled=True, max_deviation_pct=25.0
        )
        self.assertEqual(len(valid), 5)
        self.assertEqual(rejected, 4)

        hrv_short = compute_hrv_metrics([800.0, 810.0], config=HRVConfig(min_valid_rr_count=5))
        self.assertFalse(hrv_short.valid)
        self.assertIsNone(hrv_short.rmssd_ms)

    def test_windowed_hrv_and_full_pipeline_on_recording(self) -> None:
        fs = 512.0
        true_beats = np.arange(0.5, 29.5, 0.8)  # 37 beats over 30 s
        t, raw = _make_synthetic_ecg(duration_sec=30.0, fs=fs, beat_times_sec=true_beats)
        rec = ECGRecording(
            signal=raw,
            sampling_rate_hz=fs,
            timestamps_sec=t,
            channel_name="ECG",
        )
        cfg = ECGConfig(hrv=HRVConfig(min_valid_rr_count=5, window_sec=15.0, step_sec=5.0))
        res = ECGProcessor(cfg).process_recording(rec)

        self.assertTrue(res.overall_hrv.valid)
        self.assertAlmostEqual(res.overall_hrv.mean_hr_bpm, 75.0, delta=0.5)  # type: ignore[arg-type]
        self.assertEqual(len(res.windowed_hrv), 4)  # [0-15], [5-20], [10-25], [15-30]
        self.assertTrue(all(w.metrics.valid for w in res.windowed_hrv))

        # Test windowed helper directly on sparse beats
        sparse = compute_windowed_hrv(np.array([1.0, 2.0]), 30.0, cfg.hrv)
        self.assertEqual(len(sparse), 4)
        self.assertTrue(all(not w.metrics.valid for w in sparse))


class TestECGConfigAndCSVLoader(unittest.TestCase):
    """Tests for configs/ecg.yaml and CSV loading."""

    def test_load_default_ecg_config(self) -> None:
        cfg = load_ecg_config("configs/ecg.yaml")
        self.assertEqual(cfg.dataset.expected_sampling_rate_hz, 512.0)
        self.assertEqual(cfg.preprocessing.notch_freq_hz, 50.0)
        self.assertGreater(cfg.r_peak.max_rr_ms, cfg.r_peak.min_rr_ms)

    def test_load_csv_ecg(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "sample_ecg.csv"
            t = np.arange(0, 1.0, 1.0 / 250.0)
            vals = np.sin(2.0 * np.pi * 1.2 * t)
            content = "time_s,ecg\n" + "\n".join(f"{ti:.6f},{vi:.6f}" for ti, vi in zip(t, vals))
            csv_path.write_text(content, encoding="utf-8")

            rec = load_csv_ecg(csv_path, value_column="ecg", time_column="time_s")
            self.assertAlmostEqual(rec.sampling_rate_hz, 250.0, delta=0.5)
            self.assertEqual(len(rec.signal), 250)

    def test_load_and_process_synthetic_edf(self) -> None:
        fs = 512.0
        true_beats = np.arange(1.0, 15.0, 0.8)
        _, raw = _make_synthetic_ecg(duration_sec=16.0, fs=fs, beat_times_sec=true_beats)
        with tempfile.TemporaryDirectory() as tmpdir:
            edf_path = Path(tmpdir) / "synthetic_psg.edf"
            writer = pyedflib.EdfWriter(str(edf_path), n_channels=2, file_type=pyedflib.FILETYPE_EDFPLUS)
            writer.setSignalHeader(
                0,
                {
                    "label": "Fz",
                    "dimension": "uV",
                    "sample_frequency": int(fs),
                    "physical_max": 500.0,
                    "physical_min": -500.0,
                    "digital_max": 32767,
                    "digital_min": -32768,
                    "transducer": "",
                    "prefilter": "",
                },
            )
            writer.setSignalHeader(
                1,
                {
                    "label": "ECG",
                    "dimension": "mV",
                    "sample_frequency": int(fs),
                    "physical_max": 5.0,
                    "physical_min": -5.0,
                    "digital_max": 32767,
                    "digital_min": -32768,
                    "transducer": "",
                    "prefilter": "",
                },
            )
            writer.writeSamples([np.zeros_like(raw), raw])
            writer.close()

            rec = load_edf_ecg(edf_path)
            self.assertEqual(rec.channel_name, "ECG")
            self.assertEqual(rec.sampling_rate_hz, 512.0)

            res = ECGProcessor().process_edf(edf_path)
            self.assertTrue(res.overall_hrv.valid)
            self.assertAlmostEqual(res.overall_hrv.mean_hr_bpm, 75.0, delta=1.0)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
