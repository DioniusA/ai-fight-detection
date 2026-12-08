# AI Fight Detection — Final Defense speech (~13 min with the demo video)

Order: Nurdaulet → Aldiyar → Daniyar → Aron → Aldiyar → Dimash → Aldiyar (demo) → Dimash → Nurdaulet

Timing: speech ~12 min (about 130 words per minute), the demo video (62 s) is played during Slide 11 — ~13 min in
total. Demo video: data/demo/demo_2026-12-08.mp4 (not in the repository). If time is short, skip the future work list
(Slide 12) and play the video only up to 0:46.

## Slide 1 — Title · Nurdaulet (PM) · ~30 sec
Good afternoon. We are the AI Fight Detection team, and this is our final defense. In the proposal we promised a system that turns an ordinary camera into a safety assistant: the camera films, a server recognizes a fight, and a Telegram bot alerts a real person, who confirms or rejects the alert. Since the report we added two things: real surveillance cameras over RTSP and a long stability test. I'm Nurdaulet Tolendi, the project manager.

## Slide 2 — Problem and results · Nurdaulet (PM) · ~1 min
The problem is simple. Cameras are everywhere, but almost nobody watches the live feed, so a fight is noticed late.
Here is what we delivered. The model finds 9 of 10 fights on videos it never saw, with F1 0.88. The alert arrives about 2.8 seconds after a fight starts. The system now takes video from a phone or from an IP camera. And it ran for 35 minutes under load with zero errors and zero false incidents on calm video. The code is covered by 75 automated tests.
Aldiyar will show how the parts fit together.

## Slide 3 — Architecture · Aldiyar (Mobile, Bot, Integration) · ~1 min
Thank you, Nurdaulet. This is the whole system on one slide.
On the left are the cameras. Our Flutter app records the phone camera in 2.5-second clips. An IP camera sends an RTSP stream, and a small service cuts it into the same clips. Both send clips to one endpoint.
In the middle is the backend: FastAPI runs the X3D-S model on the GPU. If a clip shows a fight, the server creates an incident. It goes to three places: PostgreSQL keeps the history and status, MinIO stores the video and a key frame, and the Telegram bot sends the alert. A person presses "Confirm" or "False alarm", and the app shows the result in History.
Everything runs in Docker Compose on one PC with an RTX 5060 Ti, and the API is not open to the internet. Daniyar will explain the model.

## Slide 4 — The model · Daniyar (ML) · ~1 min
Thank you, Aldiyar. A fight is a movement, not a pose, so one photo is not enough. We use X3D-S, a small 3D convolutional network for video from Facebook Research, open source under Apache 2.0.
One input is 13 frames, every 6th frame, which is about 2.6 seconds of video at 182 by 182 pixels. The output is one number, the probability of a fight. One clip takes about 31 milliseconds on our GPU, so the model is not the bottleneck.
We started from a checkpoint the team had trained on the Surveillance dataset of 300 videos, and first measured it on RWF-2000, a standard benchmark of 2,000 real surveillance videos.

## Slide 5 — Fine-tuning · Daniyar (ML) · ~1 min
On the 400 validation videos of RWF-2000 the original model had F1 0.79 and recall 0.73, so it missed more than a quarter of the fights. For a safety system that is the worst error.
We fine-tuned it on the 1,600 training videos of RWF-2000 plus the Surveillance set, with random crops, scaling and flips. Validation videos were never used for training; the script checks this by file names.
Recall went from 0.73 to 0.91 and F1 from 0.79 to 0.88. Precision dropped a little, from 0.87 to 0.85. We accept this: a false alarm costs one tap, a missed fight costs much more. To be honest, the same validation set chose the epoch, so the numbers are slightly optimistic. Aron will continue.

## Slide 6 — Backend · Aron (Backend) · ~1 min
Thank you, Daniyar. The backend is a FastAPI service with one main endpoint, POST clips. A camera sends a video file and its camera id; the server decodes the clip, runs the model and answers with the probability.
One clip above 0.5 creates an incident. Two clips in a row would add 2.5 seconds of delay and changed precision by only one point, so we use one. After an incident the camera has a 30-second cooldown: one fight gives one alert, not ten.
The clip and key frame go to MinIO, a row to PostgreSQL, and the Telegram alert is sent in the background. If the database or storage is down, the alert still goes out. Everything starts with one command, docker compose up.

## Slide 7 — Real CCTV cameras · Aron (Backend) · ~1 min
Real surveillance cameras do not run our app; they stream video over RTSP. So we added a separate service for them.
It reads the stream with OpenCV over TCP, scales frames down to 480 pixels, cuts 2.5-second clips and sends them to the same POST clips with its own camera id. So the cooldown, the database, the storage and the Telegram alert work exactly as for the phone.
A camera can disappear at any moment, so the service reconnects by itself, with pauses of 1, 2, 4 and up to 30 seconds. If the server is slow, it keeps at most three clips in the queue and drops the rest, so the delay does not grow.
We tested it with a simulated IP camera: a media server streams a fight video in a loop. Incidents were created and the alerts arrived from camera "cctv1". We have not yet tested a physical IP camera. Aldiyar will show the user side.

## Slide 8 — What the person sees · Aldiyar (Mobile, Bot, Integration) · ~1 min 15 sec
These are frames from our demo recording, with the new design of the app.
On the left is the Camera screen. It shows whether the server is online, a chart of the last clips with the 0.5 threshold, and counters of sent and dropped clips. When an incident happens, the frame turns red and a panel shows "Fight detected" with the probability.
In the middle is the Telegram alert: the video clip, the camera, the time, the probability and two buttons. We send a video and not a single frame, because from one frame it is not always clear that it is a fight. After a tap the status is saved and the buttons disappear.
On the right is History: every incident with its frame and status, grouped by day, with filters, refreshed every five seconds. Dimash will tell how we tested the system.

## Slide 9 — Stability test · Dimash (QA) · ~1 min 15 sec
Thank you, Aldiyar. For the final we wanted the system to work not only once, but for a long time.
We ran a 35-minute stress test: one fake camera sent a clip every 2.5 seconds, 840 requests, and at the same time the RTSP camera streamed a calm video. Calm clips produced zero false incidents, every planted fight produced an incident, and broken files got a correct error instead of a crash. The median server time was 0.06 seconds.
The test found a real bug: the API memory grew by about 100 megabytes per minute. The cause was GPU inference from new threads. We moved the model to one fixed thread, and memory stayed flat at about 1.25 gigabytes. We also stopped the database and the storage on purpose: the alert still arrived. Altogether there are 65 backend tests and 10 app tests.

## Slide 10 — End-to-end metrics · Dimash (QA) · ~1 min
We also measured the whole pipeline, not only the model. Our script cuts all 400 validation videos into 2.5-second clips, like the app does, and sends them to the real API with production settings.
The result: F1 0.88, recall 0.905, precision 0.86, and on average 2.8 seconds from the start of a video to the alert. 91 percent of fights were caught on the first clip. Almost all of the delay is the clip length; the server adds about 0.1 second. Network and Telegram delivery are not included, so in real life it is a little more. Aldiyar will show the recording.

## Slide 11 — Demo video · Aldiyar (Mobile, Bot, Integration) · ~20 sec + video 62 sec
This is a screen recording of our phone in one take, without editing. The server runs on a PC at home, and the phone reaches it through Tailscale, a private network.
(Play the video.)
The phone films surveillance footage on a monitor. I start monitoring; the first clip is calm, probability 0.03. Then the fight starts, the next clip gives 0.99, the frame turns red and "Fight detected" appears. A few seconds later the Telegram notification arrives. I open the alert, play the clip, and press "Confirm". The status changes to confirmed. In History the incident is on top, and the filter shows only confirmed ones.

## Slide 12 — Limitations and future work · Dimash (QA) · ~1 min
We want to be honest about the limits. Our numbers are slightly optimistic, because validation also chose the epoch. About one alert in seven is false: hugs, sports, crowds, camera motion; that is why a person confirms every alert. RTSP was tested only with a simulated camera, not a physical one. And it is one home server, without user accounts, protected only by the private network.
Next steps: use the "False alarm" answers as hard examples for retraining, record our own test set with phones and IP cameras, add accounts for several users, and move the server to a cloud GPU. Nurdaulet will finish.

## Slide 13 — Conclusion · Nurdaulet (PM) · ~40 sec
Thank you, Dimash. In three words: Detect. Alert. Confirm.
We built what we promised: a complete pipeline from a camera to a human decision. The model finds 91 percent of fights, the alert arrives in about three seconds, it works with a phone and with RTSP cameras, and it passed a 35-minute stability test.
Every member owned one part: Daniyar the model, Aron the backend and cameras, Aldiyar the app, the bot and the integration, Dimash testing, and I managed the plan and deadlines. The code is on GitHub. Thank you. We are happy to answer your questions.
