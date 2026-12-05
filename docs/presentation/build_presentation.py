"""Презентация к защите Final project (стиль proposal из ../final_project).

uv run --no-project --with python-pptx python docs/presentation/build_presentation.py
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
OUT = HERE / "AI_Fight_Detection_Final.pptx"
GITHUB_URL = None  # ссылка на репозиторий — когда будет

BG_DARK, BG_NAVY = "0A0E1F", "0F1633"
TEXT, MUTED, FAINT = "E8ECFF", "9AA4CC", "6B7499"
CYAN, VIOLET, VIOLET_L, BLUE = "22D3EE", "8B5CF6", "A78BFA", "3B82F6"
HEAD, BODY, MONO = "Manrope", "Inter", "Courier New"
X0, W0 = 0.89, 11.55  # левое поле и ширина контента

prs = Presentation()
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
        f"AI Fight Detection · Final Project · {n:02d}",
        12,
        FAINT,
    )
    s.notes_slide.notes_text_frame.text = NOTES[n - 1]
    return s


# 1 — титул
s = new_slide("Final project", None, BG_DARK)
s.shapes.add_picture(
    str(HERE / "assets/hero.png"),
    Inches(7.81),
    Inches(1.32),
    Inches(4.86),
    Inches(4.86),
)
text(
    s,
    X0,
    1.53,
    7.15,
    1.95,
    [["AI Fight"], [("Detection", {"color": CYAN})]],
    68,
    TEXT,
    HEAD,
    bold=True,
    line=0.95,
)
text(
    s,
    X0,
    3.73,
    6.6,
    0.74,
    "Built, measured and demonstrated: from a phone camera to a Telegram alert.",
    19,
    MUTED,
)
for i, name in enumerate(
    [
        "Nurdaulet Tolendi",
        "Aldiyar Dinislam",
        "Daniyar Yessimov",
        "Aron Nurgaliyev",
        "Dimash Dikhambayev",
    ]
):
    pill(s, X0 + (i % 3) * 2.17, 4.73 + (i // 3) * 0.52, 2.1, name)

# 2 — проблема и итог
s = new_slide("Problem & results", "Promised in the proposal — delivered")
text(
    s,
    X0,
    2.35,
    W0,
    0.6,
    [
        [
            ("Problem: ", {"color": TEXT, "bold": True}),
            "cameras record, but nobody watches the live feed — fights are noticed late.",
        ]
    ],
    16,
    MUTED,
)
cw, gap = 2.16, 0.19
for i, (v, l) in enumerate(
    [
        ("0.88", "F1 on 400 unseen RWF-2000 videos"),
        ("0.91", "recall: 9 of 10 fights found"),
        ("2.8 s", "from fight start to alert (server side)"),
        ("43", "unit tests, all green"),
        ("5 / 5", "proposal goals done"),
    ]
):
    stat(s, X0 + i * (cw + gap), 3.1, cw, 1.75, v, l, CYAN if i != 4 else VIOLET_L)
pills(s, X0, 5.25, ["Model", "Backend", "Mobile app", "Telegram bot", "Live demo"])

# 3 — архитектура
s = new_slide("Architecture", "One pipeline from camera to decision")
y = 2.75
info_card(
    s,
    X0,
    y,
    2.55,
    1.95,
    "Phone",
    "Flutter app sends 2.5 s clips",
    kicker="01",
)
arrow(s, 3.5, y + 0.67)
info_card(
    s,
    3.95,
    y,
    2.75,
    1.95,
    "API + X3D-S",
    "GPU model: p ≥ 0.5 → incident",
    kicker="02",
)
arrow(s, 6.75, y + 0.67)
for i, (name, desc) in enumerate(
    [
        ("PostgreSQL", "history and status"),
        ("MinIO", "clip and key frame"),
        ("Telegram bot", "video + 2 buttons"),
    ]
):
    yy = y - 0.45 + i * 0.9
    card(s, 7.2, yy, 2.55, 0.75)
    text(s, 7.42, yy + 0.12, 2.2, 0.3, name, 15, TEXT, HEAD, bold=True)
    text(s, 7.42, yy + 0.42, 2.2, 0.3, desc, 12, MUTED)
arrow(s, 9.8, y + 1.12)
info_card(
    s, 10.25, y, 2.2, 1.95, "Human", "Confirm or False alarm", kicker="03"
)
text(
    s,
    X0,
    5.0,
    W0,
    0.35,
    [
        [
            ("↺  ", {"color": VIOLET_L, "bold": True}),
            "The app polls the incident history and shows every incident with its frame and status.",
        ]
    ],
    14,
    MUTED,
)
pills(
    s,
    X0,
    5.6,
    [
        "Docker Compose",
        "RTX 5060 Ti 16 GB",
        "API closed to the internet",
        "Tailscale for the demo",
    ],
)

# 4 — модель
s = new_slide("Model", "X3D-S sees motion, not a single photo", BG_DARK)
y = 2.75
card(s, X0, y, 5.6, 1.9)
text(s, X0 + 0.25, y + 0.22, 5.1, 0.3, "One model input", 18, TEXT, HEAD, bold=True)
for i in range(13):
    sq = s.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(X0 + 0.25 + i * 0.39),
        Inches(y + 0.72),
        Inches(0.31),
        Inches(0.42),
    )
    sq.adjustments[0] = 0.2
    _fill(sq, CYAN if i % 2 == 0 else BLUE, 55)
    _line(sq)
text(
    s,
    X0 + 0.25,
    y + 1.3,
    5.1,
    0.5,
    "13 frames · every 6th frame · ≈ 2.6 s · 182 × 182 px",
    13,
    MUTED,
)
arrow(s, 6.55, y + 0.75)
info_card(s, 7.0, y, 2.4, 1.9, "X3D-S", "3D CNN, Kinetics-400 pre-train, Apache 2.0")
arrow(s, 9.45, y + 0.75)
info_card(s, 9.9, y, 2.55, 1.9, "p(fight)", "one number, 0 … 1", head_color=CYAN)
stat(s, X0, 4.95, 3.7, 1.55, "31 ms", "per clip on the GPU (p95 34 ms)")
stat(s, X0 + 3.92, 4.95, 3.7, 1.55, "3 GFLOPs", "per clip — small and fast", VIOLET_L)
stat(
    s,
    X0 + 7.84,
    4.95,
    3.71,
    1.55,
    "1,900",
    "training videos: RWF-2000 + Surveillance",
)

# 5 — дообучение
s = new_slide(
    "Fine-tuning",
    [
        ("Fine-tuning lifted recall ", TEXT),
        ("0.73 → 0.91", CYAN),
    ],
)
cd = CategoryChartData()
cd.categories = ["Precision", "Recall", "F1"]
cd.add_series("Original checkpoint", (0.869, 0.730, 0.793))
cd.add_series("Fine-tuned (ours)", (0.854, 0.910, 0.881))
card(s, X0, 2.55, 6.9, 3.75)
gf = s.shapes.add_chart(
    XL_CHART_TYPE.COLUMN_CLUSTERED,
    Inches(X0 + 0.2),
    Inches(2.7),
    Inches(6.5),
    Inches(3.5),
    cd,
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
text(
    s,
    X0 + 0.25,
    6.4,
    6.5,
    0.25,
    "RWF-2000 validation, 400 videos, threshold 0.5, two clips in a row",
    11,
    FAINT,
)
info_card(
    s,
    8.0,
    2.55,
    4.44,
    1.85,
    "Training",
    "RWF-2000 train (1,600) + Surveillance (300); random scale, "
    "crop and flip; AdamW, OneCycle, seed 0. Validation videos never used for training.",
)
info_card(
    s,
    8.0,
    4.5,
    4.44,
    1.85,
    "Trade-off we accept",
    "Precision −0.015, recall +0.18. A false alarm costs "
    "one tap, a missed fight costs much more.",
    head_color=CYAN,
)

# 6 — backend
s = new_slide("Backend", "FastAPI turns clips into incidents", BG_DARK)
card(s, X0, 2.65, 5.2, 2.55)
text(s, X0 + 0.25, 2.88, 4.7, 0.3, "API", 18, TEXT, HEAD, bold=True)
text(
    s,
    X0 + 0.25,
    3.35,
    4.7,
    1.7,
    [
        [("POST ", {"color": CYAN, "bold": True}), ("/clips", {"color": TEXT})],
        [("GET  ", {"color": VIOLET_L, "bold": True}), ("/incidents", {"color": TEXT})],
        [
            ("GET  ", {"color": VIOLET_L, "bold": True}),
            ("/incidents/{id}/frame", {"color": TEXT}),
        ],
        [
            (
                "422 unreadable video · 413 over 50 MB",
                {"font": BODY, "size": 13, "color": MUTED},
            )
        ],
    ],
    16,
    TEXT,
    MONO,
    gap=8,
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
    text(
        s,
        gx + 0.25,
        yy,
        1.3,
        0.75,
        k,
        20,
        CYAN,
        HEAD,
        bold=True,
        anchor=MSO_ANCHOR.MIDDLE,
    )
    text(
        s,
        gx + 1.6,
        yy,
        1.45,
        0.75,
        t,
        15,
        TEXT,
        HEAD,
        bold=True,
        anchor=MSO_ANCHOR.MIDDLE,
    )
    text(s, gx + 3.05, yy, 2.9, 0.75, b, 12, MUTED, anchor=MSO_ANCHOR.MIDDLE)
text(
    s,
    X0,
    5.45,
    W0,
    0.35,
    [
        [
            ("Incident → ", {"color": TEXT, "bold": True}),
            "clip + key frame to MinIO, row to PostgreSQL, Telegram alert in the background.",
        ]
    ],
    14,
    MUTED,
)
pills(
    s,
    X0,
    5.95,
    [
        "FastAPI",
        "PostgreSQL 17",
        "MinIO",
        "docker compose up",
        "GPU in Docker",
        "43 tests",
    ],
)

# 7 — бот и приложение
s = new_slide(
    "Telegram bot & app", [("What the ", TEXT), ("person", CYAN), (" sees", TEXT)]
)
tx, ty = X0, 2.5
card(s, tx, ty, 4.12, 4.1, "22D3EE", 4, CYAN, 30)
text(s, tx + 0.25, ty + 0.22, 3.6, 0.27, "Fight Alert bot", 13, CYAN, bold=True)
text(s, tx + 0.25, ty + 0.55, 3.6, 0.32, "Fight detected", 18, TEXT, HEAD, bold=True)
s.shapes.add_picture(
    str(HERE / "assets/fight_frame.png"),
    Inches(tx + 0.26),
    Inches(ty + 0.98),
    Inches(3.6),
    Inches(1.5),
)
text(
    s,
    tx + 1.85,
    ty + 1.55,
    0.5,
    0.4,
    "▶",
    22,
    TEXT,
    align=PP_ALIGN.CENTER,
    anchor=MSO_ANCHOR.MIDDLE,
)
text(
    s,
    tx + 0.25,
    ty + 2.6,
    3.6,
    0.6,
    ["Camera: phone · Time: 14:32:07", "p = 0.97"],
    12,
    MUTED,
    line=1.1,
)
for i, (lab, c) in enumerate([("Confirm", BLUE), ("False alarm", "2A3150")]):
    b = card(
        s, tx + 0.25 + i * 1.87, ty + 3.35, 1.75, 0.51, c, None, c, None, radius=0.2
    )
    text(
        s,
        tx + 0.25 + i * 1.87,
        ty + 3.35,
        1.75,
        0.51,
        lab,
        14,
        "FFFFFF",
        bold=True,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
    )
mx = X0 + 4.4
info_card(
    s,
    mx,
    ty,
    3.3,
    1.95,
    "Video, not a frame",
    "One message: clip, camera, time, p and two buttons.",
)
info_card(
    s,
    mx,
    ty + 2.15,
    3.3,
    1.95,
    "One tap",
    "Status → confirmed / false alarm, buttons disappear. "
    "Long polling: no public address.",
)
px = mx + 3.55
card(s, px, ty, 3.6, 4.1)
text(s, px + 0.25, ty + 0.22, 3.1, 0.3, "Flutter app · History", 13, CYAN, bold=True)
for i, (st, c, p) in enumerate(
    [
        ("confirmed", CYAN, "0.97"),
        ("false alarm", FAINT, "0.62"),
        ("new", VIOLET_L, "0.99"),
    ]
):
    yy = ty + 0.65 + i * 1.1
    card(s, px + 0.2, yy, 3.2, 0.95, "FFFFFF", 5, "FFFFFF", 10)
    s.shapes.add_picture(
        str(HERE / "assets/fight_frame.png"),
        Inches(px + 0.32),
        Inches(yy + 0.12),
        Inches(1.2),
        Inches(0.71),
    )
    text(s, px + 1.65, yy + 0.14, 1.7, 0.3, f"phone · p {p}", 12, TEXT, bold=True)
    text(s, px + 1.65, yy + 0.5, 1.7, 0.3, st, 12, c, bold=True)

# 8 — E2E-метрики
s = new_slide("End-to-end evaluation", "The whole system, not only the model", BG_DARK)
text(
    s,
    X0,
    2.3,
    W0,
    0.6,
    "400 RWF-2000 validation videos → 2.5 s MP4 clips → real POST /clips with production "
    "settings (DB, storage and Telegram faked)",
    14,
    MUTED,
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
            s,
            cx,
            5.0 + r * 0.36,
            2.5 if c_ == 0 else 1.4,
            0.32,
            cell,
            13,
            FAINT if r == 0 else (TEXT if c_ == 0 or r == 1 else MUTED),
            bold=(r == 1 or c_ == 0) and r != 0,
            align=PP_ALIGN.LEFT if c_ == 0 else PP_ALIGN.RIGHT,
        )
info_card(
    s,
    8.75,
    4.85,
    3.69,
    1.7,
    "91 % on the first clip",
    "The delay is the clip length; the server adds ~0.1 s.",
    head_color=CYAN,
    body_size=13,
)

# 9 — демо
s = new_slide("Live demo", [("Phone → server at home → ", TEXT), ("Telegram", CYAN)])
cw = 2.05
for i, (t, b) in enumerate(
    [
        ("Film", "phone films a fight video on a screen"),
        ("Detect", "p ≥ 0.5 → incident"),
        ("Alert", "video in Telegram"),
        ("Confirm", "one tap changes status"),
        ("History", "incident in the app"),
    ]
):
    x = X0 + i * (cw + 0.325)
    info_card(
        s, x, 2.6, cw, 1.95, t, b, kicker=f"{i + 1:02d}", title_size=17, body_size=12
    )
    if i < 4:
        arrow(s, x + cw - 0.04, 3.38, 0.4, 0.4, size=18)
info_card(
    s,
    X0,
    4.85,
    5.6,
    1.45,
    "Live",
    "PC at home, phone on mobile internet through Tailscale — a private "
    "network: the API is closed to everyone else.",
    head_color=CYAN,
)
info_card(
    s,
    X0 + 5.95,
    4.85,
    5.6,
    1.45,
    "Backup",
    "If the PC is unreachable: a recording of the same scenario, made with this phone.",
    head_color=VIOLET_L,
)

# 10 — ограничения
s = new_slide("Limitations & future work", "What we know is not solved yet", BG_DARK)
lim = [
    ("Optimistic numbers", "validation also chose the epoch; no separate test set"),
    ("False alarms", "≈ 1 in 7: hugs, sports, crowds, camera motion"),
    ("Domain shift", "trained on CCTV; hand-held phone and low light are harder"),
    ("One home server", "no authentication, Android only; 2.6 s of video per decision"),
]
fut = [
    "“False alarm” answers → hard negatives for retraining",
    "Own test set recorded with phones and IP cameras",
    "RTSP cameras, several users, authentication",
    "Cloud GPU or edge device instead of a home PC",
]
for i, (t, b) in enumerate(lim):
    x, y = X0 + (i % 2) * 3.62, 2.55 + (i // 2) * 2.0
    info_card(s, x, y, 3.42, 1.8, t, b, title_size=17)
fx = X0 + 7.3
card(s, fx, 2.55, 4.25, 3.8, VIOLET, 14, VIOLET_L, 40)
text(s, fx + 0.25, 2.8, 3.8, 0.35, "Next steps", 18, TEXT, HEAD, bold=True)
text(
    s,
    fx + 0.25,
    3.3,
    3.8,
    2.9,
    [[("→  ", {"color": CYAN, "bold": True}), f] for f in fut],
    14,
    TEXT,
    gap=10,
)

# 11 — итог
s = new_slide("Conclusion", None)
text(
    s,
    X0,
    1.41,
    10.73,
    0.99,
    [
        [
            ("Detect. ", {"color": CYAN}),
            ("Alert. ", {"color": VIOLET_L}),
            ("Confirm.", {"color": TEXT}),
        ]
    ],
    60,
    TEXT,
    HEAD,
    bold=True,
)
text(
    s,
    X0,
    2.65,
    10.5,
    0.37,
    "A working pipeline from a phone camera to a human decision.",
    18,
    MUTED,
)
for i, (t, b) in enumerate(
    [
        ("F1 0.88", "91 % of fights found on unseen videos"),
        ("≈ 3 s", "from fight start to alert"),
        ("Human decides", "one tap: confirm or false alarm"),
    ]
):
    info_card(
        s, X0 + i * 3.92, 3.32, 3.72, 1.37, t, b, head_color=CYAN if i < 2 else TEXT
    )
roles = "PM · Nurdaulet    ML · Daniyar    Backend · Aron    App, bot, integration · Aldiyar    QA · Dimash"
text(s, X0, 4.95, W0, 0.3, roles, 13, MUTED)
y_thanks = 5.55
if GITHUB_URL:
    text(
        s,
        X0,
        5.35,
        W0,
        0.3,
        [[("Code: ", {"color": TEXT, "bold": True}), GITHUB_URL]],
        13,
        MUTED,
    )
    y_thanks = 5.8
text(
    s,
    X0,
    y_thanks,
    W0,
    0.5,
    [[("Thank you. ", {"color": TEXT}), ("Questions?", {"color": CYAN})]],
    30,
    TEXT,
    HEAD,
    bold=True,
)

assert len(prs.slides) == len(NOTES), (len(prs.slides), len(NOTES))
prs.save(OUT)
print("saved", OUT)
