"""ReportLab label PDF layout for claimed QATrace print jobs.

Layout follows the print_test_sumatra.py prototype: a 3x4 inch bordered label
centered on letter paper with header, serial block, metadata rows, a Code 128
barcode, a QR code, and a footer. QATrace labels have no part-number field, so
the serial number occupies the prominent field position.
"""

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import qrcode
from reportlab.graphics.barcode import code128
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

EASTERN_TIME_ZONE = ZoneInfo("America/New_York")

LABEL_WIDTH = 3 * inch
LABEL_HEIGHT = 4 * inch


def document_name(job_id: int) -> str:
    return f"QATrace-PrintJob-{job_id}"


def pdf_filename(job_id: int) -> str:
    return f"{document_name(job_id)}.pdf"


def _qr_image(data: str) -> BytesIO:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


def build_label_pdf(job: dict[str, Any], output_dir: Path) -> Path:
    """Validate a claimed job payload and write its deterministic PDF."""
    job_id = _required_int(job, "id")
    label = _required_mapping(job, "label")
    serial = _required_text(label, "serial_number")
    metadata = _required_mapping(label, "metadata")
    line = _required_text(metadata, "line")
    shift = _required_text(metadata, "shift")
    operator = _required_text(metadata, "operator_name")
    timestamp = _required_int(metadata, "timestamp")
    eastern = datetime.fromtimestamp(timestamp, UTC).astimezone(EASTERN_TIME_ZONE)

    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / pdf_filename(job_id)
    pdf = canvas.Canvas(str(output_path), pagesize=letter, pageCompression=0)
    pdf.setTitle(document_name(job_id))
    page_width, page_height = letter

    label_x = (page_width - LABEL_WIDTH) / 2
    label_y = (page_height - LABEL_HEIGHT) / 2
    pdf.setStrokeColor(colors.black)
    pdf.setLineWidth(1)
    pdf.rect(label_x, label_y, LABEL_WIDTH, LABEL_HEIGHT)

    left = label_x + 0.15 * inch
    right = label_x + LABEL_WIDTH - 0.15 * inch
    top = label_y + LABEL_HEIGHT

    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(left, top - 0.22 * inch, "QUALITY TRACEABILITY")
    pdf.setFont("Helvetica", 6)
    pdf.drawRightString(right, top - 0.22 * inch, "QATRACE LABEL")
    pdf.line(left, top - 0.32 * inch, right, top - 0.32 * inch)

    pdf.setFont("Helvetica", 6)
    pdf.drawString(left, top - 0.48 * inch, "SERIAL NUMBER")
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(left, top - 0.72 * inch, serial)

    pdf.setFont("Helvetica", 7)
    rows = (
        ("DATE", eastern.strftime("%m/%d/%Y %H:%M:%S %Z")),
        ("SHIFT", shift),
        ("LINE", line),
        ("OPERATOR", operator),
    )
    y = top - 0.94 * inch
    for name, value in rows:
        pdf.drawString(left, y, f"{name}: {value}")
        y -= 0.15 * inch

    barcode = code128.Code128(serial, barHeight=0.27 * inch, barWidth=0.65, humanReadable=False)
    barcode_x = left
    barcode_y = label_y + 0.20 * inch
    barcode.drawOn(pdf, barcode_x, barcode_y)
    pdf.setFont("Helvetica", 5.5)
    pdf.drawString(barcode_x, barcode_y - 0.08 * inch, serial)

    qr_size = 0.85 * inch
    qr_x = right - qr_size
    qr_y = label_y + 0.65 * inch
    pdf.drawImage(ImageReader(_qr_image(serial)), qr_x, qr_y, width=qr_size, height=qr_size)
    pdf.setFont("Helvetica", 5)
    pdf.drawCentredString(qr_x + qr_size / 2, qr_y - 0.10 * inch, "TRACEABILITY")

    pdf.drawString(left, label_y + 0.035 * inch, "JTEKT - QATRACE")
    pdf.drawRightString(right, label_y + 0.035 * inch, document_name(job_id))
    pdf.save()
    return output_path


def _required_mapping(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"Print job payload requires object field: {key}")
    return value


def _required_text(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"Print job payload requires non-empty string field: {key}")
    return value


def _required_int(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Print job payload requires integer field: {key}")
    return value
