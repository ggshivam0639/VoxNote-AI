"""Markdown and DOCX export.

shortcut: no PDF. ReportLab cannot shape Devanagari; DOCX + Markdown cover the
deliverable, and the desktop can add Qt PDF export later if it is required.
"""
from datetime import datetime
from io import BytesIO

from docx import Document


def _meta(meeting: dict) -> str:
    return (f"Kind: {meeting.get('kind', 'meeting')}  \n"
            f"Created: {meeting.get('created_at', '')}  \n"
            f"Status: {meeting.get('status', '')}")


def to_markdown(meeting: dict, segments: list[dict], mom: dict | None) -> str:
    lines = [f"# {meeting.get('title', 'Untitled')}", "", _meta(meeting), ""]
    if mom:
        if mom.get("summary"):
            lines += ["## Summary", "", mom["summary"], ""]
        lines += ["## Overview", "", mom.get("overview") or "", ""]
        lines += ["## Discussion Points", ""]
        for point in mom.get("discussion_points", []):
            lines.append(f"- **{point.get('timestamp_ref', '')}** {point.get('summary', '')}")
        lines += ["", "## Decisions", ""]
        for item in mom.get("decisions", []):
            flag = " ⚠ review" if item.get("needs_review") else ""
            lines.append(f"- **{item.get('timestamp_ref', '')}** {item.get('decision', '')}{flag}")
            lines.append(f"  \n  > {item.get('evidence_text', '')}")
        lines += ["", "## Action Items", ""]
        for item in mom.get("action_items", []):
            owner = item.get("owner") or "unassigned"
            due = item.get("deadline") or "no deadline"
            flag = " ⚠ review" if item.get("needs_review") else ""
            lines.append(f"- **{item.get('timestamp_ref', '')}** {item.get('task', '')} "
                         f"({owner}, {due}){flag}")
        if mom.get("follow_ups"):
            lines += ["", "## Follow-ups", ""] + [f"- {f}" for f in mom["follow_ups"]]
    lines += ["", "## Transcript", ""]
    for seg in segments:
        speaker = f"{seg.get('speaker')}: " if seg.get("speaker") else ""
        text = seg.get("edited_text") or seg.get("text", "")
        lines.append(f"**[{_ts(seg['start_sec'])}]** {speaker}{text}")
    return "\n".join(lines)


def _ts(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def to_docx(meeting: dict, segments: list[dict], mom: dict | None) -> bytes:
    doc = Document()
    doc.add_heading(meeting.get("title", "Untitled"), level=1)
    doc.add_paragraph(f"Kind: {meeting.get('kind', '')} | Status: {meeting.get('status', '')}")
    doc.add_paragraph(f"Created: {meeting.get('created_at', '')}")

    if mom:
        if mom.get("summary"):
            doc.add_heading("Summary", level=2)
            doc.add_paragraph(mom["summary"])
        doc.add_heading("Overview", level=2)
        doc.add_paragraph(mom.get("overview") or "")
        doc.add_heading("Discussion Points", level=2)
        for point in mom.get("discussion_points", []):
            doc.add_paragraph(f"[{point.get('timestamp_ref', '')}] {point.get('summary', '')}",
                              style="List Bullet")
        doc.add_heading("Decisions", level=2)
        for item in mom.get("decisions", []):
            paragraph = doc.add_paragraph(style="List Bullet")
            paragraph.add_run(f"[{item.get('timestamp_ref', '')}] {item.get('decision', '')}")
            if item.get("needs_review"):
                paragraph.add_run("  (needs review)").italic = True
            paragraph.add_run(f"\n{item.get('evidence_text', '')}").italic = True
        doc.add_heading("Action Items", level=2)
        table = doc.add_table(rows=1, cols=4)
        table.style = "Light Grid Accent 1"
        for cell, label in zip(table.rows[0].cells, ("When", "Task", "Owner", "Deadline")):
            cell.text = label
        for item in mom.get("action_items", []):
            cells = table.add_row().cells
            cells[0].text = item.get("timestamp_ref", "")
            cells[1].text = item.get("task", "") + (" (needs review)" if item.get("needs_review") else "")
            cells[2].text = item.get("owner") or "unassigned"
            cells[3].text = item.get("deadline") or "none"
        if mom.get("follow_ups"):
            doc.add_heading("Follow-ups", level=2)
            for follow in mom["follow_ups"]:
                doc.add_paragraph(follow, style="List Bullet")

    doc.add_heading("Transcript", level=2)
    for seg in segments:
        speaker = f"{seg.get('speaker')}: " if seg.get("speaker") else ""
        text = seg.get("edited_text") or seg.get("text", "")
        doc.add_paragraph(f"[{_ts(seg['start_sec'])}] {speaker}{text}")

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def filename(meeting: dict, extension: str) -> str:
    safe = "".join(c for c in meeting.get("title", "meeting") if c.isalnum() or c in " -_").strip()
    return f"{(safe or 'meeting')[:60]}-{datetime.now():%Y%m%d}.{extension}"
