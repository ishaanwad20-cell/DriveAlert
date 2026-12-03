"""CLI entry point for analyzing an EDF or CSV ECG recording."""

import argparse
import sys

from src.ecg.config import load_ecg_config
from src.ecg.pipeline import ECGProcessor


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="DriveAlert Module 3: ECG preprocessing, R-peak detection, and HRV summary."
    )
    parser.add_argument(
        "--config",
        default="configs/ecg.yaml",
        help="Path to ECG YAML configuration (default: configs/ecg.yaml).",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--edf", help="Path to an EDF file (e.g., DROZY psg/*.edf).")
    group.add_argument("--csv", help="Path to a CSV ECG file.")
    parser.add_argument("--channel", default=None, help="Explicit EDF channel label.")
    parser.add_argument("--fs", type=float, default=None, help="Sampling rate (Hz) for CSV.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        cfg = load_ecg_config(args.config)
        processor = ECGProcessor(cfg)
        if args.edf:
            res = processor.process_edf(args.edf, channel_name=args.channel)
        else:
            res = processor.process_csv(args.csv, sampling_rate_hz=args.fs)

        hrv = res.overall_hrv
        print(f"Source: {res.recording.source_path}")
        print(
            f"Channel: {res.recording.channel_name} ({res.recording.physical_dimension}) | "
            f"Fs: {res.recording.sampling_rate_hz:.1f} Hz | "
            f"Duration: {res.recording.duration_sec:.1f} s"
        )
        print(
            f"Detected R-peaks: {len(res.r_peaks.peak_indices)} | "
            f"Valid RR: {hrv.valid_rr_count} | Rejected RR: {hrv.rejected_rr_count}"
        )
        if hrv.valid:
            print(
                f"Mean HR: {hrv.mean_hr_bpm:.2f} bpm | Mean RR: {hrv.mean_rr_ms:.2f} ms | "
                f"SDNN: {hrv.sdnn_ms:.2f} ms | RMSSD: {hrv.rmssd_ms:.2f} ms | "
                f"pNN50: {hrv.pnn50_pct:.2f}%"
            )
        else:
            print(f"HRV unavailable: {hrv.reason}")
        print(f"Sliding windows computed: {len(res.windowed_hrv)}")
        return 0
    except Exception as exc:
        print(f"[DriveAlert ECG Error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
