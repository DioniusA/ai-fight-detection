# AI Fight Detection

Real-time fight alerts from a phone camera. The phone records 2.5-second clips, a video model on the server decides
whether a clip shows a fight, and a Telegram bot sends the clip to a person who taps **Confirm** or **False alarm**.

CSS 447 General Project, Suleyman Demirel University, 2026.

```
Flutter app (phone camera) --2.5 s clip--> FastAPI --X3D-S (GPU)--> incident
                                              |                      |-- PostgreSQL (history, status)
                                              |                      |-- MinIO (clip, key frame)
                                              |                      '-- Telegram bot: video + Confirm / False alarm
Flutter app <---- incident history ----------'
```

## Results

RWF-2000 validation (400 videos), the full pipeline through `POST /clips` with production settings:

| Accuracy | F1 | Precision | Recall | Mean time to alert |
|---|---|---|---|---|
| 0.880 | **0.883** | 0.862 | 0.905 | 2.81 s |

Fine-tuning X3D-S on RWF-2000 raised recall from 0.73 to 0.91 (F1 0.793 → 0.881). Model latency on an RTX 5060 Ti:
~31 ms per clip. Details, limitations and references are in the [report](docs/report/report.md).

## Repository

| Path | What |
|---|---|
| `api.py` | FastAPI: `POST /clips`, `GET /incidents`, `GET /incidents/{id}/frame` |
| `detector.py` | X3D-S loading, preprocessing (13 frames, 182 px), inference |
| `incident_gate.py` | Clip → incident logic: threshold, clips to confirm, cooldown per camera |
| `storage.py` | PostgreSQL and MinIO |
| `telegram_bot.py` | Alert with the clip and buttons; button handler (long polling) |
| `app/` | Flutter Android app: Camera and History screens |
| `eval.py`, `train.py`, `e2e_eval.py` | Model evaluation, fine-tuning, end-to-end evaluation |
| `tests/` | `unittest` tests (fake model, database, storage and Telegram) |
| `docs/` | Report, presentation, speech |

## Run

Requirements: Docker with NVIDIA Container Toolkit (or CPU mode below), the model weights
`data/weights/x3d_s_fight_rwf.pth` (not in the repository).

```bash
cp .env.example .env    # set POSTGRES_PASSWORD, MINIO_PASSWORD, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
docker compose up -d --build
curl -F file=@clip.mp4 -F camera_id=phone localhost:8000/clips
curl localhost:8000/incidents
```

Without a GPU: `docker compose -f docker-compose.yml -f docker-compose.cpu.yml up -d --build`.

Mobile app (Android):

```bash
cd app
flutter build apk --release --dart-define=API_URL=http://<server-ip>:8000
```

The API has no authentication: keep it in a local or private network (we used Tailscale for remote access).

## Tests

```bash
python -m unittest          # backend, 43 tests
cd app && flutter test      # app
```

## Data

- RWF-2000: Hugging Face `nghaanh03/RWF-2000` (official train / val split).
- Fight Detection Surveillance: GitHub `MohamedSebaie/Fight_Detection_From_Surveillance_Cameras-PyTorch_Project`.
- X3D-S: PyTorchVideo (Apache 2.0).

## Team

| Member | Role |
|---|---|
| Nurdaulet Tolendi | Project Manager |
| Daniyar Yessimov | Machine Learning |
| Aron Nurgaliyev | Backend |
| Aldiyar Dinislam | Mobile App, Telegram Bot, Integration |
| Dimash Dikhambayev | Quality Assurance |
