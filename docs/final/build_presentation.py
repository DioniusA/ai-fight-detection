"""Презентация к финальной защите (Final Defense), в стиле презентации этапа 5 (docs/presentation).

uv run --no-project --with python-pptx python docs/final/build_presentation.py
"""

import re
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

HERE = Path(__file__).parent
OUT = HERE / "AI_Fight_Detection_Final_Defense.pptx"
GITHUB_URL = "github.com/DioniusA/ai-fight-detection"

BG_DARK, BG_NAVY = "0A0E1F", "0F1633"
TEXT, MUTED, FAINT = "E8ECFF", "9AA4CC", "6B7499"
CYAN, VIOLET, VIOLET_L, BLUE = "22D3EE", "8B5CF6", "A78BFA", "3B82F6"
HEAD, BODY, MONO = "Manrope", "Inter", "Courier New"
X0, W0 = 0.89, 11.55  # левое поле и ширина контента

prs = Presentation()
prs.core_properties.author = prs.core_properties.last_modified_by = "AI Fight Detection team"
prs.core_properties.title = "AI Fight Detection: Final Defense"
prs.core_properties.comments = ""
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def _fill(shape, color, alpha=None):
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    if alpha is not None:
        clr = shape.fill._xPr.find(qn("a:solidFill"))[0]
        etree.SubElement(clr, qn("a:alpha")).set("val", str(alpha * 1000))


def _line(shape, color=None, alpha=None, width=0.5):
    if color is None:
        shape.line.fill.background()
        return
    shape.line.color.rgb = RGBColor.from_string(color)
    shape.line.width = Pt(width)
    if alpha is not None:
        clr = shape.line._ln.find(qn("a:solidFill"))[0]
        etree.SubElement(clr, qn("a:alpha")).set("val", str(alpha * 1000))


def text(
    slide,
    x,
    y,
    w,
    h,
    paras,
    size=13,
    color=MUTED,
    font=BODY,
    bold=False,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    spacing=None,
    line=1.15,
    gap=0,
):
    """paras: строка, список строк или список списков кусков (text, {color, bold, font, size})."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    if isinstance(paras, str):
        paras = [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line
        if gap and i:
            p.space_before = Pt(gap)
        for chunk in [para] if isinstance(para, str) else para:
            t, o = (chunk, {}) if isinstance(chunk, str) else chunk
            r = p.add_run()
            r.text = t
            f = r.font
            f.name = o.get("font", font)
            f.size = Pt(o.get("size", size))
            f.bold = o.get("bold", bold)
            f.color.rgb = RGBColor.from_string(o.get("color", color))
            if spacing:
                r._r.get_or_add_rPr().set("spc", str(spacing))
    return box


def card(
    slide, x, y, w, h, fill="FFFFFF", alpha=6, border="FFFFFF", balpha=14, radius=0.11
):
    sh = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h)
    )
    sh.adjustments[0] = radius * min(1, 1.37 / min(w, h))
    _fill(sh, fill, alpha)
    _line(sh, border, balpha)
    sh.shadow.inherit = False
    return sh


def pill(slide, x, y, w, label, h=0.39, size=13):
    card(slide, x, y, w, h, VIOLET, 28, VIOLET_L, 50, radius=0.5)
    text(
        slide,
        x,
        y,
        w,
        h,
        label,
        size,
        TEXT,
        bold=True,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
    )


def pills(slide, x, y, labels, gap=0.15, size=13):
    for label in labels:
        w = 0.42 + len(label) * 0.098 * size / 13
        pill(slide, x, y, w, label, size=size)
        x += w + gap


def arrow(slide, x, y, w=0.4, h=0.4, color=VIOLET_L, size=20, ch="→"):
    text(
        slide,
        x,
        y,
        w,
        h,
        ch,
        size,
        color,
        bold=True,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
    )


def info_card(
    slide,
    x,
    y,
    w,
    h,
    title,
    body,
    head_color=TEXT,
    title_size=18,
    body_size=13,
    kicker=None,
):
    card(slide, x, y, w, h)
    ty = y + 0.25
    if kicker:
        text(slide, x + 0.25, ty, w - 0.5, 0.5, kicker, 28, CYAN, HEAD, bold=True)
        ty += 0.55
    text(
        slide,
        x + 0.25,
        ty,
        w - 0.5,
        0.35,
        title,
        title_size,
        head_color,
        HEAD,
        bold=True,
    )
    text(slide, x + 0.25, ty + 0.4, w - 0.5, h - (ty - y) - 0.5, body, body_size, MUTED)


def stat(slide, x, y, w, h, value, label, color=CYAN, value_size=40):
    card(slide, x, y, w, h)
    text(
        slide,
        x + 0.25,
        y + 0.2,
        w - 0.5,
        0.75,
        value,
        value_size,
        color,
        HEAD,
        bold=True,
    )
    text(
        slide,
        x + 0.25,
        y + 0.3 + value_size / 72 * 1.3,
        w - 0.5,
        h - 1.0,
        label,
        13,
        MUTED,
    )


SPEECH = (HERE / "speech.md").read_text(encoding="utf-8")
NOTES = ["Slide " + b.strip() for b in re.split(r"\n## Slide \d+ — ", SPEECH)[1:]]


def new_slide(kicker, title, bg=BG_NAVY, title_size=38):
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = RGBColor.from_string(bg)
    n = len(prs.slides)
    text(s, X0, 0.89, W0, 0.27, kicker.upper(), 13, CYAN, bold=True, spacing=300)
    if title:
        parts = [title] if isinstance(title, str) else title
        text(
            s,
            X0,
            1.4,
            W0,
            1.0,
            [[(t, {"color": c}) for t, c in parts]]
            if not isinstance(title, str)
            else title,
            title_size,
            TEXT,
            HEAD,
            bold=True,
            line=1.05,
        )
    text(
        s,
        X0,
        6.83,
        W0,
        0.25,
        f"AI Fight Detection · Final Defense · {n:02d}",
        12,
        FAINT,
    )
    s.notes_slide.notes_text_frame.text = NOTES[n - 1]
    return s


PHONE_H = 3.7
PHONE_W = PHONE_H * 566 / 1226  # кадры записи экрана телефона 566×1226


def phone_shot(slide, x, y, name, caption=None, h=PHONE_H):
    w = h * 566 / 1226
    card(slide, x - 0.06, y - 0.06, w + 0.12, h + 0.12, radius=0.06)
    slide.shapes.add_picture(str(HERE / "assets" / name), Inches(x), Inches(y), Inches(w), Inches(h))
    if caption:
        text(slide, x - 0.2, y + h + 0.14, w + 0.4, 0.25, caption, 12, FAINT, align=PP_ALIGN.CENTER)


# 1 — титул
s = new_slide("Final defense", None, BG_DARK)
s.shapes.add_picture(
    str(HERE / "assets/hero.png"), Inches(7.81), Inches(1.32), Inches(4.86), Inches(4.86)
)
text(
    s, X0, 1.53, 7.15, 1.95, [["AI Fight"], [("Detection", {"color": CYAN})]],
    68, TEXT, HEAD, bold=True, line=0.95,
)
text(
    s, X0, 3.73, 6.6, 0.74,
    "From a phone or CCTV camera to a Telegram alert, and a person who decides.",
    19, MUTED,
)
for i, name in enumerate(
    ["Nurdaulet Tolendi", "Aldiyar Dinislam", "Daniyar Yessimov", "Aron Nurgaliyev", "Dimash Dikhambayev"]
):
    pill(s, X0 + (i % 3) * 2.17, 4.73 + (i // 3) * 0.52, 2.1, name)

# 2 — проблема и итог
s = new_slide("Problem & results", "Promised in the proposal, delivered, tested")
text(
    s, X0, 2.35, W0, 0.6,
    [[("Problem: ", {"color": TEXT, "bold": True}),
      "cameras record, but nobody watches the live feed, so fights are noticed late."]],
    16, MUTED,
)
cw, gap = 2.16, 0.19
for i, (v, l) in enumerate(
    [
        ("0.88", "F1 on 400 unseen RWF-2000 videos"),
        ("0.91", "recall: 9 of 10 fights found"),
        ("2.8 s", "from fight start to alert (server side)"),
        ("0", "errors in a 35-min stress test"),
        ("75", "automated tests: 65 backend + 10 app"),
    ]
):
    stat(s, X0 + i * (cw + gap), 3.1, cw, 1.75, v, l, CYAN if i < 3 else VIOLET_L)
pills(s, X0, 5.25, ["Model", "Backend", "Mobile app", "Telegram bot", "RTSP cameras", "Stability"])

# 3 — архитектура
s = new_slide("Architecture", "One pipeline from camera to decision")
y = 2.75
for i, (name, desc) in enumerate([("Phone app", "Flutter, 2.5 s clips"), ("IP camera", "RTSP → 2.5 s clips")]):
    yy = y - 0.1 + i * 1.15
    card(s, X0, yy, 2.55, 0.95)
    text(s, X0 + 0.22, yy + 0.15, 2.2, 0.3, name, 16, TEXT, HEAD, bold=True)
    text(s, X0 + 0.22, yy + 0.5, 2.2, 0.3, desc, 12, MUTED)
arrow(s, 3.5, y + 0.67)
info_card(s, 3.95, y, 2.75, 1.95, "API + X3D-S", "GPU model: p ≥ 0.5 → incident", kicker="01")
arrow(s, 6.75, y + 0.67)
for i, (name, desc) in enumerate(
    [("PostgreSQL", "history and status"), ("MinIO", "clip and key frame"), ("Telegram bot", "video + 2 buttons")]
):
    yy = y - 0.45 + i * 0.9
    card(s, 7.2, yy, 2.55, 0.75)
    text(s, 7.42, yy + 0.12, 2.2, 0.3, name, 15, TEXT, HEAD, bold=True)
    text(s, 7.42, yy + 0.42, 2.2, 0.3, desc, 12, MUTED)
arrow(s, 9.8, y + 1.12)
info_card(s, 10.25, y, 2.2, 1.95, "Human", "Confirm or False alarm", kicker="02")
text(
    s, X0, 5.0, W0, 0.35,
    [[("↺  ", {"color": VIOLET_L, "bold": True}),
      "The app polls the incident history and shows every incident with its frame and status."]],
    14, MUTED,
)
pills(s, X0, 5.6, ["Docker Compose", "RTX 5060 Ti 16 GB", "API closed to the internet", "Tailscale for the demo"])

# 4 — модель
s = new_slide("Model", "X3D-S sees motion, not a single photo", BG_DARK)
y = 2.75
card(s, X0, y, 5.6, 1.9)
text(s, X0 + 0.25, y + 0.22, 5.1, 0.3, "One model input", 18, TEXT, HEAD, bold=True)
for i in range(13):
    sq = s.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(X0 + 0.25 + i * 0.39), Inches(y + 0.72), Inches(0.31), Inches(0.42)
    )
    sq.adjustments[0] = 0.2
    _fill(sq, CYAN if i % 2 == 0 else BLUE, 55)
    _line(sq)
text(s, X0 + 0.25, y + 1.3, 5.1, 0.5, "13 frames · every 6th frame · ≈ 2.6 s · 182 × 182 px", 13, MUTED)
arrow(s, 6.55, y + 0.75)
info_card(s, 7.0, y, 2.4, 1.9, "X3D-S", "3D CNN, Kinetics-400 pre-train, Apache 2.0")
arrow(s, 9.45, y + 0.75)
info_card(s, 9.9, y, 2.55, 1.9, "p(fight)", "one number, 0 … 1", head_color=CYAN)
stat(s, X0, 4.95, 3.7, 1.55, "31 ms", "per clip on the GPU (p95 34 ms)")
stat(s, X0 + 3.92, 4.95, 3.7, 1.55, "3 GFLOPs", "per clip: small and fast", VIOLET_L)
stat(s, X0 + 7.84, 4.95, 3.71, 1.55, "1,900", "training videos: RWF-2000 + Surveillance")

# 5 — дообучение
s = new_slide("Fine-tuning", [("Fine-tuning lifted recall ", TEXT), ("0.73 → 0.91", CYAN)])
cd = CategoryChartData()
cd.categories = ["Precision", "Recall", "F1"]
cd.add_series("Original checkpoint", (0.869, 0.730, 0.793))
cd.add_series("Fine-tuned (ours)", (0.854, 0.910, 0.881))
card(s, X0, 2.55, 6.9, 3.75)
gf = s.shapes.add_chart(
    XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(X0 + 0.2), Inches(2.7), Inches(6.5), Inches(3.5), cd
)
ch = gf.chart
ch.has_title = False
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.TOP
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(12)
ch.legend.font.color.rgb = RGBColor.from_string(MUTED)
ch.legend.font.name = BODY
plot = ch.plots[0]
plot.gap_width = 60
plot.overlap = -10
plot.has_data_labels = True
dl = plot.data_labels
dl.number_format, dl.number_format_is_linked = "0.00", False
dl.position = XL_LABEL_POSITION.OUTSIDE_END
dl.font.size, dl.font.bold, dl.font.name = Pt(13), True, BODY
dl.font.color.rgb = RGBColor.from_string(TEXT)
for ser, c in zip(plot.series, ("6B7499", CYAN)):
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = RGBColor.from_string(c)
va = ch.value_axis
va.minimum_scale, va.maximum_scale = 0.5, 1.0
va.has_major_gridlines = True
va.major_gridlines.format.line.color.rgb = RGBColor.from_string("2A3150")
va.format.line.fill.background()
va.tick_labels.font.size = Pt(11)
va.tick_labels.font.color.rgb = RGBColor.from_string(FAINT)
va.tick_labels.font.name = BODY
va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "0.0", False
ca = ch.category_axis
ca.format.line.color.rgb = RGBColor.from_string("2A3150")
ca.tick_labels.font.size = Pt(13)
ca.tick_labels.font.color.rgb = RGBColor.from_string(TEXT)
ca.tick_labels.font.name = BODY
text(s, X0 + 0.25, 6.4, 6.5, 0.25, "RWF-2000 validation, 400 videos, threshold 0.5, two clips in a row", 11, FAINT)
info_card(
    s, 8.0, 2.55, 4.44, 1.85, "Training",
    "RWF-2000 train (1,600) + Surveillance (300); random scale, crop and flip; AdamW, OneCycle, seed 0. "
    "Validation videos never used for training.",
)
info_card(
    s, 8.0, 4.5, 4.44, 1.85, "Trade-off we accept",
    "Precision −0.015, recall +0.18. A false alarm costs one tap, a missed fight costs much more.",
    head_color=CYAN,
)

# 6 — backend
s = new_slide("Backend", "FastAPI turns clips into incidents", BG_DARK)
card(s, X0, 2.65, 5.2, 2.55)
text(s, X0 + 0.25, 2.88, 4.7, 0.3, "API", 18, TEXT, HEAD, bold=True)
text(
    s, X0 + 0.25, 3.35, 4.7, 1.7,
    [
        [("POST ", {"color": CYAN, "bold": True}), ("/clips", {"color": TEXT})],
        [("GET  ", {"color": VIOLET_L, "bold": True}), ("/incidents", {"color": TEXT})],
        [("GET  ", {"color": VIOLET_L, "bold": True}), ("/incidents/{id}/frame", {"color": TEXT})],
        [("422 unreadable video · 413 over 50 MB", {"font": BODY, "size": 13, "color": MUTED})],
    ],
    16, TEXT, MONO, gap=8,
)
gx = X0 + 5.45
for i, (k, t, b) in enumerate(
    [
        ("0.5", "Threshold", "a clip with p ≥ 0.5 is positive"),
        ("1 clip", "To confirm", "2 clips add 2.5 s of delay for −0.01 precision"),
        ("30 s", "Cooldown", "per camera: one fight → one alert"),
    ]
):
    yy = 2.65 + i * 0.88
    card(s, gx, yy, 6.1, 0.75)
    text(s, gx + 0.25, yy, 1.3, 0.75, k, 20, CYAN, HEAD, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, gx + 1.6, yy, 1.45, 0.75, t, 15, TEXT, HEAD, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, gx + 3.05, yy, 2.9, 0.75, b, 12, MUTED, anchor=MSO_ANCHOR.MIDDLE)
text(
    s, X0, 5.45, W0, 0.35,
    [[("Incident → ", {"color": TEXT, "bold": True}),
      "clip + frame to MinIO, row to PostgreSQL, alert in the background, "
      "even when the database or storage is down."]],
    14, MUTED,
)
pills(s, X0, 5.95, ["FastAPI", "PostgreSQL 17", "MinIO", "docker compose up", "GPU in Docker", "65 tests"])

# 7 — RTSP-камеры
s = new_slide("Real CCTV cameras", [("IP cameras over ", TEXT), ("RTSP", CYAN), (", same pipeline", TEXT)])
y = 2.6
info_card(s, X0, y, 2.6, 1.75, "IP camera", "RTSP stream, H.264, any vendor", kicker="01")
arrow(s, X0 + 2.65, y + 0.65)
info_card(
    s, X0 + 3.1, y, 3.5, 1.75, "RTSP ingest service",
    "OpenCV over TCP · frames to 480 px · 2.5 s clips", kicker="02",
)
arrow(s, X0 + 6.65, y + 0.65)
info_card(
    s, X0 + 7.1, y, 4.45, 1.75, "POST /clips, camera_id = cctv1",
    "Same cooldown, database, storage and Telegram alert as the phone", kicker="03", head_color=CYAN,
)
for i, (t, b) in enumerate(
    [
        ("Reconnects itself", "camera or server gone: retry after 1, 2, 4 … 30 s"),
        ("Delay does not grow", "at most 3 clips in the queue, older ones dropped"),
        ("Tested", "simulated IP camera (MediaMTX) streams a fight video → alerts from cctv1"),
    ]
):
    info_card(s, X0 + i * 3.92, 4.6, 3.72, 1.55, t, b, title_size=16)
text(
    s, X0, 6.3, W0, 0.3,
    "Not yet tested with a physical IP camera.", 12, FAINT,
)

# 8 — что видит человек
s = new_slide("App & Telegram bot", [("What the ", TEXT), ("person", CYAN), (" sees", TEXT)])
ty, ph = 2.35, 3.85
pw = ph * 566 / 1226
for i, (name, cap) in enumerate(
    [("demo_incident.jpg", "Camera · incident"), ("demo_tg.jpg", "Telegram alert"), ("demo_history.jpg", "History · Confirmed")]
):
    phone_shot(s, X0 + i * (pw + 0.35), ty, name, cap, h=ph)
cx = X0 + 3 * pw + 1.05
cw_ = X0 + W0 - cx
for i, (t, b_) in enumerate(
    [
        ("Camera", "server status, p of the last clips with the 0.5 line, sent / dropped; red frame on a fight"),
        ("Telegram", "the clip, camera, time, p; Confirm / False alarm → status saved"),
        ("History", "every incident with frame and status, by day, with filters; refresh every 5 s"),
    ]
):
    info_card(s, cx, ty + i * 1.37, cw_, 1.22, t, b_, title_size=16, body_size=12)

# 9 — стабильность
s = new_slide("Stability test", "35 minutes under load, then fixed what broke", BG_DARK)
for i, (v, l, c) in enumerate(
    [
        ("1,683", "clips: 840 sent every 2.5 s + 843 from the RTSP camera", CYAN),
        ("0", "false incidents on calm video; 7 of 7 planted fights → incident", CYAN),
        ("0.06 s", "median server time (p95 0.19 s)", CYAN),
        ("0", "errors in the logs; 11 broken files → 422, no crash", VIOLET_L),
    ]
):
    stat(s, X0 + i * 2.95, 2.4, 2.7, 1.75, v, l, c, value_size=34)
info_card(
    s, X0, 4.45, 5.65, 1.95, "Bug found: memory leak",
    "API memory grew ~100 MB per minute: GPU inference from new threads. "
    "Model moved to one fixed thread → 1,213 → 1,254 MB in 35 min.",
    head_color=CYAN, body_size=13,
)
info_card(
    s, X0 + 5.9, 4.45, 5.65, 1.95, "Failures on purpose",
    "Database stopped, storage stopped, camera cut, API restarted: the alert still goes out, "
    "the RTSP service reconnects by itself.",
    body_size=13,
)

# 10 — E2E-метрики
s = new_slide("End-to-end evaluation", "The whole system, not only the model")
text(
    s, X0, 2.3, W0, 0.6,
    "400 RWF-2000 validation videos → 2.5 s MP4 clips → real POST /clips with production "
    "settings (DB, storage and Telegram faked)",
    14, MUTED,
)
for i, (v, l, c) in enumerate(
    [
        ("0.883", "F1", CYAN),
        ("0.905", "recall · 181 of 200 fights", CYAN),
        ("0.862", "precision · 29 false alarms", VIOLET_L),
        ("2.81 s", "mean time to alert", CYAN),
    ]
):
    stat(s, X0 + i * 2.95, 3.05, 2.7, 1.55, v, l, c, value_size=36)
card(s, X0, 4.85, 7.6, 1.7)
rows = [
    ("Time, s", "mean", "median", "p95"),
    ("Time to alert", "2.81", "2.60", "5.06"),
    ("End of the clip", "2.72", "2.50", "5.00"),
    ("Server request", "0.08", "0.06", "0.11"),
]
for r, row in enumerate(rows):
    for c_, cell in enumerate(row):
        cx = X0 + 0.25 + (0 if c_ == 0 else 2.6 + (c_ - 1) * 1.55)
        text(
            s, cx, 5.0 + r * 0.36, 2.5 if c_ == 0 else 1.4, 0.32, cell, 13,
            FAINT if r == 0 else (TEXT if c_ == 0 or r == 1 else MUTED),
            bold=(r == 1 or c_ == 0) and r != 0,
            align=PP_ALIGN.LEFT if c_ == 0 else PP_ALIGN.RIGHT,
        )
info_card(
    s, 8.75, 4.85, 3.69, 1.7, "91 % on the first clip",
    "The delay is the clip length; the server adds ~0.1 s.", head_color=CYAN, body_size=13,
)

# 11 — демо
s = new_slide("Demo", [("Recorded demo: ", TEXT), ("62 seconds, one take", CYAN)], BG_DARK)
phone_shot(s, X0, 2.45, "demo_notify.jpg", "Video at 0:20")
cx = X0 + PHONE_W + 0.5
cw_ = X0 + W0 - cx
card(s, cx, 2.39, cw_, PHONE_H + 0.12)
steps = [
    ("0:08", "Start monitoring: CCTV footage on a monitor"),
    ("0:12", "First clip is calm: p = 0.03"),
    ("0:15", "Fight starts → p = 0.99, “Fight detected”"),
    ("0:19", "Telegram notification arrives"),
    ("0:34", "Alert: video, camera, time, p, two buttons"),
    ("0:43", "Confirm → “Status: confirmed”"),
    ("0:54", "History: incident on top, Confirmed"),
]
for i, (t, d) in enumerate(steps):
    yy = 2.58 + i * 0.44
    text(s, cx + 0.3, yy, 0.9, 0.4, t, 16, CYAN, HEAD, bold=True)
    text(s, cx + 1.25, yy + 0.03, cw_ - 1.5, 0.4, d, 14, TEXT)
text(
    s, cx + 0.3, 2.58 + len(steps) * 0.44 + 0.08, cw_ - 0.6, 0.5,
    "08.12.2026 · screen recording of a Samsung Galaxy S22 · Tailscale → PC at home",
    12, FAINT,
)

# 12 — ограничения
s = new_slide("Limitations & future work", "What we know is not solved yet")
lim = [
    ("Optimistic numbers", "validation also chose the epoch; no separate test set"),
    ("False alarms", "≈ 1 in 7: hugs, sports, crowds, camera motion"),
    ("RTSP", "tested with a simulated camera, not a physical one"),
    ("One home server", "no user accounts; protected only by the private network"),
]
fut = [
    "“False alarm” answers → hard examples for retraining",
    "Own test set from phones and IP cameras",
    "Accounts for several users and cameras",
    "Cloud GPU or edge device instead of a home PC",
]
for i, (t, b) in enumerate(lim):
    x, y = X0 + (i % 2) * 3.62, 2.55 + (i // 2) * 2.0
    info_card(s, x, y, 3.42, 1.8, t, b, title_size=17)
fx = X0 + 7.3
card(s, fx, 2.55, 4.25, 3.8, VIOLET, 14, VIOLET_L, 40)
text(s, fx + 0.25, 2.8, 3.8, 0.35, "Next steps", 18, TEXT, HEAD, bold=True)
text(s, fx + 0.25, 3.3, 3.8, 2.9, [[("→  ", {"color": CYAN, "bold": True}), f] for f in fut], 14, TEXT, gap=10)

# 13 — итог
s = new_slide("Conclusion", None, BG_DARK)
text(
    s, X0, 1.41, 10.73, 0.99,
    [[("Detect. ", {"color": CYAN}), ("Alert. ", {"color": VIOLET_L}), ("Confirm.", {"color": TEXT})]],
    60, TEXT, HEAD, bold=True,
)
text(s, X0, 2.65, 10.5, 0.37, "A working pipeline from a camera to a human decision.", 18, MUTED)
for i, (t, b) in enumerate(
    [
        ("F1 0.88", "91 % of fights found on unseen videos"),
        ("≈ 3 s", "from fight start to alert"),
        ("Phone + RTSP", "35-min stress test without errors"),
    ]
):
    info_card(s, X0 + i * 3.92, 3.32, 3.72, 1.37, t, b, head_color=CYAN if i < 2 else TEXT)
roles = "PM · Nurdaulet    ML · Daniyar    Backend & cameras · Aron    App, bot, integration · Aldiyar    QA · Dimash"
text(s, X0, 4.95, W0, 0.3, roles, 13, MUTED)
text(s, X0, 5.35, W0, 0.3, [[("Code: ", {"color": TEXT, "bold": True}), GITHUB_URL]], 13, MUTED)
text(
    s, X0, 5.8, W0, 0.5,
    [[("Thank you. ", {"color": TEXT}), ("Questions?", {"color": CYAN})]],
    30, TEXT, HEAD, bold=True,
)

assert len(prs.slides) == len(NOTES), (len(prs.slides), len(NOTES))
prs.save(OUT)
print("saved", OUT)
