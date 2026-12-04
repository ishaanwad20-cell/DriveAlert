"""Feature contract definitions and strict schema validation for Module 5.4 inference."""

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple, Union

import numpy as np
import pandas as pd

from src.inference.exceptions import ArtifactNotFoundError, FeatureValidationError

FeatureInputType = Union[Mapping[str, Any], Sequence[Mapping[str, Any]], pd.DataFrame]


def _spec(
    name: str,
    modality: str,
    dtype: str,
    units: str,
    description: str,
    *,
    historical_required: bool = True,
    window_sec: float = 60.0,
    step_sec: float = 10.0,
    valid_min: float = -math.inf,
    valid_max: float = math.inf,
) -> Dict[str, Any]:
    """Construct a single standardized feature contract entry."""
    return {
        "name": name,
        "modality": modality,
        "dtype": dtype,
        "units": units,
        "computation_window_sec": window_sec,
        "step_sec": step_sec,
        "temporal_scope": "window_derived" if historical_required else "instantaneous",
        "requires_sliding_history": historical_required,
        "missing_data_policy": (
            "reject_at_inference (never fabricate missing sensor values; gate upstream window "
            "via face_present_pct >= 70.0% and valid_rr_count >= 20)"
        ),
        "valid_range": {
            "min": None if math.isinf(valid_min) else valid_min,
            "max": None if math.isinf(valid_max) else valid_max,
        },
        "description": description,
    }


def build_feature_contract() -> Dict[str, Dict[str, Any]]:
    """Return authoritative feature specifications matching configs/ml.yaml and Module 4."""
    specs = [
        _spec(
            "ear_mean",
            "vision",
            "float64",
            "ratio (dimensionless)",
            "Arithmetic mean of average left/right Eye Aspect Ratio across face-detected frames in 60s window.",
            valid_min=0.0,
            valid_max=1.5,
        ),
        _spec(
            "ear_std",
            "vision",
            "float64",
            "ratio (dimensionless)",
            "Population std (ddof=0) of average Eye Aspect Ratio across face-detected frames in 60s window.",
            valid_min=0.0,
            valid_max=1.0,
        ),
        _spec(
            "ear_min",
            "vision",
            "float64",
            "ratio (dimensionless)",
            "Minimum average Eye Aspect Ratio across face-detected frames in 60s window.",
            valid_min=0.0,
            valid_max=1.5,
        ),
        _spec(
            "ear_p10",
            "vision",
            "float64",
            "ratio (dimensionless)",
            "10th percentile of average Eye Aspect Ratio across face-detected frames in 60s window.",
            valid_min=0.0,
            valid_max=1.5,
        ),
        _spec(
            "mar_mean",
            "vision",
            "float64",
            "ratio (dimensionless)",
            "Arithmetic mean of 8-point inner-lip Mouth Aspect Ratio across face-detected frames in 60s window.",
            valid_min=0.0,
            valid_max=2.5,
        ),
        _spec(
            "mar_std",
            "vision",
            "float64",
            "ratio (dimensionless)",
            "Population std (ddof=0) of Mouth Aspect Ratio across face-detected frames in 60s window.",
            valid_min=0.0,
            valid_max=2.0,
        ),
        _spec(
            "mar_max",
            "vision",
            "float64",
            "ratio (dimensionless)",
            "Maximum Mouth Aspect Ratio across face-detected frames in 60s window.",
            valid_min=0.0,
            valid_max=3.0,
        ),
        _spec(
            "yawn_count",
            "vision",
            "int64",
            "count",
            "Sustained yawns completed in 60s window (MAR >= 0.60 sustained >= 1.2s).",
            valid_min=0.0,
        ),
        _spec(
            "blink_count",
            "vision",
            "int64",
            "count",
            "Completed OPEN->CLOSED(>=2 frames)->OPEN blink transitions inside 60s window.",
            valid_min=0.0,
        ),
        _spec(
            "blink_rate_bpm",
            "vision",
            "float64",
            "blinks/min",
            "Normalized blink frequency inside 60s window: blink_count * (60.0 / window_sec).",
            valid_min=0.0,
        ),
        _spec(
            "prolonged_closure_pct",
            "vision",
            "float64",
            "percent (%)",
            "Percentage of valid EAR frames in 60s window belonging to eye closures >= 0.8s.",
            valid_min=0.0,
            valid_max=100.0,
        ),
        _spec(
            "perclos_pct",
            "vision",
            "float64",
            "percent (%)",
            "Percentage of valid EAR frames in 60s window with EAR < 0.23.",
            valid_min=0.0,
            valid_max=100.0,
        ),
        _spec(
            "pose_pitch_mean",
            "vision",
            "float64",
            "degrees",
            "Mean valid solvePnP head pitch angle across 60s window (EMA alpha=0.35).",
            valid_min=-180.0,
            valid_max=180.0,
        ),
        _spec(
            "pose_pitch_std",
            "vision",
            "float64",
            "degrees",
            "Std of valid head pitch angle across 60s window.",
            valid_min=0.0,
            valid_max=180.0,
        ),
        _spec(
            "pose_yaw_mean",
            "vision",
            "float64",
            "degrees",
            "Mean valid solvePnP head yaw angle across 60s window.",
            valid_min=-180.0,
            valid_max=180.0,
        ),
        _spec(
            "pose_yaw_std",
            "vision",
            "float64",
            "degrees",
            "Std of valid head yaw angle across 60s window.",
            valid_min=0.0,
            valid_max=180.0,
        ),
        _spec(
            "pose_roll_mean",
            "vision",
            "float64",
            "degrees",
            "Mean valid solvePnP head roll angle across 60s window.",
            valid_min=-180.0,
            valid_max=180.0,
        ),
        _spec(
            "pose_roll_std",
            "vision",
            "float64",
            "degrees",
            "Std of valid head roll angle across 60s window.",
            valid_min=0.0,
            valid_max=180.0,
        ),
        _spec(
            "pose_valid_pct",
            "vision",
            "float64",
            "percent (%)",
            "Percentage of total frames in 60s window with geometrically valid head-pose estimate.",
            valid_min=0.0,
            valid_max=100.0,
        ),
        _spec(
            "hr_mean_bpm",
            "ecg",
            "float64",
            "bpm",
            "Mean heart rate from cleaned RR intervals inside 60s window (60000 / rr_mean_ms).",
            valid_min=20.0,
            valid_max=250.0,
        ),
        _spec(
            "rr_mean_ms",
            "ecg",
            "float64",
            "milliseconds (ms)",
            "Mean cleaned RR interval inside 60s window (physiological bounds 350-2000 ms + 25% ectopic filter).",
            valid_min=240.0,
            valid_max=3000.0,
        ),
        _spec(
            "sdnn_ms",
            "ecg",
            "float64",
            "milliseconds (ms)",
            "Sample standard deviation (ddof=1) of cleaned RR intervals in 60s window.",
            valid_min=0.0,
        ),
        _spec(
            "rmssd_ms",
            "ecg",
            "float64",
            "milliseconds (ms)",
            "Root mean square of successive cleaned RR interval differences in 60s window.",
            valid_min=0.0,
        ),
        _spec(
            "nn50_count",
            "ecg",
            "int64",
            "count",
            "Count of successive cleaned RR interval pairs differing by > 50 ms in 60s window.",
            valid_min=0.0,
        ),
        _spec(
            "pnn50_pct",
            "ecg",
            "float64",
            "percent (%)",
            "Percentage of successive cleaned RR interval differences exceeding 50 ms in 60s window.",
            valid_min=0.0,
            valid_max=100.0,
        ),
    ]
    return {item["name"]: item for item in specs}


def load_json_artifact(path: Union[str, Path], label: str = "artifact") -> Dict[str, Any]:
    """Load a UTF-8 JSON file and verify its existence and mapping structure."""
    resolved = Path(path)
    if not resolved.exists():
        raise ArtifactNotFoundError(f"Required {label} not found: {resolved}")
    with resolved.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise FeatureValidationError(f"Expected JSON object in {resolved}, got {type(data).__name__}.")
    return data


def coerce_feature_frame(inputs: FeatureInputType) -> Tuple[pd.DataFrame, bool]:
    """Convert single dict, list of dicts, or DataFrame into a copy DataFrame and is_single flag."""
    if isinstance(inputs, Mapping):
        if not inputs:
            raise FeatureValidationError("Input feature mapping is empty.")
        return pd.DataFrame([dict(inputs)]), True

    if isinstance(inputs, pd.DataFrame):
        if inputs.empty:
            raise FeatureValidationError("Input DataFrame contains zero rows.")
        if inputs.columns.has_duplicates:
            dups = list(inputs.columns[inputs.columns.duplicated()])
            raise FeatureValidationError(f"Input DataFrame contains duplicate columns: {dups}")
        return inputs.copy().reset_index(drop=True), False

    if isinstance(inputs, Sequence) and not isinstance(inputs, (str, bytes)):
        if len(inputs) == 0:
            raise FeatureValidationError("Input sequence of feature mappings is empty.")
        if not all(isinstance(row, Mapping) for row in inputs):
            raise FeatureValidationError("All items in batch sequence must be feature dictionaries.")
        return pd.DataFrame([dict(row) for row in inputs]), False

    raise FeatureValidationError(
        f"Unsupported feature input type '{type(inputs).__name__}'; "
        "expected Mapping[str, float], Sequence[Mapping[str, float]], or pandas.DataFrame."
    )


def validate_and_align_features(
    inputs: FeatureInputType,
    expected_features: Sequence[str],
    *,
    allow_extra_columns: bool = False,
    reject_non_finite: bool = True,
) -> Tuple[pd.DataFrame, bool]:
    """Strictly validate feature names, numeric types, finiteness, and column order.

    Returns (aligned_dataframe, is_single_observation). Never fabricates missing features.
    """
    expected = list(expected_features)
    if not expected:
        raise ValueError("expected_features must be non-empty.")

    df, is_single = coerce_feature_frame(inputs)
    present = list(df.columns)
    present_set = set(present)
    expected_set = set(expected)

    missing = [col for col in expected if col not in present_set]
    if missing:
        raise FeatureValidationError(
            f"Missing required feature(s) ({len(missing)}): {missing}"
        )

    unexpected = [col for col in present if col not in expected_set]
    if unexpected and not allow_extra_columns:
        raise FeatureValidationError(
            f"Unexpected feature column(s) rejected ({len(unexpected)}): {unexpected}"
        )

    aligned = df[expected].copy()

    # Validate each column as strictly numeric (reject bools, strings, objects, NaN, Inf)
    for col in expected:
        series = aligned[col]
        if pd.api.types.is_bool_dtype(series):
            raise FeatureValidationError(
                f"Feature '{col}' has boolean dtype; numeric float/int measurements are required."
            )
        if not pd.api.types.is_numeric_dtype(series):
            raise FeatureValidationError(
                f"Feature '{col}' must be numeric, found non-numeric dtype '{series.dtype}'."
            )
        arr = series.to_numpy(dtype=np.float64)
        if reject_non_finite and not np.all(np.isfinite(arr)):
            bad_rows = np.where(~np.isfinite(arr))[0].tolist()
            raise FeatureValidationError(
                f"Feature '{col}' contains non-finite values (NaN/Inf) at row indices {bad_rows}; "
                "real-time pipeline must explicitly gate missing/corrupt windows rather than feeding NaNs."
            )
        aligned[col] = arr

    return aligned, is_single
