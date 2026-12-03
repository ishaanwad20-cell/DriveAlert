"""Synchronized multimodal feature extraction (Module 2 Vision + Module 3 ECG/HRV) for DROZY."""

import json
import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import cv2
import numpy as np
import pandas as pd
import yaml

from src.data.drozy_index import DROZYTrial, discover_drozy_trials
from src.data.sync import TrialSyncData, align_trial_modalities
from src.ecg.config import ECGConfig, load_ecg_config
from src.ecg.hrv import compute_hrv_metrics
from src.ecg.pipeline import ECGProcessor
from src.vision.blink_detector import BlinkDetector
from src.vision.config import (
    DEFAULT_LEFT_EYE_INDICES,
    DEFAULT_MOUTH_INDICES,
    DEFAULT_RIGHT_EYE_INDICES,
    DetectorConfig,
    HeadPoseConfig,
)
from src.vision.face_detector import FaceLandmarkDetector, extract_landmark_subset
from src.vision.head_pose import HeadPoseEstimator
from src.vision.metrics import YawnDetector, compute_ear, compute_mar

logger = logging.getLogger(__name__)


@dataclass
class DataExtractionConfig:
    """Configuration for Module 4 synchronized feature extraction."""

    drozy_root: str = "data/external/drozy/raw"
    output_features_path: str = "data/features/drozy_windows_60s_10s.csv"
    output_summary_path: str = "data/features/drozy_extraction_summary.json"
    max_start_offset_ms: float = 1500.0
    max_cam_sync_diff_ratio: float = 0.05
    window_sec: float = 60.0
    step_sec: float = 10.0
    trial_duration_sec: float = 600.0
    model_path: str = "models/face_landmarker.task"
    min_face_detection_confidence: float = 0.25
    min_face_presence_confidence: float = 0.25
    min_tracking_confidence: float = 0.25
    use_clahe_fallback: bool = True
    ear_threshold: float = 0.23
    mar_threshold: float = 0.60
    yawn_min_duration_sec: float = 1.2
    blink_min_closed_frames: int = 2
    prolonged_closure_sec: float = 0.8
    ecg_config_path: str = "configs/ecg.yaml"
    min_face_present_pct: float = 70.0
    min_valid_rr_count: int = 20
    kss_alert_max: int = 5
    kss_drowsy_min: int = 7


def load_data_config(config_path: Union[str, Path] = "configs/data.yaml") -> DataExtractionConfig:
    """Load Module 4 data/feature extraction configuration from YAML."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Data configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    sync = raw.get("sync", {})
    win = raw.get("windowing", {})
    vis = raw.get("vision", {})
    ecg = raw.get("ecg", {})
    qual = raw.get("quality", {})
    lbl = raw.get("labels", {})

    cfg = DataExtractionConfig(
        drozy_root=raw.get("drozy_root", "data/external/drozy/raw"),
        output_features_path=raw.get("output_features_path", "data/features/drozy_windows_60s_10s.csv"),
        output_summary_path=raw.get("output_summary_path", "data/features/drozy_extraction_summary.json"),
        max_start_offset_ms=float(sync.get("max_start_offset_ms", 1500.0)),
        max_cam_sync_diff_ratio=float(sync.get("max_cam_sync_diff_ratio", 0.05)),
        window_sec=float(win.get("window_sec", 60.0)),
        step_sec=float(win.get("step_sec", 10.0)),
        trial_duration_sec=float(win.get("trial_duration_sec", 600.0)),
        model_path=str(vis.get("model_path", "models/face_landmarker.task")),
        min_face_detection_confidence=float(vis.get("min_face_detection_confidence", 0.25)),
        min_face_presence_confidence=float(vis.get("min_face_presence_confidence", 0.25)),
        min_tracking_confidence=float(vis.get("min_tracking_confidence", 0.25)),
        use_clahe_fallback=bool(vis.get("use_clahe_fallback", True)),
        ear_threshold=float(vis.get("ear_threshold", 0.23)),
        mar_threshold=float(vis.get("mar_threshold", 0.60)),
        yawn_min_duration_sec=float(vis.get("yawn_min_duration_sec", 1.2)),
        blink_min_closed_frames=int(vis.get("blink_min_closed_frames", 2)),
        prolonged_closure_sec=float(vis.get("prolonged_closure_sec", 0.8)),
        ecg_config_path=str(ecg.get("config_path", "configs/ecg.yaml")),
        min_face_present_pct=float(qual.get("min_face_present_pct", 70.0)),
        min_valid_rr_count=int(qual.get("min_valid_rr_count", 20)),
        kss_alert_max=int(lbl.get("kss_alert_max", 5)),
        kss_drowsy_min=int(lbl.get("kss_drowsy_min", 7)),
    )
    if cfg.window_sec <= 0.0 or cfg.step_sec <= 0.0:
        raise ValueError("window_sec and step_sec must be positive.")
    return cfg


@dataclass
class TrialExtractionLog:
    """Audit log for one processed DROZY trial."""

    trial_id: str
    subject_id: int
    trial_num: int
    nominal_video_fps: float
    effective_video_fps: float
    total_frames: int
    detected_frames: int
    clahe_recoveries: int
    face_present_pct: float
    ecg_peaks: int
    ecg_valid_rr_overall: int
    ecg_rejected_rr_overall: int
    windows_total: int
    windows_quality_ok: int
    windows_rejected: int
    sync_ok: bool
    warnings: List[str] = field(default_factory=list)


def _apply_clahe_bgr(frame_bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    return cv2.cvtColor(clahe, cv2.COLOR_GRAY2BGR)


def _safe_stat(values: np.ndarray, fn: Any) -> float:
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return float("nan")
    return float(fn(finite))


def _kss_binary_label(kss_raw: int, alert_max: int, drowsy_min: int) -> float:
    if kss_raw <= 0:
        return float("nan")
    if kss_raw <= alert_max:
        return 0.0
    if kss_raw >= drowsy_min:
        return 1.0
    return float("nan")


def _kss_3class_label(kss_raw: int) -> float:
    if kss_raw <= 0:
        return float("nan")
    if kss_raw <= 4:
        return 0.0
    if kss_raw <= 6:
        return 1.0
    return 2.0


def extract_trial_features(
    trial: DROZYTrial,
    cfg: DataExtractionConfig,
    ecg_cfg: Optional[ECGConfig] = None,
) -> Tuple[List[Dict[str, Any]], TrialExtractionLog]:
    """Extract synchronized 60s/10s multimodal feature windows for a single DROZY trial."""
    resolved_ecg_cfg = ecg_cfg or load_ecg_config(cfg.ecg_config_path)
    sync_data: TrialSyncData = align_trial_modalities(
        trial,
        max_start_offset_ms=cfg.max_start_offset_ms,
        max_cam_sync_diff_ratio=cfg.max_cam_sync_diff_ratio,
    )

    # 1. Process ECG via Module 3
    ecg_res = ECGProcessor(resolved_ecg_cfg).process_edf(trial.edf_path)
    peak_times = ecg_res.r_peaks.peak_times_sec

    # 2. Extract frame-level vision indicators directly from MP4 using Module 2
    det_cfg = DetectorConfig(
        model_path=cfg.model_path,
        num_faces=1,
        min_face_detection_confidence=cfg.min_face_detection_confidence,
        min_face_presence_confidence=cfg.min_face_presence_confidence,
        min_tracking_confidence=cfg.min_tracking_confidence,
    )
    blink_det = BlinkDetector(
        ear_threshold=cfg.ear_threshold,
        min_closed_frames=cfg.blink_min_closed_frames,
        rate_window_sec=cfg.window_sec,
        prolonged_closure_sec=cfg.prolonged_closure_sec,
    )
    yawn_det = YawnDetector(
        mar_threshold=cfg.mar_threshold,
        min_duration_sec=cfg.yawn_min_duration_sec,
    )
    pose_est = HeadPoseEstimator(HeadPoseConfig(smoothing_alpha=1.0))

    frame_times = sync_data.video_frame_times_sec
    n_expected = int(frame_times.size)

    f_t = np.zeros(n_expected, dtype=np.float64)
    f_det = np.zeros(n_expected, dtype=bool)
    f_ear = np.full(n_expected, np.nan, dtype=np.float64)
    f_mar = np.full(n_expected, np.nan, dtype=np.float64)
    f_blink_edge = np.zeros(n_expected, dtype=bool)
    f_prolonged = np.zeros(n_expected, dtype=bool)
    f_yawn_edge = np.zeros(n_expected, dtype=bool)
    f_pitch = np.full(n_expected, np.nan, dtype=np.float64)
    f_yaw = np.full(n_expected, np.nan, dtype=np.float64)
    f_roll = np.full(n_expected, np.nan, dtype=np.float64)
    f_pose_ok = np.zeros(n_expected, dtype=bool)

    clahe_recoveries = 0
    prev_yawn_count = 0
    actual_frames = 0

    cap = cv2.VideoCapture(str(trial.video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open DROZY video: {trial.video_path}")

    try:
        with FaceLandmarkDetector(det_cfg) as detector:
            for idx in range(n_expected):
                ret, frame = cap.read()
                if not ret or frame is None:
                    break
                actual_frames += 1
                t_sec = float(frame_times[idx])
                f_t[idx] = t_sec
                ts_ms = max(1, int(round(t_sec * 1000.0)) + 1)

                face_res = detector.detect(frame, ts_ms)
                if not face_res.detected and cfg.use_clahe_fallback:
                    clahe_frame = _apply_clahe_bgr(frame)
                    face_res = detector.detect(clahe_frame, ts_ms)
                    if face_res.detected:
                        clahe_recoveries += 1

                avg_ear: Optional[float] = None
                mar: Optional[float] = None

                if face_res.detected and face_res.landmarks_px is not None:
                    f_det[idx] = True
                    l_pts = extract_landmark_subset(face_res.landmarks_px, DEFAULT_LEFT_EYE_INDICES)
                    r_pts = extract_landmark_subset(face_res.landmarks_px, DEFAULT_RIGHT_EYE_INDICES)
                    m_pts = extract_landmark_subset(face_res.landmarks_px, DEFAULT_MOUTH_INDICES)

                    try:
                        if l_pts is not None and r_pts is not None:
                            avg_ear = 0.5 * (compute_ear(l_pts) + compute_ear(r_pts))
                            f_ear[idx] = avg_ear
                    except ValueError:
                        avg_ear = None

                    try:
                        if m_pts is not None:
                            mar = compute_mar(m_pts)
                            f_mar[idx] = mar
                    except ValueError:
                        mar = None

                    h, w = frame.shape[:2]
                    pose = pose_est.estimate(face_res.landmarks_px, w, h)
                    if pose.valid and pose.pitch is not None and pose.yaw is not None and pose.roll is not None:
                        f_pose_ok[idx] = True
                        f_pitch[idx] = pose.pitch
                        f_yaw[idx] = pose.yaw
                        f_roll[idx] = pose.roll

                b_stat = blink_det.update(avg_ear, t_sec)
                y_stat = yawn_det.update(mar, t_sec)
                f_blink_edge[idx] = b_stat.blink_detected_this_frame
                f_prolonged[idx] = b_stat.prolonged_closure
                if y_stat.yawn_count > prev_yawn_count:
                    f_yawn_edge[idx] = True
                    prev_yawn_count = y_stat.yawn_count
    finally:
        cap.release()

    if actual_frames < n_expected:
        f_t = f_t[:actual_frames]
        f_det = f_det[:actual_frames]
        f_ear = f_ear[:actual_frames]
        f_mar = f_mar[:actual_frames]
        f_blink_edge = f_blink_edge[:actual_frames]
        f_prolonged = f_prolonged[:actual_frames]
        f_yawn_edge = f_yawn_edge[:actual_frames]
        f_pitch = f_pitch[:actual_frames]
        f_yaw = f_yaw[:actual_frames]
        f_roll = f_roll[:actual_frames]
        f_pose_ok = f_pose_ok[:actual_frames]

    # 3. Aggregate synchronized windows
    total_dur = min(cfg.trial_duration_sec, float(sync_data.edf_duration_sec))
    rows: List[Dict[str, Any]] = []
    valid_pvt = [ev for ev in sync_data.pvt_events if not ev.is_false_start]

    kss_bin = _kss_binary_label(trial.kss_raw, cfg.kss_alert_max, cfg.kss_drowsy_min)
    kss_3 = _kss_3class_label(trial.kss_raw)

    win_idx = 0
    start_sec = 0.0
    ok_windows = 0
    rej_windows = 0

    while start_sec + cfg.window_sec <= total_dur + 1e-9:
        end_sec = start_sec + cfg.window_sec
        is_last = (end_sec + cfg.step_sec) > (total_dur + 1e-9)
        w_mask = (f_t >= start_sec) & ((f_t <= end_sec) if is_last else (f_t < end_sec))

        n_frames = int(np.sum(w_mask))
        n_det = int(np.sum(f_det[w_mask])) if n_frames > 0 else 0
        face_pct = (n_det / n_frames * 100.0) if n_frames > 0 else 0.0

        ears = f_ear[w_mask]
        finite_ears = ears[np.isfinite(ears)]
        mars = f_mar[w_mask]
        pitches = f_pitch[w_mask]
        yaws = f_yaw[w_mask]
        rolls = f_roll[w_mask]

        if finite_ears.size > 0:
            perclos_pct = float(np.sum(finite_ears < cfg.ear_threshold) / finite_ears.size * 100.0)
            prolonged_pct = float(np.sum(f_prolonged[w_mask][np.isfinite(ears)]) / finite_ears.size * 100.0)
        else:
            perclos_pct = float("nan")
            prolonged_pct = float("nan")

        blink_cnt = int(np.sum(f_blink_edge[w_mask]))
        blink_rate_bpm = blink_cnt * (60.0 / cfg.window_sec)
        yawn_cnt = int(np.sum(f_yawn_edge[w_mask]))
        pose_valid_pct = (float(np.sum(f_pose_ok[w_mask])) / n_frames * 100.0) if n_frames > 0 else 0.0

        # ECG window HRV using Module 3
        in_peaks = peak_times[(peak_times >= start_sec) & (peak_times <= end_sec)]
        rr_win = np.diff(in_peaks) * 1000.0 if in_peaks.size >= 2 else np.array([], dtype=np.float64)
        hrv = compute_hrv_metrics(
            rr_win,
            config=resolved_ecg_cfg.hrv,
            min_rr_ms=resolved_ecg_cfg.r_peak.min_rr_ms,
            max_rr_ms=resolved_ecg_cfg.r_peak.max_rr_ms,
        )

        # Window-local PVT targets
        win_pvt = [
            ev
            for ev in valid_pvt
            if (start_sec <= ev.stimulus_time_sec <= end_sec if is_last else start_sec <= ev.stimulus_time_sec < end_sec)
        ]
        pvt_count = len(win_pvt)
        if pvt_count > 0:
            rts = np.array([ev.rt_ms for ev in win_pvt], dtype=np.float64)
            pvt_mean_rt = float(np.mean(rts))
            pvt_med_rt = float(np.median(rts))
            pvt_lapses = int(sum(1 for ev in win_pvt if ev.is_lapse))
            pvt_lapse_rate = float(pvt_lapses / pvt_count)
            pvt_has_lapse = 1.0 if pvt_lapses >= 1 else 0.0
        else:
            pvt_mean_rt = float("nan")
            pvt_med_rt = float("nan")
            pvt_lapses = 0
            pvt_lapse_rate = float("nan")
            pvt_has_lapse = float("nan")

        # Quality gates
        reasons: List[str] = []
        vis_ok = n_frames > 0 and face_pct >= cfg.min_face_present_pct
        if not vis_ok:
            reasons.append("low_face_coverage")
        ecg_ok = bool(hrv.valid and hrv.valid_rr_count >= cfg.min_valid_rr_count)
        if not ecg_ok:
            reasons.append("insufficient_valid_rr")
        qual_ok = vis_ok and ecg_ok
        if qual_ok:
            ok_windows += 1
        else:
            rej_windows += 1

        rows.append(
            {
                "subject_id": trial.subject_id,
                "trial_num": trial.trial_num,
                "trial_id": trial.trial_id,
                "window_idx": win_idx,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "nominal_video_fps": sync_data.nominal_video_fps,
                "effective_video_fps": round(sync_data.effective_video_fps, 3),
                "n_video_frames": n_frames,
                "n_detected_frames": n_det,
                "face_present_pct": round(face_pct, 3),
                "sync_ok": sync_data.sync_ok,
                "ear_mean": _safe_stat(ears, np.mean),
                "ear_std": _safe_stat(ears, np.std),
                "ear_min": _safe_stat(ears, np.min),
                "ear_p10": _safe_stat(ears, lambda x: np.percentile(x, 10)),
                "mar_mean": _safe_stat(mars, np.mean),
                "mar_std": _safe_stat(mars, np.std),
                "mar_max": _safe_stat(mars, np.max),
                "yawn_count": yawn_cnt,
                "blink_count": blink_cnt,
                "blink_rate_bpm": blink_rate_bpm,
                "prolonged_closure_pct": prolonged_pct,
                "perclos_pct": perclos_pct,
                "pose_pitch_mean": _safe_stat(pitches, np.mean),
                "pose_pitch_std": _safe_stat(pitches, np.std),
                "pose_yaw_mean": _safe_stat(yaws, np.mean),
                "pose_yaw_std": _safe_stat(yaws, np.std),
                "pose_roll_mean": _safe_stat(rolls, np.mean),
                "pose_roll_std": _safe_stat(rolls, np.std),
                "pose_valid_pct": round(pose_valid_pct, 3),
                "hr_mean_bpm": hrv.mean_hr_bpm if hrv.mean_hr_bpm is not None else float("nan"),
                "rr_mean_ms": hrv.mean_rr_ms if hrv.mean_rr_ms is not None else float("nan"),
                "sdnn_ms": hrv.sdnn_ms if hrv.sdnn_ms is not None else float("nan"),
                "rmssd_ms": hrv.rmssd_ms if hrv.rmssd_ms is not None else float("nan"),
                "nn50_count": hrv.nn50_count,
                "pnn50_pct": hrv.pnn50_pct if hrv.pnn50_pct is not None else float("nan"),
                "valid_rr_count": hrv.valid_rr_count,
                "rejected_rr_count": hrv.rejected_rr_count,
                "vision_quality_ok": vis_ok,
                "ecg_quality_ok": ecg_ok,
                "quality_ok": qual_ok,
                "rejection_reason": ";".join(reasons),
                "trial_kss_raw": trial.kss_raw,
                "trial_kss_binary": kss_bin,
                "trial_kss_3class": kss_3,
                "kss_target_scope": "trial_level_pre_test",
                "pvt_stim_count": pvt_count,
                "pvt_mean_rt_ms": pvt_mean_rt,
                "pvt_median_rt_ms": pvt_med_rt,
                "pvt_lapse_count": pvt_lapses,
                "pvt_lapse_rate": pvt_lapse_rate,
                "pvt_has_lapse": pvt_has_lapse,
            }
        )
        win_idx += 1
        start_sec += cfg.step_sec

    overall_face_pct = (float(np.sum(f_det)) / actual_frames * 100.0) if actual_frames > 0 else 0.0
    log = TrialExtractionLog(
        trial_id=trial.trial_id,
        subject_id=trial.subject_id,
        trial_num=trial.trial_num,
        nominal_video_fps=sync_data.nominal_video_fps,
        effective_video_fps=round(sync_data.effective_video_fps, 3),
        total_frames=actual_frames,
        detected_frames=int(np.sum(f_det)),
        clahe_recoveries=clahe_recoveries,
        face_present_pct=round(overall_face_pct, 2),
        ecg_peaks=int(peak_times.size),
        ecg_valid_rr_overall=ecg_res.overall_hrv.valid_rr_count,
        ecg_rejected_rr_overall=ecg_res.overall_hrv.rejected_rr_count,
        windows_total=len(rows),
        windows_quality_ok=ok_windows,
        windows_rejected=rej_windows,
        sync_ok=sync_data.sync_ok,
        warnings=list(sync_data.warnings),
    )
    return rows, log


def _worker_extract_trial(args: Tuple[DROZYTrial, DataExtractionConfig, ECGConfig]) -> Tuple[List[Dict[str, Any]], TrialExtractionLog]:
    trial, cfg, ecg_cfg = args
    return extract_trial_features(trial, cfg, ecg_cfg=ecg_cfg)


def extract_drozy_dataset(
    cfg: Optional[DataExtractionConfig] = None,
    trial_ids: Optional[Sequence[str]] = None,
    max_workers: int = 1,
    save_outputs: bool = True,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Run synchronized feature extraction across all (or selected) DROZY trials."""
    data_cfg = cfg or load_data_config()
    ecg_cfg = load_ecg_config(data_cfg.ecg_config_path)
    inventory = discover_drozy_trials(data_cfg.drozy_root)

    trials = inventory.trials
    if trial_ids is not None:
        wanted = set(trial_ids)
        trials = [t for t in trials if t.trial_id in wanted]

    all_rows: List[Dict[str, Any]] = []
    trial_logs: List[TrialExtractionLog] = []

    if max_workers > 1 and len(trials) > 1:
        tasks = [(t, data_cfg, ecg_cfg) for t in trials]
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_worker_extract_trial, task): task[0].trial_id for task in tasks}
            for fut in as_completed(futures):
                rows, tlog = fut.result()
                all_rows.extend(rows)
                trial_logs.append(tlog)
                logger.info(
                    "Trial %s: frames=%d/%d (%.1f%%), windows=%d/%d OK",
                    tlog.trial_id,
                    tlog.detected_frames,
                    tlog.total_frames,
                    tlog.face_present_pct,
                    tlog.windows_quality_ok,
                    tlog.windows_total,
                )
    else:
        for t in trials:
            rows, tlog = extract_trial_features(t, data_cfg, ecg_cfg=ecg_cfg)
            all_rows.extend(rows)
            trial_logs.append(tlog)
            logger.info(
                "Trial %s: frames=%d/%d (%.1f%%), windows=%d/%d OK",
                tlog.trial_id,
                tlog.detected_frames,
                tlog.total_frames,
                tlog.face_present_pct,
                tlog.windows_quality_ok,
                tlog.windows_total,
            )

    df = pd.DataFrame(all_rows)
    if not df.empty:
        df = df.sort_values(["subject_id", "trial_num", "window_idx"]).reset_index(drop=True)
    trial_logs.sort(key=lambda x: (x.subject_id, x.trial_num))

    total_windows = len(df)
    ok_windows = int(df["quality_ok"].sum()) if not df.empty else 0
    rej_windows = total_windows - ok_windows

    summary: Dict[str, Any] = {
        "trials_indexed": len(inventory.trials),
        "trials_processed": len(trial_logs),
        "missing_trial_ids": inventory.missing_trial_ids,
        "missing_auto_s2_count": len(inventory.missing_auto_s2_ids),
        "missing_auto_s3_count": len(inventory.missing_auto_s3_ids),
        "total_windows": total_windows,
        "quality_ok_windows": ok_windows,
        "rejected_windows": rej_windows,
        "rejection_reasons_counts": (
            df.loc[~df["quality_ok"], "rejection_reason"].value_counts().to_dict()
            if not df.empty and rej_windows > 0
            else {}
        ),
        "trials": [tlog.__dict__ for tlog in trial_logs],
    }

    if save_outputs:
        feat_path = Path(data_cfg.output_features_path)
        feat_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(feat_path, index=False)

        sum_path = Path(data_cfg.output_summary_path)
        sum_path.parent.mkdir(parents=True, exist_ok=True)
        sum_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    return df, summary
