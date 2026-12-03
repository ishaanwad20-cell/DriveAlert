"""DROZY trial discovery, validation, and metadata indexing."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple, Union

import numpy as np


@dataclass
class DROZYTrial:
    """Validated file paths and trial-level metadata for a single DROZY session."""

    trial_id: str
    subject_id: int
    trial_num: int
    edf_path: Path
    video_path: Path
    timestamp_path: Path
    pvt_path: Path
    interp_path: Path
    kss_raw: int
    has_auto_landmarks_s2: bool
    has_auto_landmarks_s3: bool


@dataclass
class DROZYInventory:
    """Summary of discovered, valid, and missing DROZY trials."""

    root: Path
    trials: List[DROZYTrial]
    missing_trial_ids: List[str] = field(default_factory=list)
    missing_auto_s2_ids: List[str] = field(default_factory=list)
    missing_auto_s3_ids: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def parse_kss_table(kss_path: Union[str, Path]) -> Dict[Tuple[int, int], int]:
    """Parse DROZY KSS.txt (14 subjects x 3 trials) into {(subject_id, trial_num): kss}.

    KSS is a discrete pre-trial score (1-9; 0 denotes an unrecorded trial such as 7-1).
    """
    path = Path(kss_path)
    if not path.exists():
        raise FileNotFoundError(f"KSS file not found: {path}")

    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        raise ValueError(f"KSS file is empty: {path}")

    scores: Dict[Tuple[int, int], int] = {}
    for subj_idx, line in enumerate(lines, start=1):
        parts = line.split()
        if len(parts) != 3:
            raise ValueError(f"Expected 3 KSS columns for subject {subj_idx}, got {len(parts)}: {line!r}")
        for trial_idx, token in enumerate(parts, start=1):
            val = int(token)
            if not (0 <= val <= 9):
                raise ValueError(f"Invalid KSS score {val} at subject {subj_idx} trial {trial_idx}")
            scores[(subj_idx, trial_idx)] = val
    return scores


def _parse_trial_id(stem: str) -> Tuple[int, int]:
    parts = stem.split("-")
    if len(parts) != 2:
        raise ValueError(f"Unexpected DROZY trial identifier '{stem}'; expected '<subject>-<trial>'.")
    return int(parts[0]), int(parts[1])


def discover_drozy_trials(
    drozy_root: Union[str, Path] = "data/external/drozy/raw",
) -> DROZYInventory:
    """Discover and validate all available DROZY trials without modifying source files."""
    root = Path(drozy_root)
    if not root.exists():
        raise FileNotFoundError(f"DROZY root directory not found: {root}")

    kss_scores = parse_kss_table(root / "KSS.txt")
    expected_subjects = sorted({subj for subj, _ in kss_scores})

    trials: List[DROZYTrial] = []
    missing_trial_ids: List[str] = []
    missing_auto_s2_ids: List[str] = []
    missing_auto_s3_ids: List[str] = []
    warnings: List[str] = []

    for subj in expected_subjects:
        for tnum in (1, 2, 3):
            trial_id = f"{subj}-{tnum}"
            edf_path = root / "psg" / f"{trial_id}.edf"
            video_path = root / "videos_i8" / f"{trial_id}.mp4"
            timestamp_path = root / "timestamps" / f"{trial_id}.txt"
            pvt_path = root / "pvt-rt" / f"{trial_id}.csv"
            interp_path = root / "interpIndices" / f"{trial_id}.txt"

            required = [edf_path, video_path, timestamp_path, pvt_path, interp_path]
            missing_files = [p.name for p in required if not p.exists()]
            if len(missing_files) == len(required):
                missing_trial_ids.append(trial_id)
                continue
            if missing_files:
                warnings.append(f"Trial {trial_id} skipped due to missing files: {missing_files}")
                missing_trial_ids.append(trial_id)
                continue

            kss_raw = kss_scores.get((subj, tnum), 0)
            if kss_raw <= 0:
                warnings.append(f"Trial {trial_id} has invalid/unrecorded KSS score ({kss_raw}).")

            has_s2 = (root / "annotations-auto" / f"{trial_id}-s2.txt").exists()
            has_s3 = (root / "annotations-auto" / f"{trial_id}-s3.txt").exists()
            if not has_s2:
                missing_auto_s2_ids.append(trial_id)
            if not has_s3:
                missing_auto_s3_ids.append(trial_id)

            trials.append(
                DROZYTrial(
                    trial_id=trial_id,
                    subject_id=subj,
                    trial_num=tnum,
                    edf_path=edf_path,
                    video_path=video_path,
                    timestamp_path=timestamp_path,
                    pvt_path=pvt_path,
                    interp_path=interp_path,
                    kss_raw=kss_raw,
                    has_auto_landmarks_s2=has_s2,
                    has_auto_landmarks_s3=has_s3,
                )
            )

    # Sort deterministically by (subject_id, trial_num)
    trials.sort(key=lambda t: (t.subject_id, t.trial_num))

    # Check if there are any unexpected EDFs not covered by KSS.txt
    discovered_ids = {t.trial_id for t in trials}
    for edf in sorted((root / "psg").glob("*.edf")):
        if edf.name.startswith("._"):
            continue
        subj, tnum = _parse_trial_id(edf.stem)
        if f"{subj}-{tnum}" not in discovered_ids:
            warnings.append(f"Unexpected EDF not indexed: {edf.name}")

    return DROZYInventory(
        root=root,
        trials=trials,
        missing_trial_ids=missing_trial_ids,
        missing_auto_s2_ids=missing_auto_s2_ids,
        missing_auto_s3_ids=missing_auto_s3_ids,
        warnings=warnings,
    )
