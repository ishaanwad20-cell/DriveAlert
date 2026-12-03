"""CLI entry point for Module 4 DROZY indexing, sync validation, and feature extraction."""

import argparse
import logging
import sys

from src.data.drozy_index import discover_drozy_trials
from src.data.feature_extractor import extract_drozy_dataset, load_data_config
from src.data.splits import generate_grouped_kfold_splits, generate_loso_splits, verify_split_integrity
from src.data.sync import validate_all_trials_sync


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="DriveAlert Module 4: DROZY validation and synchronized feature extraction."
    )
    parser.add_argument(
        "--config",
        default="configs/data.yaml",
        help="Path to Module 4 YAML configuration (default: configs/data.yaml).",
    )
    parser.add_argument(
        "--verify-sync-only",
        action="store_true",
        help="Only verify trial indexing and timestamp synchronization without extracting features.",
    )
    parser.add_argument(
        "--trials",
        nargs="+",
        default=None,
        help="Optional subset of trial IDs to extract (e.g., 1-1 1-2).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Number of parallel worker processes for trial feature extraction (default: 4).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    args = parse_args(argv)
    cfg = load_data_config(args.config)

    if args.verify_sync_only:
        inv = discover_drozy_trials(cfg.drozy_root)
        syncs = validate_all_trials_sync(inv.trials)
        ok = sum(1 for s in syncs if s.sync_ok)
        print(f"Indexed trials: {len(inv.trials)} | Sync OK: {ok}/{len(syncs)}")
        for s in syncs:
            if s.warnings:
                print(f"  [{s.trial_id}] warnings: {s.warnings}")
        return 0 if ok == len(syncs) else 1

    df, summary = extract_drozy_dataset(
        cfg,
        trial_ids=args.trials,
        max_workers=max(1, args.workers),
        save_outputs=True,
    )
    print(
        f"Extraction complete: {summary['trials_processed']} trials, "
        f"{summary['total_windows']} windows ({summary['quality_ok_windows']} OK, "
        f"{summary['rejected_windows']} rejected)."
    )

    if not df.empty and df["subject_id"].nunique() >= 2:
        loso = generate_loso_splits(df)
        verify_split_integrity(df, loso)
        print(f"Verified LOSO split integrity across {len(loso)} subject folds.")
        n_subj = df["subject_id"].nunique()
        if n_subj >= 5:
            gkf = generate_grouped_kfold_splits(df, n_splits=5)
            verify_split_integrity(df, gkf)
            print("Verified 5-fold GroupedKFold split integrity.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
