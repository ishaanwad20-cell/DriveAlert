"""DriveAlert Module 4: DROZY dataset indexing, synchronization, feature extraction, and splitting."""

from src.data.drozy_index import DROZYInventory, DROZYTrial, discover_drozy_trials, parse_kss_table
from src.data.feature_extractor import (
    DataExtractionConfig,
    TrialExtractionLog,
    extract_drozy_dataset,
    extract_trial_features,
    load_data_config,
)
from src.data.splits import (
    SubjectSplit,
    generate_grouped_kfold_splits,
    generate_loso_splits,
    verify_split_integrity,
)
from src.data.sync import (
    PVTEvent,
    TrialSyncData,
    align_trial_modalities,
    parse_pvt_events,
    parse_video_timestamps,
    validate_all_trials_sync,
)

__all__ = [
    "DROZYInventory",
    "DROZYTrial",
    "DataExtractionConfig",
    "PVTEvent",
    "SubjectSplit",
    "TrialExtractionLog",
    "TrialSyncData",
    "align_trial_modalities",
    "discover_drozy_trials",
    "extract_drozy_dataset",
    "extract_trial_features",
    "generate_grouped_kfold_splits",
    "generate_loso_splits",
    "load_data_config",
    "parse_kss_table",
    "parse_pvt_events",
    "parse_video_timestamps",
    "validate_all_trials_sync",
    "verify_split_integrity",
]
