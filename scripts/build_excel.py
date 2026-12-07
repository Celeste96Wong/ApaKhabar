"""把每周新闻档案生成 A4 Excel：exports/ApaKhabar-YYYY-Www.xlsx

A4 直向、适应页宽、每页重复表头、按日期分组（周一到周日）。
只重建本周和缺少文件的周，旧周不会被改动。
"""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.worksheet.page import PageMargins

ROOT = Path(__file__).resolve().parent.parent
NEWS, OUT = ROOT / "data/news", ROOT / "exports"
MYT = timezone(timedelta(hours=8))
WD = "一二三四五六日"
PINK, ROSE, CREAM = "F4A7B9", "E75480", "FBF3E4"
thin = Side(style="thin", color="E8B4BC")


def build(week):
    d = json.loads((NEWS / f"{week}.json").read_text(encoding="utf-8"))
    wb = Workbook(); ws = wb.active; ws.title = week
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.6, bottom=0.6)
    ws.print_title_rows = "3:3"
    ws.oddFooter.center.text = "ApaKhabar Lah · 第 &P / &N 页"

    for col, w in zip("ABCDE", [11, 12, 34, 58, 16]):
        ws.column_dimensions[col].width = w
    ws.merge_cells("A1:E1")
    ws["A1"] = f"ApaKhabar Lah · 一周大马要闻（{d['start']} 至 {d['end']}）"
    ws["A1"].font = Font(bold=True, size=14, color=ROSE)
    ws.merge_cells("A2:E2")
    ws["A2"] = f"共 {len(d['items'])} 条 · 摘要为各媒体原文简介，详情请点链接阅读"
    ws["A2"].font = Font(size=9, color="888888")
    for i, h in enumerate(["时间", "分类", "标题", "摘要", "媒体 / 链接"], 1):
        c = ws.cell(row=3, column=i, value=h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=ROSE)
        c.alignment = Alignment(vertical="center")

    r, day = 4, None
    for it in sorted(d["items"], key=lambda x: x["published"]):
        t = datetime.fromisoformat(it["published"]).astimezone(MYT)
        if t.date() != day:
            day = t.date()
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
            c = ws.cell(row=r, column=1, value=f"{day.isoformat()}（星期{WD[day.weekday()]}）")
            c.font, c.fill = Font(bold=True, color="5A2A35"), PatternFill("solid", fgColor=PINK)
            r += 1
        vals = [t.strftime("%H:%M"), it.get("topic", ""), it["title"], it.get("summary") or "（无简介）", it["source"]]
        for i, v in enumerate(vals, 1):
            c = ws.cell(row=r, column=i, value=v)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = Border(bottom=thin)
            c.font = Font(size=10, bold=(i == 3))
            if r % 2 == 0:
                c.fill = PatternFill("solid", fgColor=CREAM)
        ws.cell(row=r, column=5).hyperlink = it["link"]
        ws.cell(row=r, column=5).font = Font(size=10, color=ROSE, underline="single")
        lines = max(len(vals[2]) // 30, len(vals[3]) // 52, 1) + 1
        ws.row_dimensions[r].height = min(15 * lines, 140)
        r += 1
    ws.freeze_panes = "A4"
    OUT.mkdir(exist_ok=True)
    wb.save(OUT / f"ApaKhabar-{week}.xlsx")


def main():
    y, w, _ = datetime.now(MYT).isocalendar()
    current = f"{y}-W{w:02d}"
    for f in NEWS.glob("20*-W*.json"):
        if f.stem == current or not (OUT / f"ApaKhabar-{f.stem}.xlsx").exists():
            build(f.stem); print("生成", f.stem)


if __name__ == "__main__":
    main()
