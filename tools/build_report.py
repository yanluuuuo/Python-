"""Render the editable submission Markdown to a readable, paginated PDF."""

import argparse
import re
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                               PageBreak, Image, Preformatted, Flowable)

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
FONT = Path("C:/Windows/Fonts")
pdfmetrics.registerFont(TTFont("CNBody", str(FONT / "simsun.ttc"), subfontIndex=0))
pdfmetrics.registerFont(TTFont("CNHead", str(FONT / "simhei.ttf")))
WIDTH = A4[0] - 100
body = ParagraphStyle("body", fontName="CNBody", fontSize=10.5, leading=17.5,
                      textColor=colors.HexColor("#24312d"), spaceAfter=9, wordWrap="CJK")
title = ParagraphStyle("title", parent=body, fontName="CNHead", fontSize=21, leading=30,
                       textColor=colors.black, spaceAfter=18)
h2 = ParagraphStyle("h2", parent=body, fontName="CNHead", fontSize=16, leading=23,
                    textColor=colors.black, spaceBefore=9, spaceAfter=14, keepWithNext=True)
h3 = ParagraphStyle("h3", parent=body, fontName="CNHead", fontSize=13, leading=20,
                    textColor=colors.black, spaceBefore=5, spaceAfter=12, keepWithNext=True)
cell = ParagraphStyle("cell", parent=body, fontSize=9.3, leading=14, spaceAfter=0)
caption = ParagraphStyle("caption", parent=body, fontSize=9, leading=14,
                         alignment=TA_CENTER, textColor=colors.HexColor("#6c7770"), spaceAfter=12)
code = ParagraphStyle("code", fontName="Courier", fontSize=8.6, leading=14, spaceAfter=12)


def rich(text):
    result = escape(text)
    result = re.sub(r"\*\*(.+?)\*\*", r'<font name="CNHead">\1</font>', result)
    result = re.sub(r"https?://[^\s，。；）]+", lambda m: f'<link href="{m.group(0)}">{m.group(0)}</link>', result)
    return result


def para(text, style=body):
    return Paragraph(rich(text), style)


class Diagram(Flowable):
    def __init__(self, labels):
        super().__init__()
        self.labels = labels
        self.width, self.height = WIDTH, 78

    def draw(self):
        c = self.canv
        count, gap = len(self.labels), 13
        box = (self.width - gap * (count - 1)) / count
        for i, label in enumerate(self.labels):
            x = i * (box + gap)
            c.setFillColor(colors.HexColor("#f2f6ee"))
            c.setStrokeColor(colors.HexColor("#c9d4c5"))
            c.roundRect(x, 20, box, 46, 5, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#2c493c"))
            c.setFont("CNHead", 9)
            lines = label.split("\n")
            for n, text in enumerate(lines):
                c.drawCentredString(x + box / 2, 46 - n * 13, text)
            if i < count-1:
                c.setStrokeColor(colors.HexColor("#83947c"))
                c.line(x+box+2,42,x+box+gap-2,42)
                c.line(x+box+gap-5,45,x+box+gap-2,42)
                c.line(x+box+gap-5,39,x+box+gap-2,42)


def table(rows):
    count = len(rows[0])
    if count == 2:
        widths = [260, WIDTH - 260] if rows[0][0] == "API" else [125, WIDTH - 125]
    elif count == 3:
        if rows[0][0] == "视频":
            widths = [132, 95, WIDTH-227]
        elif rows[0][1] in ("分值", "用例数"):
            widths = [143, 38, WIDTH-181]
        elif rows[0][0] in ("工作内容", "工作"):
            widths = [150, 70, WIDTH-220]
        else:
            widths = [110, 180, WIDTH-290]
    elif count == 4:
        if rows[0][0] == "姓名":
            widths = [51, 62, 83, WIDTH-196]
        elif rows[0][0] == "验证样例":
            widths = [190] + [(WIDTH-190)/3] * 3
        else:
            widths = [98, 47, WIDTH-210, 65]
    elif count == 5:
        widths = [70, 80, 110, 65, WIDTH-325]
    else:
        widths = [WIDTH / count] * count
    cells = [[para(v, cell) for v in row] for row in rows]
    obj = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    rules = [("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e7ede3")),
             ("GRID", (0,0), (-1,-1), .5, colors.HexColor("#d9d9d9")),
             ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
             ("LEFTPADDING", (0,0), (-1,-1), 8), ("RIGHTPADDING", (0,0), (-1,-1), 8),
             ("TOPPADDING", (0,0), (-1,-1), 7), ("BOTTOMPADDING", (0,0), (-1,-1), 7)]
    obj.setStyle(TableStyle(rules))
    return obj


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("CNBody", 8)
    canvas.setFillColor(colors.HexColor("#798278"))
    canvas.drawString(50, A4[1]-30, "FitMirror 深蹲姿态训练助手  不报错队")
    canvas.drawRightString(A4[0]-50, 28, f"{doc.page}")
    canvas.restoreState()


def main():
    parser = argparse.ArgumentParser(description="Render the editable submission report to PDF.")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "FitMirror深蹲姿态训练助手_不报错队.pdf")
    args = parser.parse_args()
    source = (DOCS / "提交文档.md").read_text(encoding="utf-8").splitlines()
    story, index = [], 0
    while index < len(source):
        line = source[index].strip()
        index += 1
        if not line:
            continue
        if line == "<!-- pagebreak -->":
            story.append(PageBreak())
        elif line.startswith("### "):
            story.append(para(line[4:], h3))
        elif line.startswith("## "):
            story.append(para(line[3:], h2))
        elif line.startswith("# "):
            story.append(para(line[2:], title))
        elif line.startswith("|"):
            rows = []
            while True:
                if not re.match(r"^\|[\s:|\-]+\|$", line):
                    rows.append([v.strip() for v in line.strip("|").split("|")])
                if index >= len(source) or not source[index].strip().startswith("|"):
                    break
                line = source[index].strip()
                index += 1
            story.extend([table(rows), Spacer(1, 12)])
        elif line.startswith("!["):
            match = re.match(r"!\[(.*?)\]\((.*?)\)", line)
            path = DOCS / match.group(2)
            image = Image(str(path))
            maximum_height = 210 if path.name == "summary.jpg" else 180
            factor = min(WIDTH / image.imageWidth, maximum_height / image.imageHeight)
            image.drawWidth, image.drawHeight = image.imageWidth * factor, image.imageHeight * factor
            story.extend([image, Spacer(1, 7)])
        elif line.startswith("图 "):
            story.append(para(line, caption))
        elif line == "[ARCHITECTURE]":
            story.append(Diagram(["浏览器\n采集与显示", "Flask\n会话接口", "MediaPipe\n姿态关键点", "Python\n角度与计数", "SQLite\n指标与导出"]))
        elif line == "[STATE_MACHINE]":
            story.append(Diagram(["等待站位\n站立确认", "站立准备\n膝角 ≥160°", "下降\n膝角 ＜145°", "底部 可选\n达到深度", "起身\n站稳后计数"]))
        elif line.startswith("```"):
            lines = []
            while index < len(source) and not source[index].startswith("```"):
                lines.append(source[index]); index += 1
            index += 1
            story.append(Preformatted("\n".join(lines), code))
        else:
            story.append(para(line))
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(output), pagesize=A4, rightMargin=50, leftMargin=50,
                            topMargin=52, bottomMargin=47, title="FitMirror深蹲姿态训练助手_不报错队",
                            author="张闻轩 2412097", subject="Python 综合课程设计应用型项目 v0.3")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print(output)


if __name__ == "__main__":
    main()
