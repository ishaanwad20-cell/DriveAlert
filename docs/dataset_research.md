# DriveAlert — Dataset Research & Source Audit

> **Phase Scope:** Research, verification, and compatibility audit prior to any dataset downloads, ECG algorithm implementation, or ML training.  
> **Strict Data Rule:** No datasets have been downloaded. Unverified attributes are marked `UNKNOWN`. Raw ECG, RR/IBI intervals, heart rate, and precomputed HRV features are tracked separately and never treated as interchangeable.

---

## Task 1 — Source-by-Source Audit

### 1. PMC11819803 — Essahraui et al. (2025) *(Benchmark Paper, Not a Dataset)*
- **Official Publication Name:** *Real-Time Driver Drowsiness Detection Using Facial Analysis and Machine Learning Techniques* (*Sensors*, Vol. 25, No. 3, Article 812; DOI: `10.3390/s25030812`, PMID: `39943451`, PMCID: `PMC11819803`)
- **Primary URL:** `https://pmc.ncbi.nlm.nih.gov/articles/PMC11819803/`
- **Authors & Year:** Siham Essahraui, Ismail Lamaakal, Ikhlas El Hamly, Yassine Maleh, Ibrahim Ouahbi, Khalid El Makkaoui, Mouncef Filali Bouami, Paweł Pławiak, Osama Alfarraj, Ahmed A. Abd El-Latif (2025)
- **Participants / Recordings / Duration:** N/A — secondary benchmarking study; collects no original participant recordings. Evaluates algorithms on three existing public vision datasets: **NTHUDDD**, **YawDD**, and **UTA-RLDD**.
- **Available Modalities:** Vision-only benchmarks (evaluated on third-party facial video/image datasets).
- **Cardiac Signal Breakdown:**
  - Raw ECG: **None** (ECG/EEG mentioned only in background literature review).
  - RR intervals: **None**.
  - Heart rate: **None**.
  - Precomputed HRV features: **None**.
- **Video & Facial Landmarks:** Evaluates third-party datasets; releases no new video or landmark dataset.
- **Drowsiness Labels / KSS:** Inherits underlying labels from NTHUDDD, YawDD, and UTA-RLDD.
- **Sampling Rates / Timestamps / Formats:** N/A (references third-party mirrors on Kaggle and UTA-RLDD site).
- **Download Procedure:** Open-access full text and PDF on PMC (`https://pmc.ncbi.nlm.nih.gov/articles/PMC11819803/`).
- **License & Restrictions:** Creative Commons Attribution 4.0 International (**CC BY 4.0**) for the article.
- **Citation Requirement:** Essahraui et al., *Sensors* 2025, 25(3), 812 (`10.3390/s25030812`).

---

### 2. YawDD — Yawning Detection Dataset
- **Official Dataset Name:** *YawDD: Yawning Detection Dataset* (IEEE DataPort DOI: `10.21227/e1qm-hb90`)
- **Primary URL:** `https://ieee-dataport.org/open-access/yawdd-yawning-detection-dataset`
- **Authors & Year:** Shabnam Abtahi, Mona Omidyeganeh, Shervin Shirmohammadi, Behnoosh Hariri (University of Ottawa; ACM MMSys **2014**; IEEE DataPort record created Aug 2020)
- **Participants:** Set 2 explicitly includes **29 subjects**; Set 1 includes 322 videos (3–4 per subject). Exact total participant count is not stated on the IEEE DataPort abstract page (`UNKNOWN` from DataPort page alone; cited as **107 subjects** — 57 M, 50 F — in peer literature such as PMC13039290 Table 1).
- **Total Recordings & Duration:** **351 videos** total (Set 1 under front mirror: **322 videos**; Set 2 on driver's dash: **29 videos**). Exact total duration in minutes/hours is **UNKNOWN** from the DataPort page.
- **Available Modalities:** RGB video only (without audio).
- **Cardiac Signal Breakdown:**
  - Raw ECG: **None**.
  - RR intervals: **None**.
  - Heart rate: **None**.
  - Precomputed HRV features: **None**.
- **Video & Facial Landmarks:**
  - Video: **Yes** — `640×480` 24-bit RGB `.avi` at `30 fps`, no audio.
  - Pre-extracted landmarks: **None**.
- **Drowsiness Labels / Labeling Methodology / KSS:**
  - IEEE DataPort instructions state: *"The videos are unlabeled, since it is very easy to see the yawning sequences."*
  - Set 1 separates clips by scenario (`1- normal driving / no talking`, `2- talking or singing`, `3- yawning`); Set 2 contains all three activities sequentially in one video per subject without frame-level annotations.
  - KSS availability: **None**.
- **Sampling Rates & Timestamps:** `30 fps` video; no external physiological timestamps.
- **File Formats & Size:** `.avi` videos packaged in `YawDD.rar.gz` (**4.94 GB**).
- **Download Procedure:** Free IEEE DataPort account login required to download `YawDD.rar.gz`.
- **License & Restrictions:** Creative Commons Attribution (**CC BY**, IEEE DataPort Open Access). Special publication restriction: must inspect the `Participants Information` table (`"Allow picture to be shared publicly?"` column) before displaying screenshots publicly or in publications.
- **Citation Requirement:** S. Abtahi, M. Omidyeganeh, S. Shirmohammadi, and B. Hariri, *"YawDD: A Yawning Detection Dataset"*, Proc. ACM Multimedia Systems (MMSys), 2014, pp. 24–28 (`10.1145/2557642.2563678`).

---

### 3. UTA-RLDD — UTA Real-Life Drowsiness Dataset
- **Official Dataset Name:** *University of Texas at Arlington Real-Life Drowsiness Dataset (UTA-RLDD)*
- **Primary URL:** `https://sites.google.com/view/utarldd/home`
- **Authors & Year:** Reza Ghoddoosian, Marnim Galib, Vassilis Athitsos (CVPR Workshops **2019**; `arXiv:1904.07312`)
- **Participants:** **60** healthy participants (51 men, 9 women; ages 20–59, mean 25 ± 6; diverse ethnicities; glasses in 21/180 videos; considerable facial hair in 72/180 videos).
- **Total Recordings & Duration:** **180 videos** (3 videos per participant, ~10 minutes each), totaling approximately **30 hours**.
- **Available Modalities:** RGB video only (self-recorded via participants' personal smartphones or webcams).
- **Cardiac Signal Breakdown:**
  - Raw ECG: **None**.
  - RR intervals: **None**.
  - Heart rate: **None**.
  - Precomputed HRV features: **None**.
- **Video & Facial Landmarks:**
  - Video: **Yes** — consumer RGB videos (`< 30 fps`, variable resolutions/qualities).
  - Pre-extracted landmarks: **None**.
- **Drowsiness Labels / Labeling Methodology / KSS:**
  - **Video-level self-reported 3-class labels** anchored to the **Karolinska Sleepiness Scale (KSS)** table:
    - `0` — **Alert** (KSS 1–3)
    - `5` — **Low Vigilant** (KSS 6–7)
    - `10` — **Drowsy** (KSS 8–9)
  - KSS availability: Used as the participant self-rating guide at the video level (1 predominant state label per ~10-minute video; no continuous time-series KSS log).
- **Sampling Rates & Timestamps:** Variable frame rates, always `< 30 fps`; no physiological timestamps.
- **File Formats & Size:** Consumer RGB video files (e.g., `.mp4` / `.mov`; exact per-file codec breakdown **UNKNOWN** without download); total size **111.3 GB**.
- **Download Procedure:** Public Google Drive folder linked directly on `sites.google.com/view/utarldd/home` (subjects partitioned into 5 predefined folds of 12 subjects each).
- **License & Restrictions:** Explicit SPDX license **UNKNOWN** on the official website. Restrictions: subject identities must never be revealed; only **36 of 60** participants consented to having their face images shown in publications.
- **Citation Requirement:** Ghoddoosian, Galib, and Athitsos, *"A Realistic Dataset and Baseline Temporal Model for Early Drowsiness Detection"*, IEEE CVPR Workshops, 2019 (`arXiv:1904.07312`).

---

### 4. DROZY — The ULg Multimodality Drowsiness Database
- **Official Dataset Name:** *The ULg Multimodality Drowsiness Database (DROZY)*
- **Primary URLs:** `https://www.drozy.ulg.ac.be/` (original site; note HTML truncates near bottom of PSG channel list) and `https://orbi.uliege.be/handle/2268/191620` (official active ULiège ORBi archive; DOI: `10.1109/WACV.2016.7477715`)
- **Authors & Year:** Quentin Massoz, Thomas Langohr, Clémentine François, Jacques G. Verly (ULg-INTELSIG, University of Liège; IEEE WACV **2016**; ORBi archive updated July 2018)
- **Participants:** **14** healthy young participants (3 males, 11 females; aged 22.7 ± 2.3 years) tested across 28–30 hours of acute sleep deprivation.
- **Total Recordings & Duration:** **36 recorded trials** (42 planned = 14 subjects × 3 PVTs; `7-1` did not occur and 5 trials — `9-1, 10-2, 12-2, 12-3, 13-3` — were lost in backup incidents). Each PVT trial lasts **10 minutes** (~**6 hours** / ~360 minutes total; ~500,000 frames).
- **Available Modalities:** Time-synchronized NIR facial video, 2D & 3D 68-point facial landmarks, polysomnography (5 EEG: `Fz, Pz, Cz, C3, C4` ref `A1`; H/V EOG; EMG; **ECG**), KSS scores, and PVT reaction times.
- **Cardiac Signal Breakdown:**
  - **Raw ECG:** **YES** — recorded via Embla Titanium PSG system inside `.edf` files at **512 Hz**.
  - RR intervals: **Not precomputed** (derivable from 512 Hz raw ECG via R-peak detection).
  - Heart rate: **Not precomputed** (derivable from ECG RR intervals).
  - Precomputed HRV features: **None** (derivable from ECG RR intervals).
- **Video & Facial Landmarks:**
  - Video: **Yes** — 8-bit encoded NIR intensity videos (`videos_i8/SUBJECT-TEST.mp4`, `512×424`, grayscale, `30 fps`; note tests 2 and 3 of subjects 1–8 are `15 fps` due to a dark-room recording bug). Raw 16-bit NIR and depth `.tar` archives (~283 GB full set) were omitted from `DROZY.zip` on ORBi, while `interpIndices` for missing frames and `kinect-intrinsics.yaml` are included.
  - Facial landmarks: **Yes** — 68 landmarks in 2D pixels and 3D mm (`annotations-auto` for all frames; `annotations-manual` for 720 keyframes).
- **Drowsiness Labels / Labeling Methodology / KSS:**
  - **KSS (`KSS.txt`):** Self-reported 1–9 Karolinska Sleepiness Scale taken immediately before each 10-minute PVT (`0` placeholder for missing test `7-1`).
  - **PVT (`pvt-rt`):** Objective stimulus timestamps and reaction times (RTs in ms), supporting lapse classification (`RT >= 500 ms`) or continuous RT regression.
- **Sampling Rates & Timestamps:** PSG (including raw ECG): **512 Hz**; NIR video: **30 fps** (or **15 fps** as noted above); per-frame wall-clock + elapsed-ms timestamps in `timestamps/SUBJECT-TEST.txt`.
- **File Formats & Size:** `.mp4` (encoded NIR videos), `.edf` (PSG/ECG), `.txt` (landmarks, timestamps, `KSS.txt`, PVT RTs), `.yaml` (`kinect-intrinsics.yaml`), `.png` (manual keyframes). `DROZY.zip` on ORBi is **2.46 GB**.
- **Download Procedure:** Direct download of `DROZY.zip` (and `DROZY-LicenseAgreement-20180718.pdf`) from `https://orbi.uliege.be/handle/2268/191620`.
- **License & Restrictions:** **Custom ULg-INTELSIG License Agreement (Version 18 July 2018)** — strictly **non-commercial research and evaluation only**; redistribution without prior written approval prohibited; modification prohibited; subject identity protection; images cannot be displayed unless marked publishable; governed by Belgian law.
- **Citation Requirement:** Mandatory citation of Massoz, Langohr, François, and Verly, *"The ULg Multimodality Drowsiness Database (called DROZY) and Examples of Use"*, IEEE WACV 2016, Lake Placid, NY, March 7–10, 2016.

---

### 5. PMID 41735340 (UL-DD) — Bodaghi et al. (2026)
- **Official Dataset Name:** *UL-DD: A multimodal drowsiness dataset using video, biometric, and behavioral data* (*Scientific Data*, Vol. 13, Article 506; DOI: `10.1038/s41597-025-06540-1`, PMID: `41735340`, PMCID: `PMC13039290`)
- **Primary URLs:** `https://pubmed.ncbi.nlm.nih.gov/41735340/`, full text `https://pmc.ncbi.nlm.nih.gov/articles/PMC13039290/`, dataset repository `https://zenodo.org/records/17978727` (`10.5281/zenodo.17978727`)
- **Authors & Year:** Morteza Bodaghi, Majid Hosseini, Raju Gottumukkala, Ravi Teja Bhupatiraju, Iftikhar Ahmad, Moncef Gabbouj (University of Louisiana at Lafayette & Tampere University; Feb 24, **2026**)
- **Participants:** **19** subjects (15 M, 4 F; ages 25–40, mean 27.3 ± 2.3) driving in American Truck Simulator.
- **Total Recordings & Duration:** **35 sessions** (16 subjects × 2 sessions Awake/Drowsy + 3 subjects × 1 session Awake; ~40 min/session, ~**1,400 minutes** total).
- **Available Modalities:** Time-synchronized IR facial video, ZED 2 stereo depth video (left/right views), RGB posture webcam video (videos withheld for 3 non-consenting subjects `B, I, M`), extracted 68 facial landmarks (`FL`), 30 Facial Action Units (`FAU`), 33 MediaPipe Pose landmarks (`PL`), Empatica E4 biometrics (`HR`, `BVP`, `IBI`, `EDA`, `TEMP`, `ACC`), Checkme O2 Max (`SpO2`, `Pulse Rate`, `Motion`), steering-wheel grip pressure (`LGP`, `RGP`), and simulator telemetry.
- **Cardiac Signal Breakdown:**
  - **Raw ECG:** **None** (no ECG sensor or ECG waveform).
  - **RR / Inter-Beat Intervals:** **PPG-derived `IBI` only** (Empatica E4 optical Blood Volume Pulse inter-beat intervals, NOT ECG R-peak intervals).
  - **Heart rate:** **Yes** — Empatica E4 `HR` (`1 Hz`) and Checkme O2 Max `PR` (`0.5 Hz`).
  - **Precomputed HRV features:** **None** (HRV could only be derived from optical PPG `IBI`, not ECG).
- **Video & Facial Landmarks:**
  - Video: **Yes for 16/19 subjects** (`IR.mp4` cropped `240×220` at `60 fps`; `L3D/R3D.mp4` resized `440×370` at `60 fps`; `Pose.mp4` `640×480` at `60 fps`). **Missing raw videos for subjects `B, I, M`**.
  - Facial landmarks: **Yes for all 19/19 subjects** — 68 2D landmarks extracted with Dlib (`60 fps`, `_FL_.csv`) + 30 FAUs (`_FAU_.csv`) + 33 MediaPipe Pose landmarks (`_PL_.csv`).
- **Drowsiness Labels / Labeling Methodology / KSS:**
  - **KSS (`Labels.csv`):** Self-reported KSS assessed **every 4 minutes** (10 labeled intervals per 40-min session), plus session state (`A` = Awake, `D` = Drowsy).
- **Sampling Rates & Timestamps:** Video/FL/FAU/PL/Telemetry: `60 Hz`; ACC: `32 Hz`; EDA/TEMP: `4 Hz`; BVP: Empatica E4 optical PPG (paper text notes `4 Hz` under BVP paragraph, likely an editorial copy error from TEMP as standard E4 BVP is 64 Hz — exact column rate `UNKNOWN` without Zenodo file access); Grip pressure: `3 Hz`; HR: `1 Hz`; SpO2/PR/Motion: `0.5 Hz`; IBI: event timestamps.
- **File Formats & Size:** `.mp4` (videos) and `.csv` (all biometric, telemetry, landmark, and label files). Compressed Zenodo repository size is **UNKNOWN** (`access_right: restricted` hides file listing on Zenodo API; raw uncropped pre-release recordings were ~40 GB ZED2 + ~35 GB IR + ~38 GB RGB per participant).
- **Download Procedure:** Zenodo (`https://zenodo.org/records/17978727`) with **Restricted Access** — requires a Zenodo account and submitting an access request with an institutional/corporate R&D email.
- **License & Restrictions:** Zenodo metadata specifies **CC BY 4.0** under restricted-access privacy conditions; *Scientific Data* article is CC BY-NC-ND 4.0.
- **Citation Requirement:** Bodaghi et al., *Scientific Data* 13, 506 (2026), DOI: `10.1038/s41597-025-06540-1`.

---

## Task 2 — DriveAlert Compatibility Evaluation

| Source | A. Vision Features (`EAR`, `MAR`, Blink, `PERCLOS`, Head Pose) | B. ECG Processing (Filter, R-peak, RR, HRV) | C. Machine Learning (Supervised Classification) | D. Multimodal Fusion (Sync Face + Physio + Labels) |
| :--- | :--- | :--- | :--- | :--- |
| **1. PMC11819803** | N/A (paper only; no raw video). | **Incompatible** (no ECG data). | Reference baselines only (KNN/SVM/YOLO results on external datasets). | **Incompatible** (no dataset). |
| **2. YawDD** | **Partial** — High utility for `MAR` & yawn-vs-talking validation (front-mirror & dash RGB, 30 fps). Not designed for eye-closure/PERCLOS or drowsiness states. | **Incompatible** (no ECG/physiological data). | **Yawn-only ML** (Set 1 clip categories allow yawn vs talking/normal classification; lacks frame-level timestamps and eye drowsiness labels). | **Incompatible** (vision only). |
| **3. UTA-RLDD** | **High** — Consumer RGB webcams/phones (`<30 fps`) match DriveAlert's webcam domain well for `EAR`, `MAR`, blink rate, `PERCLOS`, and head pose. | **Incompatible** (no ECG/physiological data). | **Strong Vision-Only ML** (180 videos across 3 stages: Alert, Low Vigilant, Drowsy; predefined 5-fold subject-independent CV). | **Incompatible** (vision only; must NOT be combined with unrelated ECG datasets). |
| **4. DROZY** | **High (NIR caveat)** — Contains `512×424` NIR video (`30/15 fps`) plus 68 2D/3D landmarks and camera intrinsics; supports `EAR`, `MAR`, blinks, `PERCLOS`, and PnP head pose (though NIR grayscale differs from RGB webcams). | **Fully Compatible** — Provides **512 Hz raw ECG** in `.edf` files; directly supports bandpass filtering, R-peak detection, RR extraction, and HRV (`RMSSD`, `SDNN`, mean HR). | **Compatible** — Supports supervised classification/regression using `KSS.txt` and objective PVT reaction times / lapses (`RT >= 500 ms`), with LOSO validation across 14 subjects. | **Fully Compatible** — Time-synchronized NIR facial video/landmarks + 512 Hz raw ECG + KSS + PVT RTs in the same sessions. |
| **5. UL-DD (PMID 41735340)** | **High (IR + Landmarks)** — `60 fps` IR video (16/19 subjects) and 68 Dlib `FL` + `FAU` + `PL` (19/19 subjects); supports `EAR`, `MAR`, blinks, `PERCLOS`, and 2D head/pose cues. | **Incompatible for Raw ECG** — No raw ECG waveform; only optical PPG (`BVP`, `IBI`) and `1 Hz HR`. Cannot test AD8232 R-peak/filtering pipeline. | **Strong** — Continuous 40-min sessions with 4-min KSS labels (`Labels.csv`) across 19 subjects. | **Partial (Non-ECG)** — Synchronized IR/landmarks + PPG `IBI`/HR/EDA/TEMP + KSS, **not** raw ECG fusion. |

---

## Task 3 — Dataset Ranking & Classification

| Source | Classification | Primary Justification |
| :--- | :--- | :--- |
| **DROZY** | **Primary dataset** | Only audited source providing **both** time-synchronized facial video/landmarks **and raw 512 Hz ECG** alongside KSS and objective PVT labels, at a lightweight 2.46 GB download. Directly exercises DriveAlert's full CV + ECG/HRV + ML + multimodal fusion pipeline. |
| **UTA-RLDD** | **Supporting dataset** | Largest realistic RGB webcam/phone dataset (60 subjects, 30 hours, 3 vigilance stages via KSS) matching DriveAlert's RGB webcam domain. Ideal for validating/benchmarking **unimodal vision** models, though unusable for ECG or multimodal fusion. |
| **UL-DD (PMID 41735340)** | **Supporting dataset** | Rich continuous 40-min simulator dataset with 4-min KSS labels and synchronized IR/landmarks + wearables, but restricted Zenodo access, 3 subjects missing video, and **optical PPG `IBI`/HR instead of raw ECG**. |
| **YawDD** | **Supporting dataset** | Focused benchmark for **MAR / yawn-vs-speech discrimination** under varied lighting and glasses, but lacks eye-drowsiness labels, KSS, and physiological data. |
| **PMC11819803** | **Research reference only** | Peer-reviewed 2025 benchmark paper comparing KNN/SVM/CNN/YOLO on NTHUDDD, YawDD, and UTA-RLDD; not a downloadable dataset. |

---

## Task 4 — Download and Storage Plan

### Proposed Storage Structure (`data/external/`)

Keep each dataset strictly isolated by provenance under `data/external/` (never mix datasets into a combined multimodal training folder):

```text
data/external/
├── drozy/
│   ├── raw/            # Extracted DROZY.zip (videos_i8/, psg/, annotations-auto/, KSS.txt, pvt-rt/, timestamps/)
│   ├── DROZY.zip       # 2.46 GB archive (optional to remove after checksum/extraction)
│   └── LICENSE.pdf     # DROZY-LicenseAgreement-20180718.pdf
├── uta_rldd/           # (Optional, vision-only) 111.3 GB — fold_01..fold_05/ if selectively downloaded
├── yawdd/              # (Optional, MAR validation) 4.94 GB — mirror/ and dash/ subsets
└── ul_dd/              # (Optional, upon Zenodo approval) Subject_A..Subject_S + Labels.csv
```

### Git Exclusion Check
- Existing [.gitignore](file:///Users/ishaananandwad/Desktop/DRIVEALERT/.gitignore) already excludes `data/raw/*`, `data/processed/*`, `data/features/*`, `data/external/*`, `*.mp4`, `*.avi`, `*.mov`, `*.mkv`, `*.hdf5`, and `*.h5`.
- No `.gitignore` edits are required right now; large external datasets will never be staged into Git.
