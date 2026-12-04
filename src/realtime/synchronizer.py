"""Synchronizes monotonic 60s rolling windows on configurable 10s step boundaries."""

from typing import Optional, Tuple

from src.realtime.buffers import ECGRollingBuffer, VisionRollingBuffer
from src.realtime.config import RealtimeConfig
from src.realtime.types import StreamStatus, SynchronizedWindow
from src.realtime.window_builder import WindowBuilder


class MultimodalSynchronizer:
    """Enforces 60s warm-up, prevents duplicate emissions, and builds step-aligned windows."""

    def __init__(
        self,
        rt_cfg: RealtimeConfig,
        window_builder: WindowBuilder,
        *,
        start_monotonic_sec: Optional[float] = None,
    ) -> None:
        self.rt_cfg = rt_cfg
        self.window_builder = window_builder
        self._start_monotonic: Optional[float] = (
            float(start_monotonic_sec) if start_monotonic_sec is not None else None
        )
        self._next_emit_monotonic: Optional[float] = None
        self._window_index: int = 0

    def _resolve_stream_anchor(
        self,
        vision_buffer: VisionRollingBuffer,
        ecg_buffer: ECGRollingBuffer,
        now_monotonic_sec: float,
    ) -> Tuple[float, float]:
        """Establish stream origin and latest observation/clock time safely."""
        v_stats = vision_buffer.snapshot_stats()
        e_stats = ecg_buffer.snapshot_stats()

        earliest_candidates = [
            x for x in (v_stats["earliest_sec"], e_stats["earliest_sec"]) if x is not None
        ]
        if self._start_monotonic is None:
            self._start_monotonic = (
                min(earliest_candidates) if earliest_candidates else float(now_monotonic_sec)
            )
        if self._next_emit_monotonic is None:
            warmup = float(self.rt_cfg.windowing.warmup_sec)
            win_dur = float(self.rt_cfg.windowing.window_duration_sec)
            self._next_emit_monotonic = self._start_monotonic + max(warmup, win_dur)

        latest_candidates = [
            x for x in (v_stats["latest_sec"], e_stats["latest_sec"]) if x is not None
        ]
        if self.rt_cfg.replay.playback_speed != 1.0 and len(latest_candidates) == 2:
            # In accelerated/unthrottled dual replay, align to the slower enabled stream
            # so neither fast-replayed modality triggers premature partial windows.
            effective_now = max(float(now_monotonic_sec), min(latest_candidates))
        else:
            effective_now = max([float(now_monotonic_sec)] + latest_candidates)
        return self._start_monotonic, effective_now

    def warmup_remaining_sec(
        self,
        vision_buffer: VisionRollingBuffer,
        ecg_buffer: ECGRollingBuffer,
        now_monotonic_sec: float,
    ) -> float:
        """Return remaining warm-up duration in seconds before first inference window."""
        _, eff_now = self._resolve_stream_anchor(vision_buffer, ecg_buffer, now_monotonic_sec)
        assert self._next_emit_monotonic is not None
        return max(0.0, self._next_emit_monotonic - eff_now)

    def poll_window(
        self,
        vision_buffer: VisionRollingBuffer,
        ecg_buffer: ECGRollingBuffer,
        cam_status: StreamStatus,
        ecg_status: StreamStatus,
        *,
        now_monotonic_sec: float,
    ) -> Optional[SynchronizedWindow]:
        """Emit one SynchronizedWindow if the next step boundary has been reached."""
        _, eff_now = self._resolve_stream_anchor(vision_buffer, ecg_buffer, now_monotonic_sec)
        assert self._next_emit_monotonic is not None

        if eff_now + 1e-9 < self._next_emit_monotonic:
            return None

        win_dur = float(self.rt_cfg.windowing.window_duration_sec)
        step_sec = float(self.rt_cfg.windowing.step_interval_sec)

        end_sec = self._next_emit_monotonic
        start_sec = end_sec - win_dur
        self._window_index += 1
        win = self.window_builder.build_window(
            window_index=self._window_index,
            start_sec=start_sec,
            end_sec=end_sec,
            vision_buffer=vision_buffer,
            ecg_buffer=ecg_buffer,
            cam_status=cam_status,
            ecg_status=ecg_status,
        )
        # Advance exactly by step_sec (prevents drift or duplicate window emissions)
        self._next_emit_monotonic += step_sec
        return win
