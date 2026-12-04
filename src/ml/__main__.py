"""CLI entry point for running DriveAlert Module 5.2 baseline ML experiments."""

import argparse
import sys

from src.ml.config import load_ml_config
from src.ml.runner import load_experiment_suite_config, run_baseline_suite


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="DriveAlert Module 5.2: Run leakage-safe baseline ML experiments on DROZY."
    )
    parser.add_argument(
        "--ml-config",
        default="configs/ml.yaml",
        help="Path to ML configuration YAML (default: configs/ml.yaml).",
    )
    parser.add_argument(
        "--experiments-config",
        default="configs/experiments.yaml",
        help="Path to experiment suite YAML (default: configs/experiments.yaml).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    ml_cfg = load_ml_config(args.ml_config)
    suite_cfg = load_experiment_suite_config(args.experiments_config)
    summary_df, _ = run_baseline_suite(ml_cfg=ml_cfg, suite_cfg=suite_cfg, save_outputs=True)

    cols = [
        "task",
        "cv_strategy",
        "experiment_id",
        "oof_macro_f1",
        "oof_balanced_accuracy",
        "delta_f1_vs_best_dummy",
        "trial_macro_f1",
        "trial_balanced_accuracy",
    ]
    print(summary_df[cols].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
