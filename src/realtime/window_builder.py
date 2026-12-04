"""Constructs Module 4-compatible 60-second multimodal feature windows from rolling buffers."""

from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np

from src.data.feature_extractor import DataExtractionConfig, load_data_config
from src.ecg.config import ECGConfig, load_ecg_config
from src.ecg.hrv import compute_hrv_metrics
from src.ecg.preprocessing import preprocess_ecg
from src.ecg.r_peak_detector import detect_r_peaks
from src.realtime.buffers import ECGRollingBuffer, VisionRollingBuffer
from src.realtime.config import RealtimeConfig
from src.realtime.types import (
    SensorHealthStatus,
    StreamStatus,
    SynchronizedWindow,
    VisionObservation,
)


class WindowBuilder:
    """Reproduces exact Module 4 / M5.4 60s window vision and ECG/HRV feature definitions."""

    def __init__(
        self,
        rt_cfg: RealtimeConfig,
        *,
        data_cfg: Optional[DataExtractionConfig] = None,
        ecg_cfg: Optional[ECGConfig] = None,
    ) -> None:
        self.rt_cfg = rt_cfg
        self.data_cfg = data_cfg or load_data_config(rt_cfg.references.data_config)
        self.ecg_cfg = ecg_cfg or load_ecg_config(rt_cfg.references.ecg_config)

    def _compute_vision_features(
        self,
        obs_list: List[VisionObservation],
        start_sec: float,
        end_sec: float,
        cam_status: StreamStatus,
    ) -> Tuple[Optional[Dict[str, float]], bool, bool, SensorHealthStatus, int, float, List[str]]:
        """Extract the exact 19 Module 4 vision features and quality metadata."""
        q_cfg = self.rt_cfg.quality
        reasons: List[str] = []
        n_frames = len(obs_list)
        n_det = sum(1 for o in obs_list if o.face_detected)
        face_pct = (n_det / n_frames * 100.0) if n_frames > 0 else 0.0

        if not self.rt_cfg.camera.enabled:
            return None, False, False, SensorHealthStatus.UNAVAILABLE, n_det, face_pct, ["camera_disabled"]

        if n_frames == 0:
            status = (
                SensorHealthStatus.UNAVAILABLE
                if not cam_status.connected
                else SensorHealthStatus.STALE
            )
            return None, False, False, status, 0, 0.0, ["no_vision_observations_in_window"]

        staleness = end_sec - obs_list[-1].monotonic_sec
        if staleness > q_cfg.max_vision_staleness_sec:
            reasons.append(f"vision_stale:{staleness:.2f}s>{q_cfg.max_vision_staleness_sec:.2f}s")
            return None, False, False, SensorHealthStatus.STALE, n_det, face_pct, reasons

        if n_frames < q_cfg.min_vision_observations:
            reasons.append(
                f"insufficient_vision_frames:{n_frames}<{q_cfg.min_vision_observations}"
            )
            return None, True, False, SensorHealthStatus.DEGRADED, n_det, face_pct, reasons

        if face_pct < q_cfg.min_face_present_pct:
            reasons.append(
                f"low_face_coverage:{face_pct:.1f}%<{q_cfg.min_face_present_pct:.1f}%"
            )

        finite_ear_vals: List[float] = []
        finite_prolonged_flags: List[bool] = []
        finite_mar_vals: List[float] = []
        valid_pitches: List[float] = []
        valid_yaws: List[float] = []
        valid_rolls: List[float] = []

        for o in obs_list:
            if o.avg_ear is not None and np.isfinite(o.avg_ear):
                finite_ear_vals.append(float(o.avg_ear))
                finite_prolonged_flags.append(bool(o.prolonged_closure))
            if o.mar is not None and np.isfinite(o.mar):
                finite_mar_vals.append(float(o.mar))
            if (
                o.pose_valid
                and o.pose_pitch is not None
                and o.pose_yaw is not None
                and o.pose_roll is not None
                and np.isfinite(o.pose_pitch)
                and np.isfinite(o.pose_yaw)
                and np.isfinite(o.pose_roll)
            ):
                valid_pitches.append(float(o.pose_pitch))
                valid_yaws.append(float(o.pose_yaw))
                valid_rolls.append(float(o.pose_roll))

        ears = np.asarray(finite_ear_vals, dtype=np.float64)
        mars = np.asarray(finite_mar_vals, dtype=np.float64)
        pitches = np.asarray(valid_pitches, dtype=np.float64)
        yaws = np.asarray(valid_yaws, dtype=np.float64)
        rolls = np.asarray(valid_rolls, dtype=np.float64)

        if ears.size == 0 or mars.size == 0 or pitches.size == 0:
            reasons.append("incomplete_facial_or_pose_landmarks")
            return None, True, False, SensorHealthStatus.DEGRADED, n_det, face_pct, reasons

        ear_thr = float(self.data_cfg.ear_threshold)
        win_sec = max(1e-6, end_sec - start_sec)
        blink_cnt = int(sum(1 for o in obs_list if o.blink_detected_this_frame))
        yawn_cnt = int(sum(1 for o in obs_list if o.yawn_detected_this_frame))
        prolonged_arr = np.asarray(finite_prolonged_flags, dtype=bool)

        feats: Dict[str, float] = {
            "ear_mean": float(np.mean(ears)),
            "ear_std": float(np.std(ears)),
            "ear_min": float(np.min(ears)),
            "ear_p10": float(np.percentile(ears, 10)),
            "mar_mean": float(np.mean(mars)),
            "mar_std": float(np.std(mars)),
            "mar_max": float(np.max(mars)),
            "yawn_count": float(yawn_cnt),
            "blink_count": float(blink_cnt),
            "blink_rate_bpm": float(blink_cnt * (60.0 / win_sec)),
            "prolonged_closure_pct": float(np.sum(prolonged_arr) / ears.size * 100.0),
            "perclos_pct": float(np.sum(ears < ear_thr) / ears.size * 100.0),
            "pose_pitch_mean": float(np.mean(pitches)),
            "pose_pitch_std": float(np.std(pitches)),
            "pose_yaw_mean": float(np.mean(yaws)),
            "pose_yaw_std": float(np.std(yaws)),
            "pose_roll_mean": float(np.mean(rolls)),
            "pose_roll_std": float(np.std(rolls)),
            "pose_valid_pct": float(pitches.size / n_frames * 100.0),
        }

        all_finite = all(np.isfinite(v) for v in feats.values())
        vis_quality_ok = bool(all_finite and face_pct >= q_cfg.min_face_present_pct)
        health = SensorHealthStatus.GOOD if vis_quality_ok else SensorHealthStatus.DEGRADED
        return feats, True, vis_quality_ok, health, n_det, face_pct, reasons

    def _compute_ecg_features(
        self,
        ecg_buffer: ECGRollingBuffer,
        start_sec: float,
        end_sec: float,
        ecg_status: StreamStatus,
    ) -> Tuple[
        Optional[Dict[str, float]],
        bool,
        bool,
        SensorHealthStatus,
        int,
        Optional[float],
        float,
        int,
        int,
        float,
        bool,
        List[str],
    ]:
        """Condition raw ECG slice using Module 3 and compute the exact 6 HRV features."""
        q_cfg = self.rt_cfg.quality
        reasons: List[str] = []

        if not self.rt_cfg.ecg.enabled:
            return (
                None,
                False,
                False,
                SensorHealthStatus.UNAVAILABLE,
                0,
                None,
                0.0,
                0,
                0,
                0.0,
                False,
                ["ecg_disabled"],
            )

        ts, vals, sat_mask = ecg_buffer.get_window(start_sec, end_sec)
        n_samples = int(vals.size)
        if n_samples < 32:
            health = (
                SensorHealthStatus.UNAVAILABLE
                if not ecg_status.connected
                else SensorHealthStatus.DEGRADED
            )
            reasons.append(f"insufficient_ecg_samples:{n_samples}")
            return None, False, False, health, n_samples, None, 0.0, 0, 0, 0.0, False, reasons

        staleness = end_sec - float(ts[-1])
        win_sec = max(1e-6, end_sec - start_sec)
        span_sec = float(ts[-1] - ts[0])
        coverage_pct = min(100.0, span_sec / win_sec * 100.0)
        eff_fs = (n_samples - 1) / span_sec if span_sec > 0.0 else None
        sat_pct = float(np.mean(sat_mask) * 100.0) if sat_mask.size > 0 else 0.0
        flatline = bool(
            ecg_buffer.has_flatline_in_window(start_sec, end_sec)
            or float(np.std(vals)) <= self.rt_cfg.ecg.serial.flatline_std_epsilon
        )

        if staleness > q_cfg.max_ecg_staleness_sec:
            reasons.append(f"ecg_stale:{staleness:.2f}s>{q_cfg.max_ecg_staleness_sec:.2f}s")
            return (
                None,
                False,
                False,
                SensorHealthStatus.STALE,
                n_samples,
                eff_fs,
                coverage_pct,
                0,
                0,
                sat_pct,
                flatline,
                reasons,
            )

        if flatline:
            reasons.append("ecg_flatline_detected")
            return (
                None,
                True,
                False,
                SensorHealthStatus.DEGRADED,
                n_samples,
                eff_fs,
                coverage_pct,
                0,
                0,
                sat_pct,
                True,
                reasons,
            )

        if sat_pct >= 20.0:
            reasons.append(f"ecg_saturation_high:{sat_pct:.1f}%")
            return (
                None,
                True,
                False,
                SensorHealthStatus.DEGRADED,
                n_samples,
                eff_fs,
                coverage_pct,
                0,
                0,
                sat_pct,
                False,
                reasons,
            )

        if coverage_pct < q_cfg.min_ecg_coverage_pct or eff_fs is None or eff_fs <= 0.0:
            reasons.append(
                f"low_ecg_coverage:{coverage_pct:.1f}%<{q_cfg.min_ecg_coverage_pct:.1f}%"
            )
            return (
                None,
                True,
                False,
                SensorHealthStatus.DEGRADED,
                n_samples,
                eff_fs,
                coverage_pct,
                0,
                0,
                sat_pct,
                False,
                reasons,
            )

        # Ensure uniform sampling grid for Module 3 IIR bandpass/notch filters
        target_fs = float(self.rt_cfg.ecg.sampling_rate_hz)
        dts = np.diff(ts)
        rel_jitter = float(np.std(dts) / max(1e-9, np.mean(dts))) if dts.size > 1 else 0.0
        needs_resample = (
            abs(eff_fs - target_fs) > self.rt_cfg.ecg.edf_notch_resample_tol_hz
            or rel_jitter > 0.05
        )

        if needs_resample:
            n_uniform = max(32, int(round(span_sec * target_fs)) + 1)
            uniform_ts = np.linspace(float(ts[0]), float(ts[-1]), n_uniform)
            proc_signal = np.interp(uniform_ts, ts, vals)
            fs_proc = target_fs
        else:
            proc_signal = vals
            fs_proc = eff_fs

        try:
            filtered = preprocess_ecg(
                proc_signal, sampling_rate_hz=fs_proc, config=self.ecg_cfg.preprocessing
            )
            r_peaks = detect_r_peaks(
                filtered, sampling_rate_hz=fs_proc, config=self.ecg_cfg.r_peak
            )
            hrv = compute_hrv_metrics(
                r_peaks.rr_intervals_ms,
                config=self.ecg_cfg.hrv,
                min_rr_ms=self.ecg_cfg.r_peak.min_rr_ms,
                max_rr_ms=self.ecg_cfg.r_peak.max_rr_ms,
            )
        except Exception as exc:
            reasons.append(f"ecg_processing_error:{exc}")
            return (
                None,
                True,
                False,
                SensorHealthStatus.DEGRADED,
                n_samples,
                eff_fs,
                coverage_pct,
                0,
                0,
                sat_pct,
                False,
                reasons,
            )

        total_rr = hrv.valid_rr_count + hrv.rejected_rr_count
        rej_ratio = (hrv.rejected_rr_count / total_rr) if total_rr > 0 else 1.0

        if not hrv.valid or hrv.valid_rr_count < q_cfg.min_valid_rr_count:
            reasons.append(
                f"insufficient_valid_rr:{hrv.valid_rr_count}<{q_cfg.min_valid_rr_count}"
            )
            return (
                None,
                True,
                False,
                SensorHealthStatus.DEGRADED,
                n_samples,
                eff_fs,
                coverage_pct,
                hrv.valid_rr_count,
                hrv.rejected_rr_count,
                sat_pct,
                False,
                reasons,
            )

        if rej_ratio > q_cfg.max_ecg_rejected_rr_ratio:
            reasons.append(
                f"high_ecg_artifact_ratio:{rej_ratio:.2f}>{q_cfg.max_ecg_rejected_rr_ratio:.2f}"
            )
            return (
                None,
                True,
                False,
                SensorHealthStatus.DEGRADED,
                n_samples,
                eff_fs,
                coverage_pct,
                hrv.valid_rr_count,
                hrv.rejected_rr_count,
                sat_pct,
                False,
                reasons,
            )

        if (
            hrv.mean_hr_bpm is None
            or hrv.mean_rr_ms is None
            or hrv.sdnn_ms is None
            or hrv.rmssd_ms is None
            or hrv.pnn50_pct is None
        ):
            reasons.append("ecg_hrv_metric_missing")
            return (
                None,
                True,
                False,
                SensorHealthStatus.DEGRADED,
                n_samples,
                eff_fs,
                coverage_pct,
                hrv.valid_rr_count,
                hrv.rejected_rr_count,
                sat_pct,
                False,
                reasons,
            )

        feats: Dict[str, float] = {
            "hr_mean_bpm": float(hrv.mean_hr_bpm),
            "rr_mean_ms": float(hrv.mean_rr_ms),
            "sdnn_ms": float(hrv.sdnn_ms),
            "rmssd_ms": float(hrv.rmssd_ms),
            "nn50_count": float(hrv.nn50_count),
            "pnn50_pct": float(hrv.pnn50_pct),
        }
        all_finite = all(np.isfinite(v) for v in feats.values())
        ecg_quality_ok = bool(all_finite)
        health = SensorHealthStatus.GOOD if ecg_quality_ok else SensorHealthStatus.DEGRADED
        return (
            feats if all_finite else None,
            True,
            ecg_quality_ok,
            health,
            n_samples,
            eff_fs,
            coverage_pct,
            hrv.valid_rr_count,
            hrv.rejected_rr_count,
            sat_pct,
            False,
            reasons,
        )

    def build_window(
        self,
        *,
        window_index: int,
        start_sec: float,
        end_sec: float,
        vision_buffer: VisionRollingBuffer,
        ecg_buffer: ECGRollingBuffer,
        cam_status: StreamStatus,
        ecg_status: StreamStatus,
    ) -> SynchronizedWindow:
        """Assemble a complete SynchronizedWindow with quality flags and features."""
        obs_list = vision_buffer.get_window(start_sec, end_sec)
        (
            vis_feats,
            vis_avail,
            vis_ok,
            vis_health,
            n_det,
            face_pct,
            vis_reasons,
        ) = self._compute_vision_features(obs_list, start_sec, end_sec, cam_status)

        (
            ecg_feats,
            ecg_avail,
            ecg_ok,
            ecg_health,
            ecg_n,
            ecg_fs,
            ecg_cov,
            valid_rr,
            rej_rr,
            sat_pct,
            flatline,
            ecg_reasons,
        ) = self._compute_ecg_features(ecg_buffer, start_sec, end_sec, ecg_status)

        now_iso = datetime.now(timezone.utc).isoformat()
        start_iso = obs_list[0].wall_time_iso if obs_list else now_iso
        end_iso = obs_list[-1].wall_time_iso if obs_list else now_iso

        missing_feats: List[str] = []
        if vis_feats is None:
            missing_feats.append("vision_all_19")
        if ecg_feats is None:
            missing_feats.append("ecg_all_6")

        return SynchronizedWindow(
            window_id=f"win-{window_index:05d}",
            window_index=window_index,
            window_start_monotonic_sec=float(start_sec),
            window_end_monotonic_sec=float(end_sec),
            window_start_iso=start_iso,
            window_end_iso=end_iso,
            window_duration_sec=float(end_sec - start_sec),
            vision_available=vis_avail and vis_feats is not None,
            ecg_available=ecg_avail and ecg_feats is not None,
            vision_quality_ok=vis_ok,
            ecg_quality_ok=ecg_ok,
            vision_status=vis_health,
            ecg_status=ecg_health,
            vision_observation_count=len(obs_list),
            vision_detected_count=n_det,
            face_detection_pct=float(face_pct),
            ecg_sample_count=ecg_n,
            ecg_effective_fs_hz=float(ecg_fs) if ecg_fs is not None else None,
            ecg_coverage_pct=float(ecg_cov),
            valid_rr_count=valid_rr,
            rejected_rr_count=rej_rr,
            ecg_saturated_pct=float(sat_pct),
            ecg_flatline=bool(flatline),
            vision_features=vis_feats,
            ecg_features=ecg_feats,
            missing_features=missing_feats,
            reasons=vis_reasons + ecg_reasons,
        )
