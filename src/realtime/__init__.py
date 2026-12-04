"""DriveAlert Module 6: Real-time multimodal camera + ECG/HRV integration backend."""

from src.realtime.buffers import ECGRollingBuffer, VisionRollingBuffer
from src.realtime.camera_worker import CameraWorker, FrameSource, VideoReplaySource
from src.realtime.config import RealtimeConfig, load_realtime_config, validate_realtime_config
from src.realtime.ecg_worker import (
    ECGAcquisitionError,
    ECGInputAdapter,
    ECGWorker,
    ReplayECGAdapter,
    SerialECGAdapter,
)
from src.realtime.feature_adapter import AdaptedFeatureBundle, FeatureAdapter
from src.realtime.inference_engine import RealtimeInferenceEngine
from src.realtime.monitor import RealtimeMonitor
from src.realtime.pipeline import RealtimePipeline
from src.realtime.synchronizer import MultimodalSynchronizer
from src.realtime.types import (
    ECGSampleBlock,
    PipelineStatus,
    RealtimePredictionOutput,
    SensorHealthStatus,
    StreamStatus,
    SynchronizedWindow,
    VisionObservation,
)
from src.realtime.window_builder import WindowBuilder

__all__ = [
    "AdaptedFeatureBundle",
    "CameraWorker",
    "ECGAcquisitionError",
    "ECGInputAdapter",
    "ECGRollingBuffer",
    "ECGSampleBlock",
    "ECGWorker",
    "FeatureAdapter",
    "FrameSource",
    "MultimodalSynchronizer",
    "PipelineStatus",
    "RealtimeConfig",
    "RealtimeInferenceEngine",
    "RealtimeMonitor",
    "RealtimePipeline",
    "RealtimePredictionOutput",
    "ReplayECGAdapter",
    "SensorHealthStatus",
    "SerialECGAdapter",
    "StreamStatus",
    "SynchronizedWindow",
    "VideoReplaySource",
    "VisionObservation",
    "VisionRollingBuffer",
    "WindowBuilder",
    "load_realtime_config",
    "validate_realtime_config",
]
