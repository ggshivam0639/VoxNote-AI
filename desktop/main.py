"""VoxNote AI desktop client (prototype).

One window: record (mic + optional system audio), transcribe via the local
backend, read the transcript, generate minutes, export, and insert text into
the focused application.

shortcut: network calls run on the UI thread. They are localhost and fast,
but a cloud MoM call can block the window for a few seconds. Move Api calls
to a QThread once that becomes noticeable.
"""
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from api_client import Api, ApiError
from capture import Recorder, has_loopback
from injector import insert_text


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("VoxNote AI")
        self.resize(1100, 680)

        self.api = Api()
        self.current_id: str | None = None
        self.recording = False
        self.mic: Recorder | None = None
        self.system: Recorder | None = None
        self.meeting: dict | None = None

        self.poll = QTimer(self)
        self.poll.setInterval(1500)
        self.poll.timeout.connect(self.tick)

        central = QWidget()
        root = QVBoxLayout(central)

        controls = QHBoxLayout()
        self.record_button = QPushButton("● Record")
        self.record_button.setObjectName("record")
        self.record_button.setMinimumHeight(40)
        self.record_button.clicked.connect(self.toggle_record)
        self.consent_box = QCheckBox("Participants informed / consent given")
        self.system_box = QCheckBox("Capture system audio")
        self.system_box.setEnabled(has_loopback())
        self.language = QComboBox()
        for label, code in (("Hinglish", "hinglish"), ("English", "english"),
                            ("English (translate)", "translate")):
            self.language.addItem(label, code)
        self.language.setToolTip(
            "Hinglish = Hindi+English mixed, written in Latin script "
            "(mera naam shivam hai). English (translate) turns any language "
            "into English. Applied to new recordings, or use Re-transcribe "
            "to apply it to the selected meeting.")
        self.status = QLabel("Ready")
        controls.addWidget(self.record_button)
        controls.addWidget(self.consent_box)
        controls.addWidget(self.system_box)
        controls.addWidget(self.language)
        controls.addStretch()
        controls.addWidget(self.status)
        root.addLayout(controls)

        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search meetings and transcripts…")
        self.search.returnPressed.connect(self.refresh_list)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_list)
        search_row.addWidget(self.search)
        search_row.addWidget(refresh)
        root.addLayout(search_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self.on_select)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(False)
        splitter.addWidget(self.list)
        splitter.addWidget(self.text)
        splitter.setSizes([300, 800])
        root.addWidget(splitter)

        actions = QHBoxLayout()
        self.insert_button = QPushButton("Insert into active app")
        self.insert_button.clicked.connect(self.insert_into_app)
        self.copy_button = QPushButton("Copy transcript")
        self.copy_button.clicked.connect(self.copy_transcript)
        self.mom_button = QPushButton("Summary + minutes")
        self.mom_button.clicked.connect(self.generate_mom)
        self.reprocess_button = QPushButton("Re-transcribe")
        self.reprocess_button.setToolTip(
            "Re-run the transcript using the language selected above")
        self.reprocess_button.clicked.connect(self.reprocess)
        self.md_button = QPushButton("Export MD")
        self.md_button.clicked.connect(lambda: self.export("md"))
        self.docx_button = QPushButton("Export DOCX")
        self.docx_button.clicked.connect(lambda: self.export("docx"))
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(self.delete_meeting)
        for button in (self.insert_button, self.copy_button, self.mom_button,
                       self.reprocess_button, self.md_button, self.docx_button,
                       self.delete_button):
            actions.addWidget(button)
        actions.addStretch()
        root.addLayout(actions)

        self.setCentralWidget(central)
        self.refresh_list()
        self.update_buttons()

    # --- library ---------------------------------------------------------

    def refresh_list(self) -> None:
        try:
            meetings = self.api.meetings(self.search.text().strip())
        except ApiError as exc:
            self.set_status(f"Backend offline: {exc}")
            return
        self.list.clear()
        for meeting in meetings:
            item = QListWidgetItem(f"{meeting['title']}  ·  {meeting['status']}")
            item.setData(Qt.ItemDataRole.UserRole, meeting["id"])
            self.list.addItem(item)
            if meeting["id"] == self.current_id:
                self.list.setCurrentItem(item)
        self.set_status(f"{len(meetings)} meeting(s)")

    def on_select(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        self.current_id = current.data(Qt.ItemDataRole.UserRole)
        self.load_current()

    def load_current(self) -> None:
        if not self.current_id:
            return
        try:
            self.meeting = self.api.meeting(self.current_id)
        except ApiError as exc:
            self.set_status(str(exc))
            return
        self.render(self.meeting)
        self.update_buttons()

    def render(self, meeting: dict) -> None:
        lines = [meeting["title"], f"Status: {meeting['status']}"]
        if meeting.get("error"):
            lines.append(f"Error: {meeting['error']}")
        mom = meeting.get("mom")
        if mom:
            if mom.get("summary"):
                lines += ["", "SUMMARY", mom["summary"]]
            lines += ["", "MINUTES", mom.get("overview") or ""]
            for point in mom.get("discussion_points", []):
                lines.append(f"  [{point.get('timestamp_ref', '')}] {point.get('summary', '')}")
            if mom.get("decisions"):
                lines.append("")
                lines.append("Decisions:")
                for item in mom["decisions"]:
                    flag = " (review)" if item.get("needs_review") else ""
                    lines.append(f"  [{item.get('timestamp_ref', '')}] {item.get('decision', '')}{flag}")
            if mom.get("action_items"):
                lines.append("")
                lines.append("Action items:")
                for item in mom["action_items"]:
                    owner = item.get("owner") or "unassigned"
                    flag = " (review)" if item.get("needs_review") else ""
                    lines.append(f"  [{item.get('timestamp_ref', '')}] {item.get('task', '')} "
                                 f"— {owner}{flag}")
        lines += ["", "TRANSCRIPT"]
        for segment in meeting.get("segments", []):
            speaker = f"{segment.get('speaker')}: " if segment.get("speaker") else ""
            text = segment.get("edited_text") or segment.get("text", "")
            lines.append(f"[{clock(segment['start_sec'])}] {speaker}{text}")
        if not meeting.get("segments"):
            lines.append("(no transcript yet)")
        self.text.setPlainText("\n".join(lines))

    def update_buttons(self) -> None:
        has_segments = bool(self.meeting and self.meeting.get("segments"))
        busy = bool(self.meeting and self.meeting.get("status") == "processing")
        for button in (self.insert_button, self.copy_button,
                       self.md_button, self.docx_button):
            button.setEnabled(has_segments)
        self.mom_button.setEnabled(has_segments and not busy)
        self.reprocess_button.setEnabled(has_segments and not busy)
        self.delete_button.setEnabled(self.current_id is not None)
        self.record_button.setText("■ Stop" if self.recording else "● Record")
        self.record_button.setEnabled(not busy or self.recording)

    # --- recording -------------------------------------------------------

    def toggle_record(self) -> None:
        if self.recording:
            self.stop_recording()
        else:
            self.start_recording()

    def start_recording(self) -> None:
        if not self.consent_box.isChecked():
            QMessageBox.warning(self, "Consent required",
                                "Confirm that participants are informed before recording.")
            return
        if self.system_box.isChecked() and not has_loopback():
            self.system_box.setChecked(False)
            QMessageBox.information(self, "System audio unavailable",
                                    "No WASAPI loopback device found. Recording microphone only.")
        title = f"Meeting {datetime.now():%Y-%m-%d %H:%M}"
        try:
            self.current_id = self.api.create_meeting(
                title, consent=True, language=self.language.currentData())
        except ApiError as exc:
            QMessageBox.critical(self, "Backend error", str(exc))
            return

        folder = Path(tempfile.gettempdir()) / "voxnote" / self.current_id
        folder.mkdir(parents=True, exist_ok=True)
        self.mic = Recorder("mic", str(folder / "mic.wav"))
        self.mic.start()
        self.system = None
        if self.system_box.isChecked():
            try:
                self.system = Recorder("system", str(folder / "system.wav"))
                self.system.start()
            except Exception as exc:
                self.system = None
                self.set_status(f"System audio failed: {exc}")
        self.recording = True
        self.set_status("Recording…")
        self.update_buttons()

    def stop_recording(self) -> None:
        self.recording = False
        self.poll.stop()
        self.record_button.setEnabled(False)
        try:
            if self.mic:
                self.mic.stop()
                self.api.upload(self.current_id, self.mic.path, "mic")
            if self.system:
                self.system.stop()
                self.api.upload(self.current_id, self.system.path, "system")
            self.api.process(self.current_id)
            self.set_status("Transcribing…")
            self.poll.start()
        except ApiError as exc:
            QMessageBox.critical(self, "Upload failed", str(exc))
            self.set_status("Failed")
        finally:
            self.record_button.setEnabled(True)
            self.update_buttons()

    def tick(self) -> None:
        if not self.current_id:
            self.poll.stop()
            return
        try:
            meeting = self.api.meeting(self.current_id)
        except ApiError:
            return
        if meeting["status"] in ("completed", "failed"):
            self.poll.stop()
            self.meeting = meeting
            self.render(meeting)
            self.update_buttons()
            self.refresh_list()
            self.set_status(f"Done: {meeting['status']}")

    # --- actions ---------------------------------------------------------

    def plain_transcript(self) -> str:
        if not self.meeting:
            return ""
        return "\n".join(
            (segment.get("edited_text") or segment.get("text", ""))
            for segment in self.meeting.get("segments", []))

    def insert_into_app(self) -> None:
        text = self.plain_transcript()
        self.hide()
        QApplication.processEvents()
        insert_text(text)
        self.show()

    def copy_transcript(self) -> None:
        QApplication.clipboard().setText(self.plain_transcript())
        self.set_status("Transcript copied")

    def generate_mom(self) -> None:
        if not self.current_id:
            return
        self.set_status("Generating minutes…")
        try:
            self.api.mom(self.current_id)
        except ApiError as exc:
            QMessageBox.critical(self, "Minutes failed", str(exc))
        self.load_current()
        self.set_status("Minutes ready")

    def reprocess(self) -> None:
        if not self.current_id:
            return
        mode = self.language.currentData()
        try:
            self.api.process(self.current_id, language=mode)
        except ApiError as exc:
            QMessageBox.critical(self, "Re-transcribe failed", str(exc))
            return
        self.set_status(f"Re-transcribing ({mode})…")
        self.poll.start()
        self.update_buttons()

    def export(self, fmt: str) -> None:
        if not self.current_id:
            return
        try:
            payload, suggested = self.api.export(self.current_id, fmt)
        except ApiError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save export", suggested)
        if path:
            Path(path).write_bytes(payload)
            self.set_status(f"Saved {Path(path).name}")

    def delete_meeting(self) -> None:
        if not self.current_id:
            return
        confirm = QMessageBox.question(self, "Delete meeting",
                                       "Delete the meeting, transcript, minutes and audio?")
        if confirm != QMessageBox.StandardButton.Yes:
            return
        try:
            self.api.delete(self.current_id)
        except ApiError as exc:
            QMessageBox.critical(self, "Delete failed", str(exc))
            return
        self.current_id = None
        self.meeting = None
        self.text.clear()
        self.refresh_list()
        self.update_buttons()

    def set_status(self, message: str) -> None:
        self.status.setText(message)


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(
        """
        QPushButton#record { background: #b91c1c; color: white; font-weight: 600;
                             border-radius: 6px; padding: 6px 16px; }
        QPushButton:disabled { color: #9ca3af; }
        QTextBrowser { font-family: Consolas, monospace; font-size: 12px; }
        """
    )
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
