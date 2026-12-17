"""Aidat ve finans kayıtları için Türkçe karakter destekli PDF rapor üretimi (reportlab)."""
from datetime import datetime
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT_REGULAR = "TRSans"
FONT_BOLD = "TRSans-Bold"

_FONT_DIR = Path(__file__).resolve().parent / "static" / "fonts"
_REGULAR_CANDIDATES = [
    _FONT_DIR / "DejaVuSans.ttf",
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]
_BOLD_CANDIDATES = [
    _FONT_DIR / "DejaVuSans-Bold.ttf",
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]

NAVY = colors.HexColor("#1E293B")
NAVY_DARK = colors.HexColor("#0F172A")
EMERALD = colors.HexColor("#047857")
AMBER = colors.HexColor("#B45309")
RED = colors.HexColor("#B91C1C")
ROW_ALT = colors.HexColor("#F8FAFC")
BORDER = colors.HexColor("#E2E8F0")

STATUS_COLORS = {"Ödendi": EMERALD, "Bekliyor": AMBER, "Gecikmede": RED}


def _register_fonts():
    if FONT_REGULAR in pdfmetrics.getRegisteredFontNames():
        return
    regular = next((p for p in _REGULAR_CANDIDATES if p.exists()), None)
    bold = next((p for p in _BOLD_CANDIDATES if p.exists()), None) or regular
    if regular is None:
        raise RuntimeError("PDF için Türkçe karakter destekli TTF font bulunamadı (app/static/fonts).")
    pdfmetrics.registerFont(TTFont(FONT_REGULAR, str(regular)))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold)))


def _money(value) -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0.0
    formatted = f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted} TL"


def build_dues_pdf(
    dues_rows,
    totals,
    period_formatter,
    date_formatter,
    datetime_formatter,
    filter_summary: str = "",
) -> BytesIO:
    _register_fonts()
    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="Aidat ve Finans Raporu",
        author="Site Yönetim Sistemi",
    )

    title_style = ParagraphStyle("title", fontName=FONT_BOLD, fontSize=16, leading=20, textColor=NAVY_DARK)
    sub_style = ParagraphStyle("sub", fontName=FONT_REGULAR, fontSize=9, leading=12, textColor=colors.HexColor("#64748B"))
    cell = ParagraphStyle("cell", fontName=FONT_REGULAR, fontSize=8.5, leading=11)
    cell_bold = ParagraphStyle("cellb", parent=cell, fontName=FONT_BOLD)
    cell_right = ParagraphStyle("cellr", parent=cell_bold, alignment=TA_RIGHT)
    head = ParagraphStyle("head", fontName=FONT_BOLD, fontSize=8.5, leading=11, textColor=colors.white)
    head_right = ParagraphStyle("headr", parent=head, alignment=TA_RIGHT)

    story = [
        Paragraph("Aidat ve Finans Raporu", title_style),
        Paragraph(
            f"Site Yönetim Sistemi · Oluşturulma: {datetime.now().strftime('%d.%m.%Y %H:%M')} · "
            f"Listelenen kayıt: {len(dues_rows)}",
            sub_style,
        ),
    ]
    if filter_summary:
        story.append(Paragraph(f"Uygulanan Filtreler: {filter_summary}", sub_style))
    story.append(Spacer(1, 6 * mm))

    header = [
        Paragraph("Blok / Daire", head),
        Paragraph("Sakin", head),
        Paragraph("Dönem", head),
        Paragraph("Tutar", head_right),
        Paragraph("Son Ödeme", head),
        Paragraph("Durum", head),
        Paragraph("Ödeme Tarihi", head),
    ]
    data = [header]

    for d in dues_rows:
        status_style = ParagraphStyle(
            f"st_{d.id}", parent=cell_bold, textColor=STATUS_COLORS.get(d.status, NAVY)
        )
        period_text = period_formatter(d.period)
        if getattr(d, "is_one_time", False) and getattr(d, "description", None):
            period_text = f"{period_text} ({d.description})"
        data.append(
            [
                Paragraph(f"{d.block_name} · Daire {d.door_no}", cell_bold),
                Paragraph(d.resident_name or "Sakin atanmamış", cell),
                Paragraph(period_text, cell),
                Paragraph(_money(d.amount), cell_right),
                Paragraph(date_formatter(d.due_date), cell),
                Paragraph(d.status, status_style),
                Paragraph(datetime_formatter(d.paid_at) if d.paid_at else "—", cell),
            ]
        )

    if len(data) == 1:
        data.append([Paragraph("Kayıtlı aidat bulunmuyor.", cell), "", "", "", "", "", ""])

    col_widths = [42 * mm, 52 * mm, 30 * mm, 32 * mm, 30 * mm, 28 * mm, 39 * mm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style_cmds.append(("BACKGROUND", (0, i), (-1, i), ROW_ALT))
    table.setStyle(TableStyle(style_cmds))
    story.append(table)
    story.append(Spacer(1, 8 * mm))

    # Genel toplam özeti
    paid = float(totals.paid_sum or 0)
    pending = float(totals.pending_sum or 0)
    overdue = float(totals.overdue_sum or 0)
    grand = paid + pending + overdue

    sum_label = ParagraphStyle("sl", fontName=FONT_REGULAR, fontSize=9.5, leading=13)
    sum_value = ParagraphStyle("sv", fontName=FONT_BOLD, fontSize=9.5, leading=13, alignment=TA_RIGHT)
    summary = [
        [Paragraph("GENEL TOPLAM ÖZETİ", ParagraphStyle("sh", parent=head)), ""],
        [Paragraph("Tahsil Edilen (Ödendi)", sum_label), Paragraph(_money(paid), ParagraphStyle("p", parent=sum_value, textColor=EMERALD))],
        [Paragraph("Bekleyen", sum_label), Paragraph(_money(pending), ParagraphStyle("b", parent=sum_value, textColor=AMBER))],
        [Paragraph("Gecikmede", sum_label), Paragraph(_money(overdue), ParagraphStyle("g", parent=sum_value, textColor=RED))],
        [Paragraph("Ödenmeyen Toplam", sum_label), Paragraph(_money(pending + overdue), sum_value)],
        [Paragraph("<b>Genel Toplam (Tahakkuk)</b>", ParagraphStyle("gt", parent=sum_label, fontName=FONT_BOLD)), Paragraph(_money(grand), sum_value)],
    ]
    summary_table = Table(summary, colWidths=[70 * mm, 45 * mm], hAlign="RIGHT")
    summary_table.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (-1, 0)),
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F1F5F9")),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(summary_table)

    def _footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(FONT_REGULAR, 8)
        canvas.setFillColor(colors.HexColor("#94A3B8"))
        canvas.drawString(12 * mm, 8 * mm, "Site Yönetim Sistemi — Aidat ve Finans Raporu")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Sayfa {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    buffer.seek(0)
    return buffer
