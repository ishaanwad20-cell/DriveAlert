"""Subject-baseline-relative normalization using strictly separate alert calibration sessions."""

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np
import pandas as pd

from src.ml.config import MLConfig
from src.ml.dataset import PreparedDataset, prepare_task_dataset


@dataclass
class CalibrationComparisonDatasets:
    """Matched evaluation datasets (raw vs baseline-relative) on calibration-eligible subjects."""

    eligible_subjects: List[int]
    excluded_subjects: List[int]
    calibration_trial_num: int
    standard_eval_dataset: PreparedDataset
    baseline_relative_dataset: PreparedDataset


def prepare_baseline_relative_datasets(
    df: pd.DataFrame,
    cfg: MLConfig,
    task_name: str,
    modality: str = "multimodal",
    calib_trial_num: int = 1,
    max_calib_kss: int = 5,
    calib_max_end_sec: float = 600.0,
) -> CalibrationComparisonDatasets:
    """Create matched standard vs baseline-relative datasets using an independent alert session.

    Leakage guard:
    - Baseline mean per subject is computed ONLY from rows where
      `trial_num == calib_trial_num`, `trial_kss_raw <= max_calib_kss`,
      `end_sec <= calib_max_end_sec`, and `quality_ok == True`.
    - Calibration rows themselves are EXCLUDED from the evaluation datasets;
      only subsequent trials (`trial_num > calib_trial_num`) are evaluated.
    - Complete test-subject evaluation recordings are NEVER used to compute baseline stats.
    """
    required = {"subject_id", "trial_num", "trial_kss_raw", "quality_ok", "end_sec"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"DataFrame missing required calibration columns: {missing}")

    work = df.copy()
    if cfg.dataset.require_quality_ok:
        work = work[work["quality_ok"].astype(bool)].copy()

    calib_mask = (
        (work["trial_num"] == calib_trial_num)
        & (work["trial_kss_raw"] > 0)
        & (work["trial_kss_raw"] <= max_calib_kss)
        & (work["end_sec"] <= calib_max_end_sec)
    )
    calib_df = work[calib_mask].copy()
    eval_df = work[work["trial_num"] > calib_trial_num].copy()

    all_subjects = sorted(int(s) for s in work["subject_id"].unique())
    calib_subjects = set(int(s) for s in calib_df["subject_id"].unique())
    eval_subjects = set(int(s) for s in eval_df["subject_id"].unique())
    eligible_subjects = sorted(calib_subjects & eval_subjects)
    excluded_subjects = sorted(set(all_subjects) - set(eligible_subjects))

    if len(eligible_subjects) < 2:
        raise ValueError(
            f"Need at least 2 calibration-eligible subjects; found {eligible_subjects}."
        )

    eval_eligible_df = eval_df[eval_df["subject_id"].isin(eligible_subjects)].reset_index(drop=True)

    # Standard dataset on the exact same evaluation rows for fair comparison
    std_ds = prepare_task_dataset(eval_eligible_df, cfg, task_name=task_name, modality=modality)

    # Compute per-subject baseline mean ONLY from calib_df
    feature_cols = std_ds.feature_names
    subj_means = calib_df.groupby("subject_id")[feature_cols].mean()

    rel_eval_df = eval_eligible_df.copy()
    rel_eval_df[feature_cols] = rel_eval_df[feature_cols].astype(float)
    for subj in eligible_subjects:
        s_mask = rel_eval_df["subject_id"] == subj
        baseline_vec = subj_means.loc[subj, feature_cols]
        # Subtract baseline mean; leave NaN features unchanged for fold-only imputation
        rel_eval_df.loc[s_mask, feature_cols] = (
            rel_eval_df.loc[s_mask, feature_cols].subtract(baseline_vec, axis=1)
        )

    rel_ds = prepare_task_dataset(rel_eval_df, cfg, task_name=task_name, modality=modality)

    return CalibrationComparisonDatasets(
        eligible_subjects=eligible_subjects,
        excluded_subjects=excluded_subjects,
        calibration_trial_num=calib_trial_num,
        standard_eval_dataset=std_ds,
        baseline_relative_dataset=rel_ds,
    )
