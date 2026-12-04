"""Safe artifact loading, checksum verification, and registry validation for Module 5.4."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import joblib

from src.inference.exceptions import (
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    RegistryError,
)
from src.inference.schema import load_json_artifact


def compute_sha256(file_path: Union[str, Path]) -> str:
    """Compute hex SHA-256 checksum for an artifact file."""
    path = Path(file_path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class LoadedModelArtifact:
    """Validated in-memory representation of a frozen Module 5.4 model artifact."""

    model_id: str
    model_version: str
    task: str
    modality: str
    artifact_path: Path
    artifact_sha256: str
    is_late_fusion: bool
    supports_probabilities: bool
    supports_decision_function: bool
    feature_names: List[str]
    class_mapping: Dict[int, str]
    estimator: Optional[Any]
    fusion_bundle: Optional[Dict[str, Any]]
    metadata: Dict[str, Any]


class ModelLoader:
    """Controlled loader resolving exported models strictly from a trusted registry directory."""

    def __init__(
        self,
        models_dir: Union[str, Path] = "models/final",
        verify_checksums: bool = True,
    ) -> None:
        self.models_dir = Path(models_dir).resolve()
        self.verify_checksums = bool(verify_checksums)
        if not self.models_dir.exists() or not self.models_dir.is_dir():
            raise ArtifactNotFoundError(
                f"Exported models directory does not exist: {self.models_dir}"
            )

        self.registry_path = self.models_dir / "model_registry.json"
        self.feature_schema_path = self.models_dir / "feature_schema.json"
        self.registry = self._load_registry()
        self.feature_schema = load_json_artifact(self.feature_schema_path, label="feature schema")

    def _load_registry(self) -> Dict[str, Any]:
        try:
            reg = load_json_artifact(self.registry_path, label="model registry")
        except ArtifactNotFoundError:
            raise
        except Exception as exc:
            raise RegistryError(f"Malformed model registry '{self.registry_path}': {exc}") from exc

        models = reg.get("models")
        if not isinstance(models, dict) or not models:
            raise RegistryError("Model registry must contain a non-empty 'models' mapping.")
        return reg

    def list_model_ids(self) -> List[str]:
        """Return registered export model identifiers."""
        return list(self.registry["models"].keys())

    def get_default_model_id(self, task_name: str) -> str:
        """Resolve the default selected model ID for a supported task."""
        defaults = self.registry.get("selected_defaults", {})
        if task_name not in defaults or not defaults[task_name]:
            raise RegistryError(
                f"No production model is registered for task '{task_name}'. "
                "Continuous PVT regression is intentionally excluded."
            )
        return str(defaults[task_name])

    def _resolve_contained_path(self, filename: str) -> Path:
        """Prevent path traversal outside models_dir."""
        if not filename or "/" in filename or "\\" in filename or ".." in filename:
            raise ArtifactIntegrityError(
                f"Unsafe artifact filename '{filename}' rejected; expected basename inside models_dir."
            )
        candidate = (self.models_dir / filename).resolve()
        if candidate.parent != self.models_dir:
            raise ArtifactIntegrityError(
                f"Artifact path escapes trusted directory: {candidate}"
            )
        return candidate

    def load(self, model_id: str) -> LoadedModelArtifact:
        """Load, verify checksum, and validate schema compatibility for a registered model."""
        models = self.registry["models"]
        if model_id not in models:
            raise RegistryError(
                f"Unknown model_id '{model_id}'; registered models: {list(models.keys())}"
            )

        entry = dict(models[model_id])
        filename = str(entry.get("artifact_filename", ""))
        artifact_path = self._resolve_contained_path(filename)
        if not artifact_path.exists():
            raise ArtifactNotFoundError(f"Model artifact file missing: {artifact_path}")

        expected_sha = str(entry.get("artifact_sha256", ""))
        actual_sha = compute_sha256(artifact_path)
        if self.verify_checksums:
            if not expected_sha:
                raise ArtifactIntegrityError(
                    f"Registry entry for '{model_id}' is missing 'artifact_sha256'."
                )
            if actual_sha != expected_sha:
                raise ArtifactIntegrityError(
                    f"SHA-256 checksum mismatch for '{model_id}': "
                    f"expected {expected_sha}, got {actual_sha}."
                )

        payload = joblib.load(artifact_path)
        expected_features = [str(c) for c in entry.get("feature_names", [])]
        if not expected_features:
            raise RegistryError(f"Registry entry for '{model_id}' specifies no feature_names.")

        is_late_fusion = bool(entry.get("is_late_fusion", False))
        schema_models = self.feature_schema.get("models", {})
        if model_id in schema_models:
            schema_cols = [f["name"] for f in schema_models[model_id].get("features", [])]
            if schema_cols != expected_features:
                raise ArtifactIntegrityError(
                    f"Feature schema mismatch for '{model_id}' between model_registry.json and feature_schema.json."
                )

        estimator: Optional[Any] = None
        fusion_bundle: Optional[Dict[str, Any]] = None

        if is_late_fusion:
            if not isinstance(payload, dict) or payload.get("artifact_type") != "late_fusion_dual_pipeline":
                raise ArtifactIntegrityError(
                    f"Late-fusion artifact '{model_id}' must be a valid 'late_fusion_dual_pipeline' bundle."
                )
            vis_pipe = payload.get("vision_pipeline")
            ecg_pipe = payload.get("ecg_pipeline")
            vis_cols = list(payload.get("vision_feature_names", []))
            ecg_cols = list(payload.get("ecg_feature_names", []))
            if vis_pipe is None or ecg_pipe is None:
                raise ArtifactIntegrityError(
                    f"Late-fusion bundle '{model_id}' missing 'vision_pipeline' or 'ecg_pipeline'."
                )
            if vis_cols + ecg_cols != expected_features:
                raise ArtifactIntegrityError(
                    f"Late-fusion feature mismatch for '{model_id}': bundle features do not match registry."
                )
            if getattr(vis_pipe, "n_features_in_", len(vis_cols)) != len(vis_cols):
                raise ArtifactIntegrityError("Vision pipeline n_features_in_ mismatch.")
            if getattr(ecg_pipe, "n_features_in_", len(ecg_cols)) != len(ecg_cols):
                raise ArtifactIntegrityError("ECG pipeline n_features_in_ mismatch.")
            fusion_bundle = payload
        else:
            if not hasattr(payload, "predict"):
                raise ArtifactIntegrityError(
                    f"Loaded artifact for '{model_id}' has no .predict() method."
                )
            n_in = getattr(payload, "n_features_in_", None)
            if n_in is not None and int(n_in) != len(expected_features):
                raise ArtifactIntegrityError(
                    f"Loaded pipeline '{model_id}' expects {n_in} features, "
                    f"but registry declares {len(expected_features)}."
                )
            if hasattr(payload, "feature_names_in_"):
                trained_cols = [str(c) for c in payload.feature_names_in_]
                if trained_cols != expected_features:
                    raise ArtifactIntegrityError(
                        f"Loaded pipeline feature_names_in_ mismatch for '{model_id}'."
                    )
            estimator = payload

        class_map = {int(k): str(v) for k, v in (entry.get("class_mapping", {}) or {}).items()}
        return LoadedModelArtifact(
            model_id=model_id,
            model_version=str(entry.get("model_version", "1.0.0")),
            task=str(entry["task"]),
            modality=str(entry["modality"]),
            artifact_path=artifact_path,
            artifact_sha256=actual_sha,
            is_late_fusion=is_late_fusion,
            supports_probabilities=bool(entry.get("supports_probabilities", False)),
            supports_decision_function=bool(entry.get("supports_decision_function", False)),
            feature_names=expected_features,
            class_mapping=class_map,
            estimator=estimator,
            fusion_bundle=fusion_bundle,
            metadata=entry,
        )
