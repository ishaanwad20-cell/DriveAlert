"""Stable inference interface for DriveAlert Module 5.4 exported models."""

from src.inference.decision import (
    DecisionPolicy,
    DecisionResult,
    DecisionState,
    DecisionThresholds,
    QualityContext,
)
from src.inference.exceptions import (
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    FeatureValidationError,
    InferenceError,
    RegistryError,
)
from src.inference.model_loader import LoadedModelArtifact, ModelLoader, compute_sha256
from src.inference.predictor import DriveAlertPredictor, PredictionResult
from src.inference.schema import build_feature_contract, validate_and_align_features

__all__ = [
    "ArtifactIntegrityError",
    "ArtifactNotFoundError",
    "DecisionPolicy",
    "DecisionResult",
    "DecisionState",
    "DecisionThresholds",
    "DriveAlertPredictor",
    "FeatureValidationError",
    "InferenceError",
    "LoadedModelArtifact",
    "ModelLoader",
    "PredictionResult",
    "QualityContext",
    "RegistryError",
    "build_feature_contract",
    "compute_sha256",
    "validate_and_align_features",
]
