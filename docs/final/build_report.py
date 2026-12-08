"""report.md -> report.docx (python-docx), поддержан только тот Markdown, что есть в report.md:
заголовки #/##/###, абзацы, **жирный**, `код`, списки - и 1., таблицы |…|, блок ```.

Запуск: uv run --no-project --with python-docx python docs/final/build_report.py
"""

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

HERE = Path(__file__).resolve().parent
INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def add_inline(par, text):
    for part in INLINE.split(text):
        if part.startswith("**") and part.endswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            par.add_run(part[1:-1]).font.name = "Courier New"
        elif part:
            par.add_run(part)


def add_table(doc, rows):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    header, body = cells[0], cells[2:]  # cells[1] — строка |---|
    table = doc.add_table(rows=1 + len(body), cols=len(header))
    table.style = "Table Grid"
    for i, row in enumerate([header] + body):
        for j, text in enumerate(row):
            par = table.cell(i, j).paragraphs[0]
            add_inline(par, text)
            for run in par.runs:
                run.font.size = Pt(10)
                run.bold = run.bold or i == 0
    doc.add_paragraph()


def build(md):
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    # стили заголовков шаблона — синий Calibri Light, у Title ещё синяя линия снизу; нужен обычный ч/б отчёт
    for name, size in [("Title", 18), ("Heading 1", 14), ("Heading 2", 12)]:
        st = doc.styles[name]
        st.font.name, st.font.size, st.font.bold = "Times New Roman", Pt(size), True
        st.font.color.rgb = RGBColor(0, 0, 0)
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            st.element.rPr.rFonts.attrib.pop(qn(attr), None)
        ppr = st.element.pPr
        if ppr is not None:
            for border in ppr.findall(qn("w:pBdr")):
                ppr.remove(border)
    props = doc.core_properties
    props.author = props.last_modified_by = "AI Fight Detection team"
    props.title = "AI Fight Detection: Final Defense Report"
    props.comments = props.subject = props.keywords = ""
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            end = lines.index("```", i + 1)
            par = doc.add_paragraph()
            run = par.add_run("\n".join(lines[i + 1 : end]))
            run.font.name, run.font.size = "Courier New", Pt(8)
            i = end + 1
            continue
        if line.startswith("|"):
            start = i
            while i < len(lines) and lines[i].startswith("|"):
                i += 1
            add_table(doc, lines[start:i])
            continue
        if line.startswith("# "):
            doc.add_heading(line[2:], level=0).alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif line.startswith("## "):
            doc.add_heading(line[3:], level=1)
        elif line.startswith("### "):
            doc.add_heading(line[4:], level=2)
        elif line.startswith("- "):
            add_inline(doc.add_paragraph(style="List Bullet"), line[2:])
        elif re.match(r"\d+\. ", line):
            add_inline(doc.add_paragraph(style="List Number"), line.split(" ", 1)[1])
        elif line.strip():
            add_inline(doc.add_paragraph(), line)
        i += 1
    return doc


if __name__ == "__main__":
    build((HERE / "report.md").read_text()).save(HERE / "AI_Fight_Detection_Final_Defense_Report.docx")
