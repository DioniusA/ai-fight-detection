# AI Fight Detection: Real-Time Fight Alerts from Phone and CCTV Cameras

**CSS 447 General Project. Final Defense Report**

Team: Nurdaulet Tolendi (Project Manager), Daniyar (Machine Learning), Aron (Backend), Aldiyar Dinislam (Mobile App, Telegram Bot, Integration), Dimash (Quality Assurance)

Suleyman Demirel University, December 2026

## 1. Problem and Goals

Video cameras are installed in schools, shops, streets and public buildings, but almost nobody watches the live feed. A fight is usually noticed late — by a passer-by, or later, when someone reviews the recording. For small organisations that cannot pay a person to watch screens all day, the camera records the incident but does not help to stop it.

Our project turns an ordinary smartphone camera or an existing IP camera into a safety assistant. The camera records short video clips and sends them to a server; a video classification model decides whether a clip shows a fight; if it does, a Telegram bot sends an alert with the video clip to a responsible person, who confirms the incident or marks it as a false alarm. The system does not replace human judgement: it filters hours of video and shows a person only the moments that matter.

Goals stated in the proposal and their status:

| Goal | Result |
|---|---|
| Fight recognition model trained on open datasets, accuracy and F1 on unseen videos | X3D-S fine-tuned on RWF-2000 and Fight Detection Surveillance; F1 0.883 on RWF-2000 validation (Section 5) |
| Backend: API, database, video storage, one-command start | FastAPI + PostgreSQL + MinIO in Docker Compose, GPU inference |
| Mobile app: camera streaming and incident history | Flutter Android app: 2.5-second clips to the API, History screen |
| Telegram alert with video and two buttons | Alert with the clip, "Confirm" / "False alarm" buttons update the incident status |
| Time from event to alert | 2.8 s on average on the server side (Section 5) |
| Live end-to-end demo | Phone → server → Telegram → button → History, tested over Wi-Fi and mobile internet; a recorded demo video is shown at the defense |
| Added after the first defense: real CCTV cameras | RTSP ingest service: an IP camera stream goes through the same pipeline (Section 4) |
| Added after the first defense: stable long work | 35-minute stress test with no errors; a memory leak found and fixed (Section 5.5) |

## 2. Related Work and Existing Solutions

**Violence and fight detection datasets.** Early work used small datasets such as Hockey Fights and Movies Fights (Bermejo Nievas et al., 2011), which are easy and far from real surveillance footage. RWF-2000 (Cheng et al., 2021) contains 2,000 real-world surveillance clips of 5 seconds, split into 1,600 training and 400 validation videos, and has become the standard benchmark; its authors' Flow Gated Network reaches about 87 % accuracy. The Fight Detection Surveillance dataset (Aktı et al., 2019) contains 300 short clips from surveillance cameras.

**Video classification models.** Fights are defined by motion, so single-frame image classifiers are weak at this task. 3D convolutional networks process a short sequence of frames at once. SlowFast (Feichtenhofer et al., 2019) uses two pathways with different frame rates; X3D (Feichtenhofer, 2020) expands a small 2D network along time, space, width and depth and gives a family of efficient models. X3D-S needs about 3 GFLOPs per clip at 182 px and is well suited to real-time inference on one GPU. Pre-trained weights on Kinetics-400 (Kay et al., 2017) are available in PyTorchVideo (Fan et al., 2021).

**Existing products.** Commercial video analytics platforms offer violence or "aggressive behaviour" detection, but they are tied to professional IP cameras and paid licences, and usually report to a dedicated operator console. Our system works with any Android phone and with ordinary RTSP cameras, uses open models and data, and delivers alerts to a messenger that people already use.

## 3. Design and Methodology

### 3.1 Architecture

```
Flutter app (phone camera) --2.5 s clip--+
IP camera --RTSP--> rtsp service --clip--+--> FastAPI --X3D-S (GPU)--> incident
                                              |                      |-- PostgreSQL (history, status)
                                              |                      |-- MinIO (clip, key frame)
                                              |                      '-- Telegram bot: video + Confirm / False alarm
Flutter app <---- incident history ----------'
```

All server components run in Docker Compose on one PC with an NVIDIA RTX 5060 Ti (16 GB): the API with the model, PostgreSQL 17, MinIO (S3-compatible object storage), the Telegram bot service and, if IP cameras are used, the RTSP ingest service.

### 3.2 Model

We use X3D-S from PyTorchVideo with a two-class head (fight / no fight). One model input is 13 frames taken with a stride of 6 frames at 30 fps (about 2.6 s of video), resized so that the short side is 182 px and centre-cropped to 182×182. The output is the probability of a fight.

The starting point was a checkpoint fine-tuned on the Fight Detection Surveillance dataset (`x3d_s_fight.pth`, from the team's earlier prototype). We first measured it on the official RWF-2000 validation split and found that it misses too many fights (recall 0.73, F1 0.793; Section 5). We therefore fine-tuned it further:

- training data: RWF-2000 train (1,600 videos) + Fight Detection Surveillance (300 videos); RWF-2000 validation is never used for training (checked by file names in `train.py`);
- clips sampled from a random start position; augmentation: random scale of the short side 182–228 px, random 182 px crop, horizontal flip;
- AdamW, learning rate 1e-4, weight decay 1e-4, OneCycle schedule, batch 16, bfloat16, seed 0;
- the epoch was selected by F1 on RWF-2000 validation; F1 reached a plateau after epoch 3, and epoch 5 was kept.

### 3.3 From clip probability to incident

A single clip above the threshold could be noise, and a long fight should not produce dozens of alerts. The `IncidentGate` component keeps a state per camera:

- a clip counts as positive if its probability is at least 0.5;
- an incident is created after N positive clips in a row (`FIGHT_CONFIRM_CLIPS`); we use N = 1, because with 2.5-second clips N = 2 delays the alert by another 2.5 s and a short fight could be missed, while on validation data N = 1 changes precision only from 0.854 to 0.842;
- after an incident the camera is in a 30-second cooldown, so one fight produces one alert.

### 3.4 Human in the loop

Every incident is stored with status `new`. The Telegram alert carries two inline buttons; the answer changes the status to `confirmed` or `false_alarm`. These answers are feedback: false alarms show where the model makes mistakes and can be used as hard negatives for future training.

## 4. Implementation

**Backend (FastAPI, `api.py`).** `POST /clips` accepts a video file and a camera id. The clip is decoded with OpenCV, cut into 13-frame windows, and the clip probability is the maximum over its windows. The response contains the probability, the current streak and the incident, if one was created. Unreadable files return 422, files over 50 MB return 413. When an incident is created, the clip and a JPEG key frame are uploaded to MinIO, a row is inserted into the `incidents` table in PostgreSQL, and the Telegram alert is sent as a background task after the response, so a slow Telegram request never blocks the phone. `GET /incidents` returns the history, newest first, and `GET /incidents/{id}/frame` returns the key frame. Settings (threshold, number of clips, cooldown) are environment variables in Docker Compose.

**Telegram bot (`telegram_bot.py`).** For clips from the phone (MP4) the alert is one video message with a caption — "Fight detected", camera, time (Astana, UTC+5) and probability — and two inline buttons. For other formats the alert is the key frame. A separate `bot` service receives button presses by long polling (`getUpdates`), so the server needs no public HTTPS address. A press updates the incident status in PostgreSQL, adds "Status: confirmed / false alarm" to the caption and removes the buttons. Presses from other chats and malformed data are ignored.

**Mobile app (Flutter, `app/`).** The Camera screen uses the rear camera at medium resolution without sound. While monitoring is on, the app records a 2.5-second clip, sends it to `POST /clips` in the background and immediately starts the next clip. If more than three clips are waiting for upload (slow network), new clips are dropped instead of building a queue. For the final version we redesigned the app in a light style. The header shows whether monitoring is on and whether the API is online. Under the camera preview there is a chart of the last ten clip probabilities with the 0.5 threshold line, and counters of sent, uploading and dropped clips. When an incident is created, the preview gets a red frame and a panel at the bottom shows "Fight detected" with the probability and a note that the alert video was sent to Telegram. The History screen loads `GET /incidents` every 5 seconds and shows each incident with its key frame, time, camera, probability and status. Incidents are grouped by day and can be filtered: all, new, confirmed or false alarms. The API address can be changed in the settings panel.

**IP cameras (`rtsp_ingest.py`).** Real surveillance cameras do not run our app; they stream video over RTSP. A separate `rtsp` service connects to such a stream with OpenCV over TCP, scales frames down to a height of 480 px and cuts 2.5-second clips (the number of frames follows the stream's frame rate). Each clip is encoded to MP4 and sent to the same `POST /clips` with its own camera id, for example `cctv1`. So the cooldown, the database, the storage and the Telegram alert work exactly as for the phone. Clips are sent from a separate thread; at most three clips wait in the queue, and older ones are dropped, so the delay does not grow when the server is slow. If the stream breaks, the unfinished clip is dropped and the service reconnects with pauses of 1, 2, 4 and up to 30 seconds; after the first good frame the pause goes back to 1 second. For tests without a real camera, the `rtsp-test` profile starts a small RTSP server (MediaMTX) that plays a video file in a loop.

**Deployment and networking.** The whole server starts with `docker compose up -d --build` (the API listens on port 8010 of the host); the model runs on the GPU through the NVIDIA Container Toolkit. The API is never exposed to the public internet. In the same Wi-Fi network the phone reaches the PC directly. For the remote demo, the PC and the phone are joined in a private Tailscale network (WireGuard-based VPN), so the phone can reach the API from mobile internet while the API stays closed to everyone else.

**Reliability.** After the first defense we made the backend survive failures of its parts. If PostgreSQL or MinIO is down, the error is logged, the request still returns 200 and the Telegram alert still goes out. Errors in the bot (database down when a button is pressed, an unexpected answer from Telegram) are logged instead of stopping the bot. The model runs in one fixed thread, which fixed a memory leak (Section 5.5), and the API warms the model up at start, so the first clip takes 0.12 s instead of 8.3 s.

**Testing tools.** Python `unittest` for the backend (65 tests), `flutter test` and `flutter analyze` for the app (10 tests).

## 5. Testing and Results

### 5.1 Unit and integration tests

- 65 Python tests: incident gate logic (streaks, cooldown, per-camera state), API endpoints with fake model, database and storage, Telegram alert and button handling with a fake Telegram client, clip splitting and metric aggregation for the end-to-end evaluation. Tests added for the final version cover the RTSP service (clip cutting, reconnection, queue), database and storage failures, the single inference thread and the bot polling loop. All pass (`python -m unittest`: `Ran 65 tests ... OK`).
- 10 Flutter tests: parsing backend responses, grouping incidents by day, filters, time format and the chart of last probabilities; `flutter analyze` reports no issues.

### 5.2 Model evaluation (Stages 0 and 0b)

Video-level metrics, seed 0. "confirm2" means a video is classified as a fight if two consecutive clips are above the threshold; "max" — if any clip is above the threshold.

| Model | Dataset | Rule | Accuracy | F1 | Precision | Recall |
|---|---|---|---|---|---|---|
| Original checkpoint | RWF-2000 val (400) | confirm2, 0.5 | 0.810 | 0.793 | 0.869 | 0.730 |
| Original checkpoint | RWF-2000 val | max, 0.5 | 0.833 | 0.823 | 0.872 | 0.780 |
| Fine-tuned (ours) | RWF-2000 val (400) | confirm2, 0.5 | 0.877 | **0.881** | 0.854 | 0.910 |
| Fine-tuned (ours) | RWF-2000 val | max, 0.5 | 0.877 | 0.884 | 0.842 | 0.930 |

Fine-tuning raised recall from 0.73 to 0.91 at the cost of a small drop in precision (0.869 → 0.854). For a safety alert this is the right trade-off: a missed fight is worse than a false alarm that a person dismisses with one button.

Model latency on the RTX 5060 Ti (batch 1, preprocessing + forward pass): mean 30.8 ms, 95th percentile 34.1 ms per clip.

### 5.3 End-to-end evaluation (Stage 4)

`e2e_eval.py` sends every RWF-2000 validation video through the real API exactly as the app does: each video is cut into consecutive 2.5-second clips, every clip is encoded to MP4 and posted to `POST /clips` on a running server with the production settings (threshold 0.5, one clip to confirm, 30 s cooldown). Database, storage and Telegram are replaced by in-memory fakes so that 400 videos do not flood the bot. A video counts as a fight if one of its clips created an incident.

| Videos | Accuracy | F1 | Precision | Recall | True positives | False positives |
|---|---|---|---|---|---|---|
| 400 (200 fight / 200 non-fight) | 0.880 | **0.883** | 0.862 | 0.905 | 181 | 29 |

| Time, seconds | Mean | Median | 95th pct. | Max |
|---|---|---|---|---|
| **Time to alert** (from video start: end of the clip that created the incident + request) | **2.81** | 2.60 | 5.06 | 5.11 |
| End of the clip that created the incident | 2.72 | 2.50 | 5.00 | 5.00 |
| One `/clips` request (upload over localhost, decoding, inference; 800 clips) | 0.08 | 0.06 | 0.11 | 0.52 |

91 % of detected fights were alerted on the first clip. Almost all of the time to alert is the clip length itself; the server adds about 0.1 s. Not included: upload from the phone over the network and delivery by Telegram.

### 5.4 Live tests with a phone

- Wi-Fi (Samsung Galaxy S22, 05.12.2026): the phone filmed a fight video on a laptop screen; incident with probability 0.97, video alert in Telegram, "Confirm" changed the status to `confirmed`, the incident appeared in History with its key frame. "False alarm" was tested the same way.
- Mobile internet through Tailscale (05.12.2026, Wi-Fi switched off on the phone, PC at home): the phone filmed a fight video on another screen; after four 2.5-second clips the server created an incident with probability 0.99, the video alert arrived in Telegram, and "Confirm" changed the status to `confirmed` (visible in `GET /incidents` and in History). The API was reachable only inside the private Tailscale network.
- Demo recording (05.12.2026, mobile internet through Tailscale, one take, 35 s screen recording of the phone): the phone filmed a fight video on a laptop screen; the first clip had probability 1.00 and created an incident about 5 s after recording started; the Telegram notification arrived about 3 s later; "Confirm" changed the status to `confirmed`, and the incident appeared at the top of History. This recording was used as the demo at the first defense.
- Final demo recording (08.12.2026, one take, 62 s screen recording of the phone with the new design): the phone filmed CCTV footage of a fight on a monitor. Monitoring started at 0:08; the first clip was calm (probability 0.03); the next clip, taken when the fight started, had probability 0.99 and created an incident at 0:15. The Telegram notification arrived at 0:19. At 0:34 the alert with the video and two buttons was opened, at 0:43 "Confirm" changed the status to `confirmed`, and at 0:54 the incident was at the top of History. This recording is used at the final defense.

### 5.5 RTSP and stability tests

RTSP (07.12.2026): the test camera streamed the RWF-2000 video `val_Fight_0155.avi` in a loop. The `rtsp` service created an incident with probability 1.00 and then one incident about every 30 seconds (the cooldown); ten alerts from camera `cctv1` were sent to Telegram without errors. When we restarted the API, the service kept trying to connect and continued by itself. When we stopped the test camera for about 10 seconds, the service waited 1, 2 and 4 seconds and the stream came back on its own.

Failures (08.12.2026, running system): with PostgreSQL stopped, a fight clip still returned 200, created an incident and sent the alert; only `GET /incidents` returned 500 until the database was started again. With MinIO stopped, a fight clip returned 200 after 6.8 s (the MinIO client retries), and the alert was sent.

Stress test (`soak_test.py`, 35 minutes, 07.12.2026). One fake camera sent a clip every 2.5 seconds, 840 requests in total: calm clips, a fight clip every 5 minutes and broken files (empty, random bytes, cut MP4). At the same time the RTSP camera streamed a calm 40-second video in a loop, 843 clips.

| Check | Result |
|---|---|
| Responses | 822 calm and 7 fight clips answered 200; 11 broken files answered 422 |
| Incidents | 7 of 7 fight clips; 0 false incidents from calm clips and from the RTSP camera |
| `/clips` time | median 0.064 s, 95th pct. 0.19 s, max 0.29 s |
| API memory | 1,213 MB at start, 1,254 MB after 35 minutes (max 1,257 MB) |
| Errors in logs | 0 in API, bot and RTSP service; RTSP: 0 clips dropped |

The first run of this test found a real bug. API memory grew by about 100 MB per minute (from 1,184 to 2,263 MB in 10 minutes). We found that every GPU inference call from a new thread left about 0.5 MB behind, and the web server kept creating new threads. We moved the model to one fixed thread and limited memory arenas (`MALLOC_ARENA_MAX=2`). After the fix memory stayed flat, as the table shows.

## 6. Conclusions, Limitations and Future Work

We built a complete pipeline from a camera to a human decision: a fine-tuned X3D-S model (F1 0.883 on RWF-2000 validation, end-to-end), a FastAPI backend with PostgreSQL and MinIO, a Telegram bot with confirmation buttons, a Flutter app with incident history, and an RTSP service for IP cameras. The alert arrives about 2.8 s after the start of the fight on the server side, which is mostly the length of one clip. The system worked for 35 minutes under load without errors or false incidents on calm video.

Limitations:

- **Optimistic numbers.** The RWF-2000 validation split was used to select the training epoch, so F1 on it is slightly optimistic; the Fight Detection Surveillance dataset is fully in training and cannot be used as a test set. A separate held-out test set would give a fairer estimate.
- **False alarms.** Precision 0.86 means roughly one alert in seven is false: hugging, sports, crowded scenes and fast camera motion are typical errors. The human confirmation step exists exactly for this reason.
- **Domain shift.** The model was trained on surveillance footage; a hand-held phone filming a screen, low light, or a very wide view where people are small reduce the probability.
- **Latency floor.** The model needs about 2.6 s of video for one decision, so an alert cannot come earlier than one clip after the fight starts. Network upload and Telegram delivery add to the measured server time.
- **RTSP tested only with a simulated camera.** The stream came from a test RTSP server playing a video file; we have not connected a physical IP camera yet. The RTSP service writes MP4 clips with the `mp4v` codec, and we have not checked that Telegram plays them on every phone.
- **Single server, single user.** One PC hosts everything; there is no authentication on the API — it is protected only by being reachable from the local network or the private Tailscale network. The app is Android-only and stops recording when it goes to the background.

Future work:

- use "False alarm" answers as hard negatives and retrain periodically;
- an independent test set recorded with phones and real cameras;
- tests with physical IP cameras; several users and cameras, with authentication and per-user chats;
- a lighter model on the phone as a pre-filter, so only suspicious clips are uploaded;
- deployment on a cloud GPU or an edge device instead of a home PC.

## 7. Team Contributions

| Member | Role | Contribution |
|---|---|---|
| Nurdaulet Tolendi | Project Manager | Work plan and milestones, task tracking, coordination of the team and deadlines, proposal presentation |
| Daniyar | Machine Learning | Datasets (RWF-2000, Fight Detection Surveillance), model evaluation, fine-tuning of X3D-S, threshold selection |
| Aron | Backend | FastAPI service, PostgreSQL schema, MinIO storage, Docker Compose deployment, RTSP ingest service for IP cameras |
| Aldiyar Dinislam | Mobile App, Telegram Bot, Integration | Flutter app (camera streaming, history, new design), Telegram bot with confirmation buttons, connecting all components, remote demo setup, demo recordings |
| Dimash | Quality Assurance | Unit and integration tests, end-to-end evaluation on labelled videos, false alarm and missed fight analysis, 35-minute stress test and failure tests |

## 8. Source Code and Materials

Source code: https://github.com/DioniusA/ai-fight-detection. The repository contains the backend, bot, RTSP service, Flutter app, evaluation, training and stress test scripts, Docker Compose files, tests and the final presentation (`docs/final/`). Model weights and datasets are not stored in the repository: RWF-2000 is available on Hugging Face (`nghaanh03/RWF-2000`), the Fight Detection Surveillance dataset on GitHub (`MohamedSebaie/Fight_Detection_From_Surveillance_Cameras-PyTorch_Project`).

## References

1. Cheng, M., Cai, K., Li, M. RWF-2000: An Open Large Scale Video Database for Violence Detection. In: 25th International Conference on Pattern Recognition (ICPR), 2021.
2. Aktı, Ş., Tataroğlu, G. A., Ekenel, H. K. Vision-based Fight Detection from Surveillance Cameras. In: Ninth International Conference on Image Processing Theory, Tools and Applications (IPTA), 2019.
3. Bermejo Nievas, E., Deniz Suarez, O., Bueno García, G., Sukthankar, R. Violence Detection in Video Using Computer Vision Techniques. In: Computer Analysis of Images and Patterns (CAIP), 2011.
4. Feichtenhofer, C. X3D: Expanding Architectures for Efficient Video Recognition. In: IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR), 2020.
5. Feichtenhofer, C., Fan, H., Malik, J., He, K. SlowFast Networks for Video Recognition. In: IEEE/CVF International Conference on Computer Vision (ICCV), 2019.
6. Kay, W. et al. The Kinetics Human Action Video Dataset. arXiv:1705.06950, 2017.
7. Fan, H. et al. PyTorchVideo: A Deep Learning Library for Video Understanding. In: ACM International Conference on Multimedia, 2021.
8. FastAPI documentation. https://fastapi.tiangolo.com
9. Telegram Bot API. https://core.telegram.org/bots/api
10. Flutter documentation. https://docs.flutter.dev
11. Tailscale documentation. https://tailscale.com/kb
12. MediaMTX: ready-to-use RTSP server. https://github.com/bluenviron/mediamtx
13. OpenCV documentation. https://docs.opencv.org
