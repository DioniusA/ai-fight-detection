"""Долгий прогон работающего compose: клипы 2.5 с на POST /clips подряд, как шлёт телефон.

В основном спокойные клипы RWF-2000 val (по которым в e2e_stage4 не было инцидента), раз в --fight-every-min минут —
клип с дракой (с cooldown 30 с это один алерт), раз в ~3 мин — битые загрузки (пустой файл, мусор, обрезанный mp4):
ждём 422, а не 5xx. Раз в 30 с — память контейнеров (docker stats) и GPU (nvidia-smi). В конце — сводка и ошибки
из логов api/bot/rtsp за время прогона. Результат — JSON в runs/.
Запуск: python soak_test.py --minutes 35 (система уже поднята: docker compose up -d).
"""

import argparse
import json
import random
import statistics
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from detector import read_frames_rgb
from e2e_eval import encode_mp4, segment_ranges

ROOT = Path(__file__).resolve().parent
CLIP_SEC = 2.5
SAMPLE_EVERY_S = 30
BROKEN_EVERY = 72  # клипов, ~3 мин
NVIDIA_SMI = "/usr/lib/wsl/lib/nvidia-smi"
LOG_ERROR_MARKERS = ("Traceback", "ERROR", "Exception", " 500 ")


def calm_videos(e2e_json: Path, count: int, seed: int) -> list[Path]:
    videos = json.loads(e2e_json.read_text())["videos"]
    calm = [
        ROOT / v["path"] for v in videos if v["label"] == 0 and v["alert_clip"] is None
    ]
    return random.Random(seed).sample(calm, count)


def video_to_clips(path: Path, tmp: Path) -> list[bytes]:
    frames, fps = read_frames_rgb(path)
    return [
        encode_mp4(frames[s:e], fps, tmp / "clip.mp4")
        for s, e in segment_ranges(len(frames), fps, CLIP_SEC)
    ]


def docker_memory_mb() -> dict[str, float]:
    out = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    units = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024}
    mem = {}
    for line in out.splitlines():
        name, usage = line.split(" ", 1)
        if not name.startswith("fight_detection-"):
            continue
        value = usage.split("/")[0].strip()
        for unit, k in units.items():
            if value.endswith(unit):
                mem[name.removeprefix("fight_detection-").removesuffix("-1")] = (
                    float(value[: -len(unit)]) * k
                )
    return mem


def gpu_memory_mb() -> float:
    out = subprocess.run(
        [NVIDIA_SMI, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return float(out.split()[0])


def log_errors(since: str) -> list[str]:
    out = subprocess.run(
        [
            "docker",
            "compose",
            "logs",
            "--since",
            since,
            "--no-color",
            "api",
            "bot",
            "rtsp",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [
        line for line in out.splitlines() if any(m in line for m in LOG_ERROR_MARKERS)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=35)
    parser.add_argument("--api", default="http://localhost:8010")
    parser.add_argument("--camera-id", default="soak")
    parser.add_argument("--fight-every-min", type=float, default=5)
    parser.add_argument(
        "--fight-video",
        type=Path,
        default=ROOT / "data/raw/rwf2000_val/Fight/val_Fight_0155.avi",
    )
    parser.add_argument("--calm-videos", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    started = datetime.now(UTC)
    out = args.out or ROOT / f"runs/soak_{started:%Y%m%d_%H%M%S}.json"
    with tempfile.TemporaryDirectory() as tmp:
        calm = [
            c
            for v in calm_videos(
                ROOT / "runs/e2e_stage4.json", args.calm_videos, args.seed
            )
            for c in video_to_clips(v, Path(tmp))
        ]
        fight = video_to_clips(args.fight_video, Path(tmp))[0]
    broken = [
        ("empty", b""),
        ("garbage", b"not a video" * 100),
        ("truncated", calm[0][: len(calm[0]) // 3]),
    ]
    print(f"спокойных клипов {len(calm)}, прогон {args.minutes} мин", flush=True)

    client = httpx.Client(base_url=args.api, timeout=30)
    requests, samples = [], []
    deadline = time.monotonic() + args.minutes * 60
    next_fight = time.monotonic() + 60
    next_sample = time.monotonic()
    k = 0
    while time.monotonic() < deadline:
        tick = time.monotonic()
        if tick >= next_sample:
            samples.append(
                {
                    "t_s": round(tick - deadline + args.minutes * 60),
                    "gpu_mb": gpu_memory_mb(),
                    **docker_memory_mb(),
                }
            )
            print(json.dumps(samples[-1], ensure_ascii=False), flush=True)
            next_sample += SAMPLE_EVERY_S
        if k % BROKEN_EVERY == BROKEN_EVERY - 1:
            kind, data = broken[(k // BROKEN_EVERY) % len(broken)]
        elif tick >= next_fight:
            kind, data = "fight", fight
            next_fight += args.fight_every_min * 60
        else:
            kind, data = "calm", calm[k % len(calm)]
        k += 1
        t0 = time.perf_counter()
        try:
            r = client.post(
                "/clips",
                files={"file": ("clip.mp4", data, "video/mp4")},
                data={"camera_id": args.camera_id},
            )
            status, body = r.status_code, (r.json() if r.status_code == 200 else None)
        except httpx.HTTPError as exc:
            status, body = f"error: {exc}", None
        requests.append(
            {
                "kind": kind,
                "status": status,
                "latency_s": time.perf_counter() - t0,
                "fight_prob": body and body["fight_prob"],
                "incident": bool(body and body["incident"]),
            }
        )
        if kind != "calm" or requests[-1]["incident"]:
            print(json.dumps(requests[-1], ensure_ascii=False), flush=True)
        time.sleep(max(0.0, CLIP_SEC - (time.monotonic() - tick)))

    ok = [r["latency_s"] for r in requests if r["status"] == 200]
    by_kind_status: dict[str, int] = {}
    for r in requests:
        key = f"{r['kind']} {r['status']}"
        by_kind_status[key] = by_kind_status.get(key, 0) + 1
    summary = {
        "started_utc": started.isoformat(),
        "minutes": args.minutes,
        "requests": len(requests),
        "by_kind_status": by_kind_status,
        "incidents": sum(r["incident"] for r in requests),
        "calm_incidents": sum(r["incident"] for r in requests if r["kind"] == "calm"),
        "latency_s": {
            "median": statistics.median(ok),
            "p95": statistics.quantiles(ok, n=20)[-1],
            "max": max(ok),
        },
        "memory_first": samples[0],
        "memory_last": samples[-1],
        "memory_max": {
            k: max(s[k] for s in samples if k in s) for k in samples[0] if k != "t_s"
        },
        "log_errors": log_errors(started.isoformat()),
    }
    out.write_text(
        json.dumps(
            {"summary": summary, "samples": samples, "requests": requests},
            ensure_ascii=False,
            indent=1,
        )
    )
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"-> {out}")


if __name__ == "__main__":
    main()
