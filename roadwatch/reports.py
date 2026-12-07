"""Local hazard report details and printable incident reports."""
from html import escape
from io import BytesIO
from math import isfinite
from typing import Literal

from PIL import Image as PillowImage
from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


class HazardReport(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(default="", max_length=240)
    address: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=4000)
    severity: Literal["low", "medium", "high"] = "medium"


def _number(value, format_spec):
    if isinstance(value, (int, float)) and isfinite(value):
        return format(value, format_spec)
    return "Unavailable"


def _utc_label(value):
    if not value:
        return "Unavailable"
    return value.replace("T", " ").removesuffix("+00:00").removesuffix("Z") + " UTC"


def _report_details(hazard):
    original = hazard.get("class_name") or hazard.get("hazard_type")
    hazard_type = hazard.get("hazard_category")
    if not hazard_type or hazard_type == "Other":
        hazard_type = original or "Road hazard"
    title = hazard.get("title") or hazard_type
    source = {"camera": "Live camera", "stream": "Live stream", "file": "Video file", "dataset": "Dataset recording",
              "replay_detection": "Detection replay", "manual": "Manual observation",
              "upload_photo": "Uploaded photo", "upload_video": "Uploaded video"}.get(hazard.get("source_type"), "Saved detection")
    latitude = _number(hazard.get("latitude"), ".6f")
    longitude = _number(hazard.get("longitude"), ".6f")
    coordinates = f"{latitude}, {longitude}" if "Unavailable" not in (latitude, longitude) else "Unavailable"
    location_basis = hazard.get("location_note")
    if not location_basis:
        location_basis = (hazard.get("projection_reason") if coordinates == "Unavailable"
                          else "Estimated from camera calibration and synchronized GPS.")
    time_s = _number(hazard.get("first_video_time_s", hazard.get("first_seen_s")), ".2f")
    distance = _number(hazard.get("distance_m"), ".1f")
    if distance != "Unavailable":
        distance += " m (provisional)" if hazard.get("provisional", True) else " m (estimated)"
    weather = hazard.get("weather")
    weather_label = "Unavailable"
    if weather:
        weather_label = weather["condition"]
        if weather["temperature_c"] is not None:
            weather_label += f" / {weather['temperature_c']:g} °C"
        weather_label += f" ({_utc_label(weather['time_utc'])}, {weather['source']} estimate)"
    detected_at = _utc_label(hazard.get("detected_at") or hazard.get("created_at"))
    time_basis = hazard.get("detection_time_basis")
    if detected_at != "Unavailable" and time_basis in ("recording", "logged"):
        detected_at += " (recording time)" if time_basis == "recording" else " (first logged)"
    rows = [
        ("Hazard ID", hazard["id"]),
        ("Hazard type", hazard_type),
        ("Source", source),
        ("Recording", hazard.get("recording_id") or "Unavailable"),
        ("Detection time", detected_at),
        ("First seen in footage", time_s + " s" if time_s != "Unavailable" else time_s),
        ("GPS coordinates", coordinates),
        ("Reported GPS accuracy (m)", _number(hazard.get("gps_accuracy_m"), ".1f")),
        ("Weather", weather_label),
        ("Estimated distance", distance),
        ("Model confidence", _number(hazard.get("confidence"), ".0%")),
        ("Priority", str(hazard.get("severity", "medium")).capitalize()),
        ("Status", str(hazard.get("status", "open")).capitalize()),
    ]
    return title, rows, location_basis


def incident_report_html(hazard, evidence):
    title, rows, location_basis = _report_details(hazard)
    details = "".join(f"<div><dt>{label}</dt><dd>{escape(str(value))}</dd></div>" for label, value in rows)
    photos = []
    for number, frame in enumerate(evidence, 1):
        caption = f"Evidence {number}"
        if frame.get("frame_index") is not None:
            caption += f" · Frame {frame['frame_index']}"
        if frame.get("time_s") is not None:
            caption += f" · {frame['time_s']:.2f} s"
        photos.append(f'<figure><img src="/api/evidence/{frame["id"]}.jpg" alt="Hazard evidence {number}">'
                      f"<figcaption>{escape(caption)}</figcaption></figure>")
    photos_html = "".join(photos) or "<p>No evidence frames saved for this hazard.</p>"
    report_status = "Local hazard report" if hazard.get("reported_at") else "Detection record"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Incident report · {escape(str(title))}</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #eff4f4; color: #162c35; font: 15px/1.5 system-ui, sans-serif; }}
main {{ width: min(900px, calc(100% - 32px)); margin: 24px auto; padding: clamp(20px, 5vw, 44px);
       background: white; border-top: 5px solid #167366; overflow-wrap: anywhere; }}
header {{ display: flex; justify-content: space-between; flex-wrap: wrap; gap: 12px; align-items: start; }}
header p {{ color: #29685f; font-weight: 650; margin: 0; }}
h1 {{ margin: 0; font-size: 1.9rem; line-height: 1.2; }}
h2 {{ margin: 1.4em 0 .45em; font-size: 1.15rem; }}
dl, .photos {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 245px), 1fr)); gap: 12px 24px; }}
dl {{ background: #f2f7f6; padding: 16px; }}
dt, figcaption {{ font-size: .85em; color: #426166; }}
dd, figure {{ margin: 0; }}
figure {{ break-inside: avoid; }}
img {{ display: block; width: 100%; height: auto; border-radius: 4px; }}
figcaption {{ margin-top: .35em; }}
.notes {{ white-space: pre-wrap; }}
button {{ font: inherit; padding: .45em .85em; background: #166457; color: white;
          border: 0; border-radius: 4px; cursor: pointer; }}
@media print {{
  body {{ background: white; }}
  main {{ width: 100%; margin: 0; padding: 0; }}
  button {{ display: none; }}
  h2 {{ break-after: avoid; }}
}}
</style></head><body><main>
<header><div><p>RoadWatch · {report_status}</p><h1>Incident report</h1></div>
<button type="button" onclick="window.print()">Print / save as PDF</button></header>
<h2>{escape(str(title))}</h2><dl>{details}</dl>
<p>{escape(str(location_basis or 'Location details unavailable.'))}</p>
<h2>Observation details</h2>
<p class="notes">{escape(str(hazard.get('address') or 'Street or landmark unavailable.'))}</p>
<p class="notes">{escape(str(hazard.get('notes') or 'No observation notes added.'))}</p>
<h2>Evidence ({len(photos)})</h2><div class="photos">{photos_html}</div>
</main></body></html>"""


def incident_report_pdf(hazard, frames):
    title, details, location_basis = _report_details(hazard)
    dark = colors.HexColor("#162c35")
    teal = colors.HexColor("#166457")
    muted = colors.HexColor("#426166")
    styles = {
        "brand": ParagraphStyle("Brand", fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=teal),
        "title": ParagraphStyle("Title", fontName="Helvetica-Bold", fontSize=26, leading=30, textColor=dark, spaceAfter=8),
        "subject": ParagraphStyle("Subject", fontSize=13, leading=17, textColor=dark, spaceAfter=12),
        "heading": ParagraphStyle("Section", fontName="Helvetica-Bold", fontSize=11, leading=15,
                                  textColor=teal, spaceBefore=10, spaceAfter=5, keepWithNext=True),
        "body": ParagraphStyle("Body", fontSize=10, leading=14, textColor=dark, spaceAfter=6),
        "cell": ParagraphStyle("Detail", fontSize=9, leading=12, textColor=dark),
        "caption": ParagraphStyle("Caption", fontSize=9, leading=13, textColor=muted, spaceBefore=3),
    }

    def markup(value):
        lines = str(value).splitlines()
        return "<br/>".join(escape("".join(c for c in line if c >= " " or c == "\t")) for line in lines)

    def paragraph(value, style="body"):
        return Paragraph(markup(value), styles[style])

    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=letter, topMargin=44, bottomMargin=42,
                            leftMargin=46, rightMargin=46, title="RoadWatch Incident Report", author="RoadWatch")
    cells = [Paragraph(f"<b>{label}</b><br/>{markup(value)}", styles["cell"]) for label, value in details]
    if len(cells) % 2:
        cells.append("")
    rows = [cells[i:i + 2] for i in range(0, len(cells), 2)]
    table = Table(rows, colWidths=[(doc.width - 12) / 2] * 2, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f1f7f6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -2), 0.5, colors.white),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    content = [
        paragraph("ROADWATCH", "brand"), paragraph("Incident report", "title"), paragraph(title, "subject"), table,
        Spacer(1, 7), paragraph(location_basis or "Location details unavailable."),
        paragraph("Observation details", "heading"),
        paragraph(hazard.get("address") or "Street or landmark unavailable."),
        paragraph(hazard.get("notes") or "No observation notes added."),
    ]

    photos = []
    for frame in frames:
        if frame is None:
            continue
        jpeg, metadata = frame
        buffer = BytesIO()
        try:
            with PillowImage.open(BytesIO(jpeg)) as photo:
                photo.thumbnail((960, 720))
                photo.convert("RGB").save(buffer, format="JPEG", quality=85)
                width, height = photo.size
        except (OSError, ValueError, PillowImage.DecompressionBombError):
            continue
        buffer.seek(0)
        caption = f"Evidence {len(photos) + 1}"
        if metadata.get("frame_index") is not None:
            caption += f" / Frame {metadata['frame_index']}"
        if _number(metadata.get("time_s"), ".2f") != "Unavailable":
            caption += f" / {metadata['time_s']:.2f} s"
        photos.append((buffer, width, height, caption))
    content.append(paragraph(f"Evidence ({len(photos)})", "heading"))
    if photos:
        columns = 2 if len(photos) > 1 else 1
        cell_width = (doc.width - 12) / columns
        photo_cells = []
        for buffer, width, height, caption in photos:
            scale = min((cell_width - 12) / width, 180 / height)
            photo_cells.append([
                Image(buffer, width=width * scale, height=height * scale, hAlign="LEFT"),
                paragraph(caption, "caption"),
            ])
        photo_rows = [photo_cells[i:i + columns] for i in range(0, len(photo_cells), columns)]
        if len(photo_rows[-1]) < columns:
            photo_rows[-1].append("")
        gallery = Table(photo_rows, colWidths=[cell_width] * columns, hAlign="LEFT")
        gallery.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]))
        content.append(gallery)
    else:
        content.append(paragraph("No evidence frames available for this hazard."))

    def page_chrome(canvas, document):
        width, height = document.pagesize
        canvas.setFillColor(teal)
        canvas.rect(0, height - 5, width, 5, fill=1, stroke=0)
        canvas.setStrokeColor(colors.HexColor("#d5e3e0"))
        canvas.line(46, 34, width - 46, 34)
        canvas.setFillColor(muted)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(46, 22, "RoadWatch | Incident report")
        canvas.drawRightString(width - 46, 22, str(document.page))

    doc.build(content, onFirstPage=page_chrome, onLaterPages=page_chrome)
    return output.getvalue()
