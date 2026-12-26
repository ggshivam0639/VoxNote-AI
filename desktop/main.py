"""VoxNote AI desktop client (prototype).

One window: record (mic + optional system audio), transcribe via the local
backend, read the transcript, generate minutes, export, and insert text into
the focused application.
"""
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from api_client import Api, ApiError
from capture import Recorder, has_loopback
from injector import insert_text

POLL_INTERVAL_MS = 1500
POLL_TIMEOUT_SEC = 600
POLL_MAX_FAILURES = 5


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def should_allow_reprocess(meeting: dict | None) -> bool:
    """Allow re-transcribing completed meetings and retrying eligible failed ones."""
    if not meeting:
        return False
    status = meeting.get("status")
    if status == "processing":
        return False
    if meeting.get("segments"):
        return True
    return status == "failed"


def cleanup_temp_files(paths: list[str], folder: Path | None) -> None:
    """Remove uploaded temp WAV files and delete the session folder only if empty."""
    for path_str in paths:
        try:
            Path(path_str).unlink(missing_ok=True)
        except OSError:
            pass
    if folder is not None:
        try:
            folder.rmdir()
        except OSError:
            pass


class Worker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
        except ApiError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.succeeded.emit(result)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("VoxNote AI")
        self.resize(1100, 680)

        self.api = Api()
        self.current_id: str | None = None
        self.recording = False
        self.uploading = False
        self.mic: Recorder | None = None
        self.system: Recorder | None = None
        self._temp_folder: Path | None = None
        self.meeting: dict | None = None
        self._workers: set[Worker] = set()
        self._poll_started: float = 0.0
        self._poll_failures: int = 0
        self._poll_in_flight: bool = False

        self.poll = QTimer(self)
        self.poll.setInterval(POLL_INTERVAL_MS)
        self.poll.timeout.connect(self.tick)

        self.capture_watch = QTimer(self)
        self.capture_watch.setInterval(1000)
        self.capture_watch.timeout.connect(self._check_capture_errors)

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

    def _run_async(
        self,
        fn: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[str], None] | None = None,
    ) -> Worker:
        worker = Worker(fn, self)
        self._workers.add(worker)

        def _cleanup() -> None:
            self._workers.discard(worker)
            worker.deleteLater()

        worker.succeeded.connect(on_success)
        if on_error is not None:
            worker.failed.connect(on_error)
        else:
            worker.failed.connect(self.set_status)
        worker.finished.connect(_cleanup)
        worker.start()
        return worker

    def _start_polling(self) -> None:
        self._poll_started = time.monotonic()
        self._poll_failures = 0
        self.poll.start()

    # --- library ---------------------------------------------------------

    def refresh_list(self) -> None:
        query = self.search.text().strip()

        def _on_ok(meetings: list[dict]) -> None:
            self.list.blockSignals(True)
            self.list.clear()
            for meeting in meetings:
                item = QListWidgetItem(f"{meeting['title']}  ·  {meeting['status']}")
                item.setData(Qt.ItemDataRole.UserRole, meeting["id"])
                self.list.addItem(item)
                if meeting["id"] == self.current_id:
                    self.list.setCurrentItem(item)
            self.list.blockSignals(False)
            self.set_status(f"{len(meetings)} meeting(s)")

        self._run_async(
            lambda: self.api.meetings(query),
            _on_ok,
            lambda err: self.set_status(f"Backend offline: {err}"),
        )

    def on_select(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None or self.recording or self.uploading:
            return
        self.current_id = current.data(Qt.ItemDataRole.UserRole)
        self.load_current()

    def load_current(self) -> None:
        mid = self.current_id
        if not mid:
            return

        def _on_ok(meeting: dict) -> None:
            if self.current_id != mid:
                return
            self.meeting = meeting
            self.render(meeting)
            self.update_buttons()

        self._run_async(lambda: self.api.meeting(mid), _on_ok, self.set_status)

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
        busy = self.uploading or bool(self.meeting and self.meeting.get("status") == "processing")
        for button in (self.insert_button, self.copy_button,
                       self.md_button, self.docx_button):
            button.setEnabled(has_segments and not self.recording and not self.uploading)
        self.mom_button.setEnabled(has_segments and not busy and not self.recording)
        self.reprocess_button.setEnabled(
            should_allow_reprocess(self.meeting) and not self.recording and not self.uploading
        )
        self.delete_button.setEnabled(
            self.current_id is not None and not self.recording and not self.uploading
        )
        self.record_button.setText("■ Stop" if self.recording else "● Record")
        self.record_button.setEnabled(self.recording or (not busy and not self.uploading))

    # --- recording -------------------------------------------------------

    def toggle_record(self) -> None:
        if self.recording:
            self.stop_recording()
        else:
            self.start_recording()

    def _check_capture_errors(self) -> None:
        errors = []
        if self.mic and self.mic.error:
            errors.append(f"Mic: {self.mic.error}")
        if self.system and self.system.error:
            errors.append(f"System audio: {self.system.error}")
        if errors:
            self.set_status("Capture error — " + "; ".join(errors))

    def start_recording(self) -> None:
        if self.uploading:
            return
        if not self.consent_box.isChecked():
            QMessageBox.warning(self, "Consent required",
                                "Confirm that participants are informed before recording.")
            return
        if self.system_box.isChecked() and not has_loopback():
            self.system_box.setChecked(False)
            QMessageBox.information(self, "System audio unavailable",
                                    "No WASAPI loopback device found. Recording microphone only.")

        title = f"Meeting {datetime.now():%Y-%m-%d %H:%M}"
        lang = self.language.currentData()
        use_system = self.system_box.isChecked()
        self.record_button.setEnabled(False)
        self.set_status("Starting recording…")

        def _on_created(mid: str) -> None:
            folder = Path(tempfile.gettempdir()) / "voxnote" / mid
            try:
                folder.mkdir(parents=True, exist_ok=True)
                mic = Recorder("mic", str(folder / "mic.wav"))
                mic.start()
            except Exception as exc:
                self.mic = None
                self.system = None
                self.recording = False
                self._temp_folder = None
                # Clean up empty orphaned meeting created before mic failure.
                self._run_async(lambda: self.api.delete(mid), lambda _: None, lambda _: None)
                self.set_status("Microphone failed")
                self.update_buttons()
                QMessageBox.critical(self, "Recording failed",
                                     f"Could not start microphone recording:\n{exc}")
                return

            system = None
            sys_warning = None
            if use_system:
                try:
                    system = Recorder("system", str(folder / "system.wav"))
                    system.start()
                except Exception as exc:
                    system = None
                    sys_warning = f"System audio failed (mic only): {exc}"

            self.current_id = mid
            self.meeting = {"id": mid, "title": title, "status": "recording", "segments": []}
            self.mic = mic
            self.system = system
            self._temp_folder = folder
            self.recording = True
            self.capture_watch.start()
            self.set_status(sys_warning or "Recording…")
            self.update_buttons()

        def _on_create_err(err: str) -> None:
            self.set_status("Ready")
            self.update_buttons()
            QMessageBox.critical(self, "Backend error", err)

        self._run_async(
            lambda: self.api.create_meeting(title, consent=True, language=lang),
            _on_created,
            _on_create_err,
        )

    def stop_recording(self) -> None:
        self.recording = False
        self.poll.stop()
        self.capture_watch.stop()
        self.uploading = True
        self.update_buttons()
        self.set_status("Stopping & uploading…")

        mid = self.current_id
        mic, system = self.mic, self.system
        folder = self._temp_folder
        self.mic = None
        self.system = None
        self._temp_folder = None

        capture_errors: list[str] = []
        uploads: list[tuple[str, str]] = []
        if mic is not None:
            try:
                mic.stop()
            except Exception as exc:
                capture_errors.append(f"Mic stop error: {exc}")
            if mic.error:
                capture_errors.append(f"Mic capture error: {mic.error}")
            mic_path = Path(mic.path)
            if mic_path.is_file() and mic_path.stat().st_size > 0:
                uploads.append((str(mic_path), "mic"))
        if system is not None:
            try:
                system.stop()
            except Exception as exc:
                capture_errors.append(f"System stop error: {exc}")
            if system.error:
                capture_errors.append(f"System capture error: {system.error}")
            sys_path = Path(system.path)
            if sys_path.is_file() and sys_path.stat().st_size > 0:
                uploads.append((str(sys_path), "system"))

        if not mid or not uploads:
            self.uploading = False
            self.set_status("No audio captured")
            self.update_buttons()
            if capture_errors:
                QMessageBox.warning(self, "Recording issue", "\n".join(capture_errors))
            return

        if capture_errors:
            QMessageBox.warning(
                self,
                "Audio capture warning",
                "Recording ended with capture warnings:\n" + "\n".join(capture_errors),
            )

        def _upload_and_process() -> list[str]:
            uploaded_paths: list[str] = []
            for path, channel in uploads:
                self.api.upload(mid, path, channel)
                uploaded_paths.append(path)
            self.api.process(mid)
            return uploaded_paths

        def _on_ok(uploaded_paths: list[str]) -> None:
            cleanup_temp_files(uploaded_paths, folder)
            self.uploading = False
            self.meeting = {**(self.meeting or {"id": mid, "segments": []}), "status": "processing"}
            self.set_status("Transcribing…")
            self._start_polling()
            self.update_buttons()
            self.refresh_list()

        def _on_err(err: str) -> None:
            self.uploading = False
            self.meeting = {**(self.meeting or {"id": mid, "segments": []}), "status": "failed"}
            self.set_status("Upload failed")
            self.update_buttons()
            kept = f"\nTemp files kept at: {folder}" if folder else ""
            QMessageBox.critical(self, "Upload failed", f"{err}{kept}")

        self._run_async(_upload_and_process, _on_ok, _on_err)

    def tick(self) -> None:
        mid = self.current_id
        if not mid:
            self.poll.stop()
            return
        if time.monotonic() - self._poll_started > POLL_TIMEOUT_SEC:
            self.poll.stop()
            self.set_status("Transcription timed out. Click Refresh or Re-transcribe.")
            return
        if self._poll_in_flight:
            return
        self._poll_in_flight = True

        def _on_ok(meeting: dict) -> None:
            self._poll_in_flight = False
            self._poll_failures = 0
            if self.current_id != mid:
                return
            if meeting["status"] in ("completed", "failed"):
                self.poll.stop()
                self.meeting = meeting
                self.render(meeting)
                self.update_buttons()
                self.refresh_list()
                self.set_status(f"Done: {meeting['status']}")

        def _on_err(err: str) -> None:
            self._poll_in_flight = False
            self._poll_failures += 1
            if self._poll_failures >= POLL_MAX_FAILURES:
                self.poll.stop()
                self.set_status(f"Lost connection while polling: {err}")
            else:
                self.set_status(f"Polling retry ({self._poll_failures}/{POLL_MAX_FAILURES}): {err}")

        self._run_async(lambda: self.api.meeting(mid), _on_ok, _on_err)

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
        ok = insert_text(text)
        self.show()
        self.set_status("Text inserted" if ok else "Clipboard unavailable; copy manually")

    def copy_transcript(self) -> None:
        QApplication.clipboard().setText(self.plain_transcript())
        self.set_status("Transcript copied")

    def generate_mom(self) -> None:
        mid = self.current_id
        if not mid:
            return
        self.mom_button.setEnabled(False)
        self.set_status("Generating minutes…")

        def _on_ok(_mom: dict) -> None:
            self.load_current()
            self.set_status("Minutes ready")

        def _on_err(err: str) -> None:
            self.update_buttons()
            self.set_status("Minutes failed")
            QMessageBox.critical(self, "Minutes failed", err)

        self._run_async(lambda: self.api.mom(mid), _on_ok, _on_err)

    def reprocess(self) -> None:
        mid = self.current_id
        if not mid:
            return
        mode = self.language.currentData()
        self.reprocess_button.setEnabled(False)
        self.set_status(f"Re-transcribing ({mode})…")

        def _on_ok(_: Any) -> None:
            if self.meeting and self.current_id == mid:
                self.meeting["status"] = "processing"
            self._start_polling()
            self.update_buttons()

        def _on_err(err: str) -> None:
            self.update_buttons()
            self.set_status("Re-transcribe failed")
            QMessageBox.critical(self, "Re-transcribe failed", err)

        self._run_async(lambda: self.api.process(mid, language=mode), _on_ok, _on_err)

    def export(self, fmt: str) -> None:
        mid = self.current_id
        if not mid:
            return
        self.set_status(f"Exporting {fmt.upper()}…")

        def _on_ok(result: tuple[bytes, str]) -> None:
            payload, suggested = result
            path, _ = QFileDialog.getSaveFileName(self, "Save export", suggested)
            if path:
                Path(path).write_bytes(payload)
                self.set_status(f"Saved {Path(path).name}")
            else:
                self.set_status("Export cancelled")

        def _on_err(err: str) -> None:
            self.set_status("Export failed")
            QMessageBox.critical(self, "Export failed", err)

        self._run_async(lambda: self.api.export(mid, fmt), _on_ok, _on_err)

    def delete_meeting(self) -> None:
        mid = self.current_id
        if not mid:
            return
        confirm = QMessageBox.question(self, "Delete meeting",
                                       "Delete the meeting, transcript, minutes and audio?")
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.delete_button.setEnabled(False)

        def _on_ok(_: Any) -> None:
            self.poll.stop()
            self.current_id = None
            self.meeting = None
            self.text.clear()
            self.refresh_list()
            self.update_buttons()

        def _on_err(err: str) -> None:
            self.update_buttons()
            QMessageBox.critical(self, "Delete failed", err)

        self._run_async(lambda: self.api.delete(mid), _on_ok, _on_err)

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
