"""Custom exception types for DriveAlert inference and artifact loading."""


class InferenceError(Exception):
    """Base exception for DriveAlert model loading, schema validation, and inference."""


class ArtifactNotFoundError(InferenceError):
    """Raised when an expected model artifact, registry, or schema file is missing."""


class ArtifactIntegrityError(InferenceError):
    """Raised when artifact checksum verification or compatibility checks fail."""


class RegistryError(InferenceError):
    """Raised when model_registry.json is missing, malformed, or lacks a requested model ID."""


class FeatureValidationError(InferenceError):
    """Raised when inference inputs violate the required feature contract or contain invalid numbers."""
