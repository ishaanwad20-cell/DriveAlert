"""Simulated multi-device fleet package for Module 9 validation."""

from src.backend.simulator.fleet_simulator import (
    FleetSimulationConfig,
    FleetSimulationSummary,
    build_simulated_decision_event,
    run_fleet_simulation,
)

__all__ = [
    "FleetSimulationConfig",
    "FleetSimulationSummary",
    "build_simulated_decision_event",
    "run_fleet_simulation",
]
