"""Draws small PDFs for the tests."""

import io

from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas


def slides(*pages, title=None, footer=None, size=landscape(A4), encrypt=None):
    """Each page is (heading, [lines])."""
    file = io.BytesIO()
    canvas = Canvas(file, pagesize=size, encrypt=encrypt)
    if title:
        canvas.setTitle(title)
    for number, (heading, lines) in enumerate(pages, 1):
        canvas.setFont("Helvetica-Bold", 32)
        canvas.drawString(60, size[1] - 90, heading)
        canvas.setFont("Helvetica", 18)
        y = size[1] - 150
        for line in lines:
            canvas.drawString(60, y, line)
            y -= 34
        if footer:
            canvas.setFont("Helvetica", 10)
            canvas.drawString(60, 20, f"{footer} {number}")
        canvas.showPage()
    canvas.save()
    return file.getvalue()


def picture_only(pages=3):
    file = io.BytesIO()
    canvas = Canvas(file)
    for _ in range(pages):
        canvas.rect(50, 50, 300, 300, fill=1)
        canvas.showPage()
    canvas.save()
    return file.getvalue()
