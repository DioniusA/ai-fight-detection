# AI Fight Detection

Our final project for CSS 447 General Project at SDU (2026).

The idea is simple: cameras are everywhere, but nobody watches them live, so fights get noticed too late. We turned a
regular Android phone into a camera that notices a fight by itself. The phone records short clips and sends them to
our server. If the model sees a fight, a Telegram bot sends the clip to a person, and that person decides: Confirm or
False alarm.

## How it works

1. The Flutter app records 2.5-second clips and uploads them to the server.
2. FastAPI runs the X3D-S video model on the GPU and gets the probability of a fight.
3. If the probability is 0.5 or higher, the server creates an incident: it saves the clip and a frame to MinIO,
   writes a row to PostgreSQL and sends the alert to Telegram.
4. The person presses Confirm or False alarm in Telegram, and the status is saved.
5. The app shows all incidents on the History screen.

After an alert, the camera stays quiet for 30 seconds, so one fight gives one alert and not ten.

## What we got

We started from a model the team had trained earlier and tested it on RWF-2000, a standard dataset of real
surveillance videos. It missed about a quarter of the fights (recall 0.73), so we fine-tuned it on RWF-2000. Recall
went up to 0.91 and F1 from 0.79 to 0.88.

Then we tested the whole system, not just the model: we sent all 400 validation videos through the real API, clip
by clip, the same way the app does. F1 was 0.883, and the alert came on average 2.8 seconds after the video started.
Most of that time is just the length of one clip; the server itself needs about 0.1 s.

More details, the numbers behind them and the limitations are in the [report](docs/report/report.md).

## Running it

You need Docker with the NVIDIA Container Toolkit and the model weights in `data/weights/x3d_s_fight_rwf.pth`.
The weights and the datasets are not in the repository because they are too big.

```bash
cp .env.example .env    # passwords for PostgreSQL and MinIO, Telegram bot token and chat id
docker compose up -d --build
```

Check that it works by sending any video clip:

```bash
curl -F file=@clip.mp4 -F camera_id=phone localhost:8010/clips
curl localhost:8010/incidents
```

The API listens on port 8010 on the host (inside the container it is still 8000).

No GPU? It also runs on the CPU, just slower:
`docker compose -f docker-compose.yml -f docker-compose.cpu.yml up -d --build`.

To build the app, put the address of your server into `API_URL`:

```bash
cd app
flutter build apk --release --dart-define=API_URL=http://<server-ip>:8010
```

## IP cameras (RTSP)

Real CCTV cameras do not record clips, they stream video over RTSP. The `rtsp` service connects to such a stream,
cuts it into the same 2.5-second clips and sends them to `/clips`, so a camera works exactly like the phone: same
model, same incidents, same Telegram alerts. If the stream drops, it reconnects by itself, waiting 1, 2, 4 and up to
30 seconds between attempts. Put the camera address into `.env` and start it with the `rtsp` profile:

```bash
echo 'RTSP_URL=rtsp://user:password@192.168.0.50:554/stream1' >> .env
echo 'RTSP_CAMERA_ID=entrance' >> .env
docker compose --profile rtsp up -d
docker compose logs -f rtsp
```

No camera at hand? The `rtsp-test` profile starts a small RTSP server (MediaMTX) that plays a video file in a loop as
`rtsp://test-camera:8554/cam1`, and `rtsp` reads it by default:

```bash
TEST_CAMERA_VIDEO=./fight.mp4 docker compose --profile rtsp --profile rtsp-test up -d
```

The API has no login, so do not open it to the internet. Keep it in your local network or in a private VPN; for our
remote demo we used Tailscale.

## Tests

```bash
python -m unittest        # backend
cd app && flutter test    # app
```

## What is where

- `api.py`: the API (`/clips`, `/incidents`)
- `detector.py`: loading the model and preparing frames
- `incident_gate.py`: when a clip becomes an incident
- `storage.py`: PostgreSQL and MinIO
- `telegram_bot.py`: alerts and buttons
- `rtsp_ingest.py`: RTSP camera to clips
- `app/`: the Flutter app
- `eval.py`, `train.py`, `e2e_eval.py`: model evaluation, fine-tuning and the end-to-end test
- `soak_test.py`: long run against the running system (memory, errors, broken uploads)
- `docs/`: report and presentation

## Data and model

- RWF-2000 from Hugging Face (`nghaanh03/RWF-2000`)
- Fight Detection Surveillance dataset (`MohamedSebaie/Fight_Detection_From_Surveillance_Cameras-PyTorch_Project`)
- X3D-S from PyTorchVideo (Apache 2.0)

## Team

- Nurdaulet Tolendi: project manager
- Daniyar Yessimov: machine learning
- Aron Nurgaliyev: backend
- Aldiyar Dinislam: mobile app, Telegram bot, integration
- Dimash Dikhambayev: QA
