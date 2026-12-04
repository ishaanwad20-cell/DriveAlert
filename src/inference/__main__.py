"""CLI entrypoint for inspecting exported models or running schema-validated inference."""

import argparse
import json
from pathlib import Path
from typing import Optional, Sequence

import pandas as pd

from src.inference.predictor import DriveAlertPredictor


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run DriveAlert inference CLI verification or batch/single prediction."""
    parser = argparse.ArgumentParser(description="DriveAlert Module 5.4 Inference CLI")
    parser.add_argument(
        "--models-dir",
        default="models/final",
        help="Path to exported final model artifacts directory.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify registry, SHA-256 checksums, and reload all exported models.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Registered model ID to run (defaults to KSS primary if omitted with --input).",
    )
    parser.add_argument(
        "--input",
        default=None,
        help="Path to JSON dict/list or CSV feature file for offline inference.",
    )
    parser.add_argument(
        "--allow-missing-modality",
        action="store_true",
        help="Allow unimodal fallback for late-fusion models when one modality is omitted.",
    )
    parser.add_argument(
        "--decisions",
        action="store_true",
        help="Include experimental decision-layer states in JSON output.",
    )
    args = parser.parse_args(argv)

    predictor = DriveAlertPredictor(models_dir=args.models_dir, verify_checksums=True)

    if args.verify or args.input is None:
        loaded = []
        for mid in predictor.list_available_models():
            art = predictor.get_model(mid)
            loaded.append(
                {
                    "model_id": art.model_id,
                    "task": art.task,
                    "modality": art.modality,
                    "n_features": len(art.feature_names),
                    "is_late_fusion": art.is_late_fusion,
                    "supports_probabilities": art.supports_probabilities,
                    "artifact_sha256": art.artifact_sha256,
                }
            )
        print(json.dumps({"models_dir": str(Path(args.models_dir).resolve()), "verified_models": loaded}, indent=2))
        if args.input is None:
            return 0

    in_path = Path(args.input)
    if not in_path.exists():
        raise FileNotFoundError(f"Input feature file not found: {in_path}")

    if in_path.suffix.lower() == ".csv":
        features = pd.read_csv(in_path)
    else:
        with in_path.open("r", encoding="utf-8") as handle:
            features = json.load(handle)

    model_id = args.model or predictor.kss_model_id
    res = predictor.predict_model(
        model_id,
        features,
        include_decisions=args.decisions,
        allow_missing_modality=args.allow_missing_modality,
    )
    print(json.dumps(res.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
