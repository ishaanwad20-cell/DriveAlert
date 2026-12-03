# DriveAlert Module 2 — Computer Vision Architecture & Calculations

> **Scope Notice:** Module 2 implements real-time webcam capture, facial landmark detection, and behavioral indicator extraction (`EAR`, `MAR`, blink count/rate, `PERCLOS`, and 3D head pose). These indicators alone do **not** establish that a driver is drowsy; machine-learning classification and multimodal ECG/HRV fusion are reserved for later modules.

---

## 1. Architecture Overview

The computer vision module is structured as decoupled components under `src/vision/`, configured via `configs/vision.yaml`:

```text
WebcamCapture (src/vision/webcam.py)
   │  BGR frame + monotonic FPS
   ▼
FaceLandmarkDetector (src/vision/face_detector.py)
   │  478 3D facial landmarks + bounding box (MediaPipe FaceLandmarker Tasks API)
   ├──► compute_ear / compute_mar / YawnDetector (src/vision/metrics.py)
   ├──► BlinkDetector (src/vision/blink_detector.py)
   ├──► PERCLOSCalculator (src/vision/perclos.py)
   └──► HeadPoseEstimator (src/vision/head_pose.py)
          │
          ▼
VisionVisualizer (src/vision/visualizer.py)
   │  Annotated frame with landmarks, bounding box, axes, and metrics HUD
   ▼
DriverVisionMonitor (src/vision/pipeline.py) & CLI (src/vision/__main__.py)
```

### Module Responsibilities

| File | Responsibility |
| :--- | :--- |
| `src/vision/config.py` | Loads and validates `configs/vision.yaml` into typed dataclasses. |
| `src/vision/webcam.py` | Opens/releases the camera (`AVFoundation` on macOS), computes rolling FPS, and surfaces clear macOS permission errors. |
| `src/vision/face_detector.py` | Wraps MediaPipe `FaceLandmarker` (`RunningMode.VIDEO`), returns pixel/normalized landmarks and face bounding box, and handles missing faces safely. |
| `src/vision/metrics.py` | Implements `compute_ear`, `compute_mar`, coordinate validation, and sustained-opening `YawnDetector`. |
| `src/vision/blink_detector.py` | Finite-state (`OPEN`/`CLOSED`) blink counter and sliding-window blink rate (blinks/min). |
| `src/vision/perclos.py` | Sliding-window Percentage of Eye Closure (`PERCLOS`) over valid detected frames plus face-coverage tracking. |
| `src/vision/head_pose.py` | Estimates `(pitch, yaw, roll)` in degrees using 6-point 3D–2D `cv2.solvePnP` and `cv2.RQDecomp3x3`. |
| `src/vision/visualizer.py` | Renders OpenCV overlay (face box, eye/mouth landmarks, 3D axes, and color-coded behavioral indicator HUD). |
| `src/vision/pipeline.py` | Connects capture, detection, metrics, and rendering in a graceful `Q`-exit loop. |
| `src/vision/__main__.py` | CLI entry point (`python -m src.vision`). |

---

## 2. Landmark Model Source & Purpose

- **Library:** `mediapipe` (`1.2.3`, Tasks Vision API: `mediapipe.tasks.python.vision.FaceLandmarker`)
- **Model Bundle:** `models/face_landmarker.task` (float16 v1)
- **Official Source:** Google MediaPipe Models (`https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`)
- **Purpose:** Detects the driver's face and estimates 478 3D facial landmarks on Apple Silicon CPU (XNNPACK delegate) without requiring TensorFlow or PyTorch runtime dependencies.

---

## 3. Mathematical Calculations

### A. Eye Aspect Ratio (EAR)

For 6 ordered eye landmarks $[P_1, P_2, P_3, P_4, P_5, P_6]$ (outer corner, two upper-lid points, inner corner, two lower-lid points):

$$\text{EAR} = \frac{\|P_2 - P_6\| + \|P_3 - P_5\|}{2 \cdot \|P_1 - P_4\|}$$

- **Default MediaPipe Indices:**
  - Right eye: `[33, 160, 158, 133, 153, 144]`
  - Left eye: `[362, 385, 387, 263, 373, 380]`
- Left EAR, Right EAR, and Average EAR $= (\text{EAR}_{\text{left}} + \text{EAR}_{\text{right}}) / 2$ are reported per frame.
- Default threshold in `configs/vision.yaml`: `0.23` (configurable in the `0.20–0.25` range).

### B. Mouth Aspect Ratio (MAR) & Yawn Indication

For 8 inner-lip landmarks $[P_1, P_2, P_3, P_4, P_5, P_6, P_7, P_8]$ (corners $P_1, P_5$ and three vertical inner-lip pairs $(P_2, P_8), (P_3, P_7), (P_4, P_6)$):

$$\text{MAR} = \frac{\|P_2 - P_8\| + \|P_3 - P_7\| + \|P_4 - P_6\|}{2 \cdot \|P_1 - P_5\|}$$

- **Default MediaPipe Indices:** `[78, 82, 13, 312, 308, 317, 14, 87]`
- **Yawn Filtering (`YawnDetector`):** To avoid flagging normal speaking or brief mouth motion as a yawn, `MAR >= mar.threshold` (default `0.60`) must persist continuously for at least `yawn_min_duration_sec` (default `1.2 s`) before incrementing `yawn_count` once per opening cycle.

### C. Blink Detection & Blink Rate

`BlinkDetector` uses a two-state machine (`OPEN` / `CLOSED`):
1. `OPEN -> CLOSED`: Triggered only after `EAR < blink.ear_threshold` for `min_closed_frames` consecutive frames (default `2`), filtering single-frame noise.
2. `CLOSED -> OPEN`: Triggered when `EAR >= blink.ear_threshold`, incrementing `blink_count` **once** per closure-reopening cycle.
3. **Prolonged Closure Protection:** While eyes stay closed, `blink_count` does not increment again. If closure exceeds `prolonged_closure_sec` (default `0.8 s`), `prolonged_closure` is flagged visually until reopening.
4. **Blink Rate (blinks/min):** Completed blink timestamps inside `[now - rate_window_sec, now]` are scaled to per-minute rate using `effective_window = min(max(elapsed, min_rate_elapsed_sec), rate_window_sec)`.

### D. PERCLOS

`PERCLOSCalculator` maintains a sliding time window (`window_sec`, default `60.0 s`) of frame observations:

$$\text{PERCLOS (\%)} = 100 \times \frac{\text{Valid Closed Frames in Window}}{\text{Valid Face Frames in Window}}$$

- Frames where the face is missing (`EAR is None`) are **not** counted as closed eyes; instead, `face_present_pct` tracks detection coverage within the window so missing detections are handled transparently.

### E. Head Pose Estimation

`HeadPoseEstimator` maps 6 canonical 3D facial anchor points (nose tip `1`, chin `152`, eye outer corners `263`/`33`, mouth corners `291`/`61`) to their detected 2D pixel coordinates using `cv2.solvePnP` (`SOLVEPNP_ITERATIVE`) and an approximate pinhole camera matrix ($f_x = f_y = \text{frame\_width}$, principal point at image center).

- Rotation vector `rvec` is converted via `cv2.Rodrigues` and decomposed with `cv2.RQDecomp3x3` into `(pitch, yaw, roll)` in degrees, optionally smoothed with an exponential moving average (`smoothing_alpha`).
- Degenerate landmark spreads (`< min_landmark_spread_px`), non-finite outputs, `solvePnP` failures, and behind-camera translations (`tvec[2] <= 0`) are rejected cleanly as `Unavailable`.

---

## 4. Known Limitations

1. **Single-Modality Behavioral Signals:** Eye closure, yawning, and head tilt are indirect behavioral indicators—they do not establish clinical drowsiness or driver impairment on their own.
2. **Unvalidated Fixed Thresholds:** Default `EAR` (`0.23`), `MAR` (`0.60`), and `PERCLOS` (`15%`) thresholds are heuristic starting points and vary across individuals, camera angles, and eye shapes.
3. **Environmental Sensitivity:** Poor lighting, backlighting, rapid motion blur, eyeglasses glare, sunglasses, or partial face occlusion can degrade landmark accuracy.
4. **Approximate Camera Intrinsics:** `HeadPoseEstimator` assumes zero lens distortion and focal length equal to image width rather than calibrated camera intrinsics.
