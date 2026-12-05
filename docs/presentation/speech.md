# AI Fight Detection — Final project defense speech (~12 min with the demo video)

Order: Nurdaulet → Aldiyar → Daniyar → Aron → Aldiyar → Dimash → Aldiyar (demo) → Dimash → Nurdaulet

Timing: speech ~11 min (about 130 words per minute), the demo video (35 s) is played during Slide 9 — ~12 min in
total. Demo video: data/demo/demo_2026-12-05.mp4 (not in the repository). If time is short, skip the future work list
(Slide 10).

## Slide 1 — Title · Nurdaulet (PM) · ~30 sec
Good afternoon, everyone. We are the AI Fight Detection team, and today we present our final project. In the proposal we promised a system that turns an ordinary phone camera into a safety assistant: the phone films, a server recognizes a fight, and a Telegram bot alerts a real person. Today we will show that this system works end to end, with real numbers and a recording of the whole path. I'm Nurdaulet Tolendi, the project manager.

## Slide 2 — Problem and results · Nurdaulet (PM) · ~1 min
Let me remind you of the problem. Cameras are everywhere, but almost nobody watches the live feed. A fight is noticed late, by a passer-by, or when someone reviews the recording the next day.
On the slide you see what we promised and what we delivered. The model: X3D-S, fine-tuned on two open datasets, F1 0.88 on videos it never saw in training. The backend: FastAPI, PostgreSQL and MinIO, started with one command. The mobile app streams the camera and shows incident history. The Telegram alert comes with the video clip and two buttons. And the alert arrives about 2.8 seconds after the fight starts.
All five goals from the proposal are done. Aldiyar will show how the parts fit together.

## Slide 3 — Architecture · Aldiyar (Mobile, Bot, Integration) · ~1 min 15 sec
Thank you, Nurdaulet. This is the whole system on one slide.
On the left is the phone. Our Flutter app records the camera in clips of 2.5 seconds and sends every clip to the server.
In the middle is the backend. FastAPI receives the clip and runs the X3D-S model on the GPU. If the clip shows a fight, the server creates an incident.
The incident goes to three places: PostgreSQL keeps the history and the status, MinIO stores the video clip and a key frame, and the Telegram bot sends the alert. The person presses "Confirm" or "False alarm", and the status in the database changes. The app then shows the incident in the History screen.
Everything runs in Docker Compose on one PC with an RTX 5060 Ti. The API is never open to the internet. Now Daniyar will explain the model.

## Slide 4 — The model · Daniyar (ML) · ~1 min
Thank you, Aldiyar. A fight is a movement, not a pose, so a single photo is not enough. We use X3D-S, a 3D convolutional network for video from Facebook Research, open source under Apache 2.0.
One input to the model is 13 frames taken every 6th frame, which is about 2.6 seconds of video, at 182 by 182 pixels. The output is one number: the probability of a fight. On our GPU one clip takes about 31 milliseconds, so the model itself is not the bottleneck.
We started from a checkpoint that the team had trained earlier on the Fight Detection Surveillance dataset, with 300 videos. But before building anything on top of it, we measured it on RWF-2000, a standard benchmark of 2,000 real surveillance videos.

## Slide 5 — Fine-tuning · Daniyar (ML) · ~1 min 15 sec
And the measurement showed a problem. On the 400 validation videos of RWF-2000, the original model had F1 0.79 and recall only 0.73. That means it missed more than a quarter of the fights. For a safety system this is the worst kind of error.
So we fine-tuned it on the 1,600 training videos of RWF-2000 plus the surveillance dataset, with random crops, scaling and flips. The validation videos were never used for training; our training script checks this by file names.
The result is on the chart. Recall went from 0.73 to 0.91, and F1 from 0.79 to 0.88. Precision dropped a little, from 0.87 to 0.85. We accept this trade-off: a false alarm costs one button press, a missed fight costs much more.
To be honest: we used the same validation set to choose the training epoch, so these numbers are slightly optimistic. Aron will continue with the backend.

## Slide 6 — Backend · Aron (Backend) · ~1 min 15 sec
Thank you, Daniyar. The backend is a FastAPI service with one main endpoint, POST clips. The phone sends a video file and a camera id. The server decodes the clip, runs the model and answers with the fight probability.
The key part is the incident logic. One clip above 0.5 creates an incident. We first planned to require two clips in a row, but with 2.5-second clips this adds another 2.5 seconds of delay, and on validation it changed precision by only one point. After an incident the camera goes into a 30-second cooldown, so one fight gives one alert, not ten.
When an incident is created, the clip and a key frame go to MinIO, a row goes to PostgreSQL, and the Telegram alert is sent in the background, so a slow Telegram never blocks the phone. Everything starts with docker compose up, with the model on the GPU. The backend is covered by 43 unit tests.

## Slide 7 — Telegram bot and app · Aldiyar (Mobile, Bot, Integration) · ~1 min 15 sec
This is what the user sees; these are real screenshots from our demo. On the left is the Telegram alert: one message with the video clip, the camera, the time and the probability, and two buttons. We send the video and not just a frame, because from a single frame it is not always clear that it is a fight.
When the person presses "Confirm" or "False alarm", the status in the database changes, the message shows the new status and the buttons disappear. The bot receives button presses by long polling, so the server needs no public address.
Next to it is the History screen of our Flutter app. The Camera screen records 2.5-second clips in a loop and shows the latest probability. If the network is slow, the app drops new clips instead of building a queue, so the delay does not grow. The History screen shows every incident with its frame and status, and refreshes every five seconds. Dimash will show how we measured the whole system.

## Slide 8 — End-to-end metrics · Dimash (QA) · ~1 min 15 sec
Thank you, Aldiyar. A good model is not the same as a good system, so we tested the whole pipeline, not only the model.
Our script takes all 400 validation videos, cuts each one into 2.5-second clips exactly like the app does, and sends every clip to the real API with the production settings. Only the database, storage and Telegram are replaced by fakes, so 400 videos do not flood the bot.
The result: F1 0.883, precision 0.86, recall 0.905. And the time to alert: on average 2.8 seconds from the start of the video. 91 percent of the fights were detected on the very first clip. Almost all of this time is the clip length itself; the server adds only about 0.1 second. Network upload and Telegram delivery are not included, so in real life it is a few seconds more.
We also tested the full path with a real phone, over Wi-Fi and over mobile internet. Aldiyar will show a recording of it.

## Slide 9 — Demo video · Aldiyar (Mobile, Bot, Integration) · ~30 sec + video 35 sec
This is a screen recording of our phone, made in one take, without any editing. The server is running on a PC at home, and the phone is on mobile internet. It reaches the server through Tailscale, a private VPN network, so the API is closed to everyone else.
(Play the video.)
The phone is filming a fight video on a laptop screen. After the first clip, the probability is 1.00 and the app shows "Fight detected". Three seconds later the Telegram notification arrives. Here is the alert with the video and two buttons. I press "Confirm", and the status changes. And in History the incident is on top, confirmed.
The card below it, with probability 0.56, is an earlier test where the model reacted to a street scene: exactly the kind of false alarm that the human check is for.

## Slide 10 — Limitations and future work · Dimash (QA) · ~1 min
We also want to be honest about the limits. First, our numbers are slightly optimistic, because validation was used to choose the epoch; a separate test set would be fairer. Second, precision 0.86 means about one alert in seven is false: hugs, sports, crowds and fast camera motion. That is exactly why a human confirms every alert. Third, the model was trained on surveillance cameras, so a hand-held phone or dark scenes reduce the probability. And fourth, it is one home server with no authentication, protected only by the private network.
Next steps: use the "False alarm" answers as hard negatives for retraining, record our own test set, support IP cameras and several users, and move the server to a cloud GPU. Nurdaulet will finish.

## Slide 11 — Conclusion · Nurdaulet (PM) · ~45 sec
Thank you, Dimash. Let me summarize in three words: Detect. Alert. Confirm.
We built what we promised: a complete pipeline from a phone camera to a human decision. The model finds 91 percent of fights with F1 0.88, the alert arrives in about three seconds, and a person makes the final decision with one button.
Every member owned one part: Daniyar the model, Aron the backend, Aldiyar the app, the bot and the integration, Dimash testing, and I managed the plan and the deadlines. The source code is on GitHub. Thank you for your attention. We are happy to answer your questions.
