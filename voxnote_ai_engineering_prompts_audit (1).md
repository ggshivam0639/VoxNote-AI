# VoxNote AI — Technical Audit & Engineering Prompts (v2)

**Project:** VoxNote AI (Cross-Platform Voice Typing, Live Meeting Assistant & Integration Platform)  
**Target Dev Hardware:** Windows, AMD Ryzen 5 7520U (4C/8T, CPU-only), 16 GB RAM  
**Stack:** Python + FastAPI (Backend), PySide6 (Windows Desktop), Flutter + Dart (Android Mobile), Faster-Whisper (INT8), Silero VAD (ONNX), SQLite (WAL + FTS5)

---

## 1. Deep Technical Audit: Necessary Changes for Performance & Feasibility

The original project specification is grounded in realistic hardware constraints, but translating it into production code requires concrete concurrency boundaries, audio contracts, and MVP guardrails.

| Category | Change vs. Original MD | Why This Change Is Necessary |
| :--- | :--- | :--- |
| **Include** | **Central `ASRJobQueue` (Single-Worker Thread + Bounded Queue)** | Faster-Whisper is CPU-bound. Routing every ASR request through one `asyncio.Queue(maxsize=10)` backed by a single-worker `ThreadPoolExecutor` prevents FastAPI freezes, RAM spikes, and CPU thrashing—while exposing `queue_depth` and `asr_status` to detect lag during long meetings. |
| **Include** | **Explicit Audio Pipeline Contract (`16 kHz Mono`)** | Mobile records `.m4a` (AAC-LC) or streams PCM16, while Windows WASAPI captures 48 kHz stereo. Separating accepted input formats from the normalized `16 kHz Mono float32/PCM16` ASR format eliminates pipeline mismatches. |
| **Include** | **Dual-Channel Speaker Separation (Desktop) + Mono Fallback** | CPU-based `pyannote.audio` diarisation runs slower than real-time and consumes heavy RAM. Mapping **Left = Mic (`"You"`)** and **Right = WASAPI Loopback (`"Remote"`)** yields zero-ML speaker labels on Windows, with automatic fallback to mono (`"Speaker"`) if loopback is unavailable or disconnects. |
| **Include** | **Safe Clipboard-Swap Text Injection + `PyAudioWPatch`** | Standard PyAudio lacks reliable Windows WASAPI loopback; `PyAudioWPatch` solves this. Keystroke simulation (`pyautogui`) fails on Unicode/Hinglish; Clipboard Swap (`CF_UNICODETEXT` backup → `Ctrl+V` → sequence-checked restore) is instant and Unicode-safe without fragile OS hacks. |
| **Include** | **SQLite WAL Mode + Trigger-Synced FTS5 Search** | WAL enables concurrent reads/writes during live meetings. FTS5 triggers on `INSERT`, `UPDATE`, and `DELETE` (indexing `COALESCE(edited_text, raw_text)` and `Meeting.title`) deliver sub-millisecond search without PostgreSQL or Elasticsearch in MVP. |
| **Include** | **VAD Boundary Chunking (Silence-Triggered)** | Fixed time-slicing cuts words mid-syllable. Silero VAD (ONNX) flushes chunks after `600 ms` of trailing silence (with a `15 s` hard cap and `0.5 s` overlap deduplication). |
| **Exclude / Defer** | **Simultaneous Local LLM + Local Whisper** | Running a 7B+ local LLM alongside Faster-Whisper, PySide6, and Android Studio exhausts 16 GB RAM. Keep the abstract `LLMProvider` interface in MVP; default to a cloud OpenAI-compatible provider and mark `OllamaLocalProvider` as an optional toggle. |
| **Exclude / Defer** | **Native Zoom / Meet / Teams Bots & Arbitrary Plugin Code** | Third-party bots require commercial approvals and cloud media servers; arbitrary plugin code creates major security risks. MVP supports **manifest-validated predefined local handlers and webhooks only**, keeping extension interfaces clean for future SDKs. |
| **Exclude / Defer** | **Redundant Mobile Navigation (13 Drawer Items)** | Consolidating overlapping history/transcript/notes screens into **4 bottom tabs + 5 drawer items** eliminates state duplication while preserving identical backend features and terminology across Desktop and Mobile. |
| **Exclude / Defer** | **Multi-Device CRDT Sync & Resumable Chunked File Uploads** | Full offline merge logic and custom chunk-reassembly servers stall MVP delivery. FastAPI is the single source of truth; mobile uploads whole `.m4a` recordings (~28 MB/hr at 64 kbps) using a `client_idempotency_key` UUID to make retries duplicate-safe. |

---

## 2. Shared Contracts & Engineering Standards

All prompts below MUST conform to these shared rules so backend, desktop, and mobile integrate cleanly on the first pass.

### 2.1 Audio Contract
* **Accepted File Uploads:** `.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.webm` (max `200 MB`).
* **Mobile Capture Formats:**
  * Recorded meetings / voice notes (REST upload): **`16 kHz, Mono, AAC-LC (.m4a)`** at `64 kbps`.
  * Live dictation (WebSocket stream): **`16 kHz, Mono, PCM16 (little-endian)`** binary frames.
* **Desktop Capture Formats:**
  * Mic-only dictation: **`16 kHz, Mono, PCM16`**.
  * Dual-channel meeting (WAV / WS): **`Left = Mic ("You")`**, **`Right = WASAPI Loopback ("Remote")`**. If only one channel is active, treat as Mono (`"You"`).
* **Backend Normalized ASR Input:** All audio is normalized in-memory/temp via PyAV (`av`) to **`16 kHz, Mono, float32`** (range `[-1.0, 1.0]`) before Silero VAD and Faster-Whisper.
* **Corrupted / Empty Audio:** Reject 0-byte, unreadable, or < `0.2 s` audio with HTTP `422` (`AUDIO_INVALID`) or WS `error` frame—never pass empty arrays to Whisper.

### 2.2 Unified Processing States
Use this exact status enum across Database (`Meeting.status` / `Recording.status`), Backend API, Desktop, and Mobile:
`recording` → `pending_upload` (client local only) → `uploading` → `processing` → `completed` | `failed`

### 2.3 Standard API Error & Versioning Format
* Base path: `/api/v1/...`
* Every `4xx` / `5xx` error response MUST return:
  ```json
  {
    "error": {
      "code": "ASR_QUEUE_FULL",
      "message": "Transcription queue is at capacity. Retry shortly.",
      "details": {},
      "request_id": "uuid-v4"
    }
  }
  ```

### 2.4 Data Ownership, Lifecycle & Configuration
* **Single DB Writer:** Only the FastAPI backend reads/writes SQLite. Desktop and Mobile never access the SQLite file directly.
* **Migrations:** All schema changes after initial scaffold MUST use **Alembic** migrations—never manual `ALTER TABLE` edits.
* **Atomic Deletion:** Deleting a `Meeting` or `Recording` deletes associated DB rows (`ON DELETE CASCADE`), updates FTS5 via triggers, and removes the stored audio file from disk (logging a warning if already missing, never failing silently).
* **Central Config:** Load all runtime settings via `pydantic-settings` from `.env` (with `.env.example` committed): `ENV`, `HOST`, `PORT`, `LOCAL_SINGLE_USER_MODE`, `DATABASE_URL`, `STORAGE_DIR`, `ASR_MODEL_SIZE`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL`, `ALLOW_LOCAL_WEBHOOKS`.

### 2.5 Baseline Benchmarks & Testing Bar
* **Startup idle RAM (before ASR load):** `< 300 MB` | **Loaded Whisper `base` INT8 + Silero ONNX RAM:** `< 1.2 GB`
* **Target ASR Real-Time Factor (RTF) on Ryzen 5 7520U:** `<= 0.5x` (10 s audio transcribed in `<= 5 s`)
* **Required Tests:** `pytest` unit/integration suite covering DB triggers/FTS5, audio validation, ASR queue backpressure, MoM schema validation, and webhook signing.

---

## 3. Ready-to-Use Engineering Prompts

Execute these prompts in order. Do not advance to the next prompt until the stage checkpoint in Section 4 passes.

---

### Prompt 1: Project Structure, Database Layer & FastAPI Core

> Act as a Senior Python Backend Architect. Design and scaffold the monorepo and core FastAPI backend for **VoxNote AI** adhering strictly to the **Shared Contracts & Engineering Standards**.
>
> #### Hardware & Operational Constraints
> * Target dev/local host: Windows, AMD Ryzen 5 7520U (4C/8T, CPU-only), 16 GB RAM.
> * Idle memory `< 300 MB` before ASR model load. Clean path from SQLite (MVP) to PostgreSQL (future).
> * FastAPI is the **sole writer** to the database; all future schema edits use **Alembic**.
>
> #### 1. Monorepo Directory Structure
> Create a clean monorepo layout:
> * `/backend` (FastAPI, async SQLAlchemy 2.0, Alembic, Pydantic v2, pytest)
>   * `app/api/v1/` (`auth.py`, `dictation.py`, `meetings.py`, `transcripts.py`, `mom.py`, `dictionary.py`, `corrections.py`, `plugins.py`, `export.py`, and an **empty stub `ws.py`** registered in the main router — actual WebSocket transcription logic will be implemented in Prompt 2)
>   * `app/core/` (`config.py`, `security.py`, `errors.py`, `logging.py`)
>   * `app/db/` (`session.py`, `models.py`, `fts.py`)
>   * `app/services/` (`audio/`, `asr/`, `llm/`, `context/`, `export/`, `plugins/`)
>   * `app/schemas/` (strict Pydantic v2 DTOs)
>   * `alembic/` (configured for async SQLite)
>   * `tests/`
> * `/desktop` (PySide6 Windows client)
> * `/mobile` (Flutter Android client)
> * `/docs` (OpenAPI contracts, benchmark notes)
>
> #### 2. Database Design (SQLite WAL + FTS5)
> Implement async SQLAlchemy 2.0 models with UUID primary keys and UTC timestamps:
> * `User` (`id`, `email`, `display_name`, `password_hash`, `created_at`)
> * `Meeting` (`id`, `user_id`, `title`, `status` [`recording | uploading | processing | completed | failed`], `client_idempotency_key` [unique, nullable], `started_at`, `ended_at`, `created_at`, `updated_at`)
> * `Recording` (`id`, `meeting_id`, `source_type` [`mic | system | dual | upload`], `file_path`, `duration_sec`, `file_size_bytes`, `checksum_sha256`, `created_at`)
> * `TranscriptSegment` (`id`, `meeting_id`, `start_sec`, `end_sec`, `speaker_label`, `raw_text`, `edited_text`, `confidence`)
> * `MeetingSummary` (`id`, `meeting_id`, `overview`, `discussion_points_json`, `decisions_json`, `follow_ups_json`, `model_used`, `created_at`)
> * `ActionItem` (`id`, `meeting_id`, `task`, `owner`, `deadline`, `status`, `source_timestamp_sec`, `evidence_text`, `needs_review` [default `False`])
> * `DictionaryEntry` (`id`, `user_id`, `term`, `preferred_form`, `phonetic_hint`, `usage_count`, `last_used_at`)
> * `Correction` (`id`, `user_id`, `original_text`, `corrected_text`, `context_tag`, `frequency`, `is_approved` [default `False`])
> * `PluginConfig` (`id`, `plugin_id` [unique], `name`, `version`, `enabled`, `manifest_json`, `webhook_url`, `encrypted_secret`, `consecutive_failures` [default `0`])
> * `PluginDeliveryLog` (`id`, `plugin_id`, `event_id`, `event_type`, `status_code`, `attempt`, `success`, `error_message`, `created_at`)
> * `UserPreference` (`id`, `user_id`, `setting_key`, `setting_value`)
>
> **SQLite Pragmas & FTS5 Triggers (`app/db/fts.py`):**
> * On SQLite connection startup enforce: `PRAGMA journal_mode=WAL;`, `PRAGMA foreign_keys=ON;`, `PRAGMA synchronous=NORMAL;`.
> * Create two FTS5 virtual tables with full `AFTER INSERT`, `AFTER UPDATE`, and `AFTER DELETE` triggers:
>   1. `transcript_fts` indexing `COALESCE(edited_text, raw_text)` on `TranscriptSegment` (keeps search synced when users edit transcripts).
>   2. `meeting_fts` indexing `Meeting.title` (keeps search synced on rename/delete).
>
> #### 3. Core API, Error Standard & Security Guardrails
> * Implement global exception handlers returning the standard `{"error": {"code", "message", "details", "request_id"}}` format.
> * Implement JWT authentication plus `LOCAL_SINGLE_USER_MODE=true`:
>   * **Guardrail:** Refuse startup if `LOCAL_SINGLE_USER_MODE=true` and `HOST` is not loopback (`127.0.0.1` / `localhost`).
>   * Only bypasses JWT verification (injecting a seeded local user). **Must keep active:** file extension/size validation, UUID filename sanitization, Pydantic validation, and plugin permissions.
> * Implement upload validation (`.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.webm`, max `200 MB`, sanitized UUID filenames) and atomic file cleanup whenever a `Meeting` or `Recording` is deleted.
> * Add `/api/v1/health` reporting RAM (`psutil`), CPU load, DB connectivity, ASR model load state, and ASR queue depth (`0` placeholder until Prompt 2).
> * Never log raw transcript text, audio bytes, or secrets.
>
> #### Deliverable
> Output the directory tree, `requirements.txt`, `.env.example`, `app/core/config.py`, `app/core/errors.py`, `app/db/models.py`, `app/db/session.py`, `app/db/fts.py`, `app/api/v1/ws.py` (stub), `app/main.py`, and initial Alembic setup + smoke tests.

---

### Prompt 2: Audio Pipeline, Silero VAD & Hardware-Optimized ASR Service

> Act as an Audio ML Systems Engineer. Implement the Audio Normalizer, Silero VAD, `ASRJobQueue`, Faster-Whisper ASR service, and live WebSocket transcription endpoint for **VoxNote AI** inside `/backend/app/services/audio/`, `/backend/app/services/asr/`, and `/backend/app/api/v1/ws.py` (replacing the Prompt 1 stub).
>
> #### Hardware & Concurrency Rules (CRITICAL)
> * CPU-only AMD Ryzen 5 7520U, 16 GB RAM.
> * Configure `faster-whisper` with `device="cpu"`, `compute_type="int8"`, `cpu_threads=4`, `num_workers=1`. Default model: `base` (env-configurable: `tiny`, `base`, `small`). Support English (`en`) and Hindi-English mixed speech (`auto` or explicit hint).
> * **Single Central `ASRJobQueue`:** Load Faster-Whisper and Silero VAD ONCE (singleton lazy-init). Route ALL REST and WebSocket transcription jobs through one `ASRJobQueue` (`asyncio.Queue(maxsize=10)` processed by a dedicated 1-worker `ThreadPoolExecutor`).
>   * Expose `queue_depth`, `active_job_id`, and `asr_status` (`unloaded | idle | busy`) to `/api/v1/health`.
>   * If the queue is full, immediately reject new jobs with HTTP `503` (`ASR_QUEUE_FULL`, `Retry-After: 5`) or WS `error` frame (`ASR_QUEUE_FULL`).
>
> #### Functional Requirements
> 1. **Audio Normalizer (`audio_normalizer.py`):**
>    * Use `av` (PyAV) to decode accepted formats (`.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.webm`) or raw PCM16 byte streams into **`16 kHz, Mono, float32` numpy arrays** (`[-1.0, 1.0]`).
>    * Validate against corrupted, empty, unreadable, or `< 0.2 s` audio and raise `InvalidAudioError` (mapped to HTTP `422` / WS `AUDIO_INVALID`).
>    * **Dual-Channel Support:** For 2-channel Desktop WAVs, map **Left = `"You"`**, **Right = `"Remote"`**, run VAD/ASR independently per channel, and merge chronologically by `start_sec`. If input has 1 channel, fall back cleanly to `"You"` (or `"Speaker"` for uploads).
>
> 2. **VAD Segmenter (`vad_service.py`):**
>    * Use **ONNX-based `silero-vad`** (avoid full PyTorch dependency to save ~1.5 GB RAM).
>    * **Batch mode:** Extract speech timestamps and skip silence-only spans before Whisper to prevent hallucinations.
>    * **Streaming mode:** Per-session ring buffer emitting a speech chunk when Silero detects `>= 600 ms` trailing silence OR when buffered speech reaches `15 s` (retaining a `0.5 s` overlap tail for the next chunk).
>
> 3. **ASR Service (`asr_service.py`):**
>    * Define abstract `ASRProvider` with concrete `FasterWhisperProvider`.
>    * Accept optional `initial_prompt` (user's top dictionary terms, capped at `<= 180 tokens`).
>    * Set `vad_filter=True` and `condition_on_previous_text=False` to avoid repetitive hallucination loops.
>    * **Explicit Confidence Formula:** `confidence = round(min(1.0, max(0.0, math.exp(max(avg_logprob, -5.0)))), 3)`.
>    * **Timestamp & Overlap Merging:** Offset every segment by `global_sec = chunk_offset_sec + segment.start`. Across the `0.5 s` overlap window between chunk $N$ and chunk $N+1$, compare the last 1–4 normalized words of chunk $N$ against the first 1–4 words of chunk $N+1$ and trim exact suffix/prefix duplicates.
>    * Return processing telemetry: `audio_duration_sec`, `inference_time_sec`, and `rtf`.
>
> 4. **WebSocket Live Transcription (`app/api/v1/ws.py`):**
>    * Endpoint: `/api/v1/ws/transcribe?session_id=...&mode=dictation|meeting`.
>    * Client handshake: JSON config frame (`sample_rate`, `channels`, `language`, `enable_partials` [default `false`]), followed by binary PCM16 frames, ending with `{"event": "stop"}`.
>    * **Explicit Server Event Contract:**
>      * `{"type": "status", "state": "listening | queued | transcribing", "queue_depth": int}`
>      * `{"type": "final", "segment": {"start_sec", "end_sec", "speaker_label", "text", "confidence"}, "latency_ms": int}` (default output emitted after each VAD chunk / 15 s cap)
>      * `{"type": "partial", "text": str}` (**optional dictation-only mode** when `enable_partials=true`, throttled to at most once per `2.0 s` on active speech buffer and always replaced by the next `final` event—prevents CPU saturation)
>      * `{"type": "error", "code": str, "message": str}`
>    * On disconnect or exception, immediately cancel pending session tasks and release ring buffers in a `finally` block.
>
> #### Deliverable
> Provide complete implementations for `audio_normalizer.py`, `vad_service.py`, `queue.py` (`ASRJobQueue`), `asr_service.py`, and `app/api/v1/ws.py`, plus a CLI benchmark script (`scripts/benchmark_asr.py`) measuring RTF, latency, and RAM delta, and unit tests for overlap merging and corrupted audio handling.

---

### Prompt 3: Context Manager, Correction Learning, Evidence-Based MoM & Export

> Act as an Applied LLM Engineer. Build the Personalization Context Manager, Deterministic Correction Engine, AI Meeting Minutes (MoM) Generator, and Document Exporter inside `/backend/app/services/`.
>
> #### Strict Architectural Rules
> * Build an abstract `LLMProvider` interface with:
>   1. `OpenAICompatibleProvider` (default MVP: Gemini OpenAI-compat endpoint, OpenAI, Groq, or OpenRouter via base URL + API key).
>   2. `OllamaLocalProvider` (optional config toggle; disabled by default to preserve 16 GB RAM).
> * **Evidence-Based Extraction Policy:** Instruct the LLM to extract ONLY what is explicitly supported by the transcript. Never invent owners, deadlines, decisions, or follow-ups. Every extracted decision and action item MUST include a short verbatim `evidence_text` quote and `timestamp_ref`. Unknown owners/deadlines MUST be returned as `null` with `needs_review: true`.
>
> #### 1. Context Manager (`context/manager.py`)
> * Never send full user history to the LLM. Enforce a hard `<= 500 token` context budget returning a `ContextBundle`.
> * Given `user_id`, `task_type` (`dictation_refine | meeting_mom`), optional `active_app`, and `raw_text`:
>   * Select top-25 `DictionaryEntry` items using deterministic ranking & tie-breaking: (1) case-insensitive match inside `raw_text`, (2) highest `usage_count` / most recent `last_used_at`, (3) alphabetical by `term`.
>   * Select up to 10 **approved** `Correction` rules (`is_approved == True` AND `frequency >= 2`).
>   * Load user's selected `writing_style` (`raw | clean_casual | formal_business | bullet_notes | technical`).
>
> #### 2. Deterministic Correction Engine (`context/corrections.py`)
> * Run a zero-token pre-LLM pass applying word-boundary replacements (`\b`) for matching dictionary terms and approved corrections:
>   * **Case & Punctuation Rules:** Match case-insensitively while preserving surrounding punctuation. Preserve original sentence-initial capitalization UNLESS `preferred_form` contains explicit internal/mixed casing (e.g., `FastAPI`, `PySide6`, `iOS`).
> * Implement `record_user_edit(user_id, original_text, edited_text)` using `difflib` to detect repeated word/phrase edits and increment `Correction.frequency`.
> * **User Confirmation Rule:** When `frequency >= 2` and `is_approved == False`, surface the correction as a suggestion via API (`GET /api/v1/corrections/pending`)—do NOT auto-apply until the user explicitly approves it (`POST /api/v1/corrections/{id}/approve`).
>
> #### 3. LLM Formatting & MoM Service (`llm/mom_service.py`)
> * **Dictation Refinement:** Fix punctuation, remove verbal fillers ("um", "uh"), handle Hinglish casing naturally, apply `writing_style`, and preserve dictionary terms without altering meaning.
> * **Meeting Minutes (MoM) Strict Pydantic Schema:**
>   * `title`: `str`
>   * `overview`: `str` (max 4 sentences)
>   * `discussion_points`: `list[{topic: str, summary: str, timestamp_ref: str}]`
>   * `decisions`: `list[{decision: str, evidence_text: str, timestamp_ref: str, needs_review: bool}]`
>   * `action_items`: `list[{task: str, owner: Optional[str], deadline: Optional[str], evidence_text: str, timestamp_ref: str, needs_review: bool}]`
>   * `follow_ups`: `list[str]` (empty list if none are supported by the transcript)
> * **Long-Meeting Map-Reduce (`> 6,000 tokens`):** Split transcript into ~15-minute chunks carrying original `[HH:MM:SS]` timestamps on every segment, summarize each chunk while preserving verbatim timestamps and evidence quotes, then synthesize the final structured MoM without losing timestamp accuracy.
>
> #### 4. Export Service (`export/exporter.py`)
> * Export to **DOCX** (`python-docx`), **PDF** (`ReportLab`), and **Markdown** (`.md`) containing: Meeting metadata, Overview, Decisions, Action Items table (visually flagging `Needs Review` rows and showing `timestamp_ref`), and Timestamped Transcript Appendix.
>
> #### Deliverable
> Provide complete Python modules for `context/manager.py`, `context/corrections.py`, `llm/providers.py`, `llm/mom_service.py` (with exact system prompts and Pydantic schemas), `export/exporter.py`, and pytest validation tests.

---

### Prompt 4: Windows Desktop Client (PySide6 + WASAPI + Hotkeys + Safe Text Injection)

> Act as a Senior Python Desktop Engineer specializing in Windows internals and PySide6 (Qt6). Build the Windows desktop client for **VoxNote AI** inside `/desktop`, consuming the Design System tokens from Prompt 6A and the FastAPI contracts from Prompts 1–3.
>
> #### Architecture & Threading Rules
> * Use **PySide6** with `qasync` (or `QThread` workers + Qt Signals/Slots) so audio capture, WebSocket streaming, and REST calls NEVER block the UI thread.
> * MVVM / Service structure: `ui/views/`, `ui/widgets/`, `ui/theme/`, `services/audio/`, `services/hotkey/`, `services/injector/`, `services/api_client.py`.
> * Desktop uses a **desktop-optimized 8-section sidebar** (`Dashboard`, `Voice Typing`, `Live Meeting`, `Transcripts & Notes`, `Personal Dictionary`, `Integrations`, `Performance`, `Settings & Privacy`) that shares exact feature names and backend endpoints with the Mobile client.
>
> #### Core Windows-Specific Implementations
> 1. **Audio Capture & Device Resilience (`services/audio/capture.py`):**
>    * Use **`PyAudioWPatch`** to enumerate microphones and Windows WASAPI loopback devices, exposing device selectors in `Settings & Privacy`.
>    * **Clock-Aligned Dual-Channel Sync:** Because Windows WASAPI loopback stops firing callbacks during silence, use a shared monotonic clock (`time.perf_counter()`) to pad silent loopback intervals with zero-frames so Left (`Mic`) and Right (`System`) channels stay aligned.
>    * **Mid-Meeting Device Disconnect:** Detect audio stream errors/unplugged devices, emit a non-blocking warning toast, gracefully fall back to the remaining active channel (or pause cleanly if the mic drops) without losing already-recorded audio.
>    * Emit live RMS level (`0.0–1.0`) via Qt Signal for the waveform bar.
>
> 2. **Global Hotkey Manager (`services/hotkey/manager.py`):**
>    * Register system-wide hotkeys via Win32 `RegisterHotKey` (or `pynput`): default `Ctrl+Shift+Space` (toggle voice typing), `Ctrl+Shift+M` (quick meeting toggle).
>    * **Conflict Detection:** Detect registration failures when another app already owns a shortcut, surface a clear warning in Settings, and allow rebinding.
>    * Must work reliably when minimized to the System Tray.
>
> 3. **Safe Text Insertion vs. Copy (`services/injector/text_injector.py`):**
>    * Provide **two separate user controls and error paths**: (a) **Insert into Active Application** and (b) **Copy to Clipboard**.
>    * Optionally read active foreground window process name (`win32gui` / `psutil`) for context ONLY if enabled in Privacy settings.
>    * **Safe Clipboard Swap (for Insert mode):**
>      1. Check if clipboard currently contains `CF_UNICODETEXT`; back up plain text only (if clipboard holds an image/file handle, skip backup/restore to avoid memory errors or corruption).
>      2. Write UTF-8 dictated text to clipboard and record `seq = GetClipboardSequenceNumber()`.
>      3. Wait configurable `pre_paste_ms` (default `50 ms`), send `Ctrl+V` via Win32 `SendInput`.
>      4. Wait configurable `post_paste_ms` (default `250 ms`); restore backed-up text **ONLY if `GetClipboardSequenceNumber() == seq`** (prevents overwriting anything the user copied manually).
>      5. If injection fails (e.g., UAC-elevated target window), keep the text in the clipboard and notify the user cleanly.
>
> 4. **UI Screens, Floating Pill & Privacy Persistence:**
>    * **Floating Dictation Pill (`FloatingPillWidget`):** Frameless, always-on-top, non-focus-stealing (`Qt.WindowDoesNotAcceptFocus`) overlay with crimson recording dot, live waveform, timer, and Stop/Cancel buttons.
>    * **Persistent Privacy Indicator:** Recording status MUST remain visibly indicated via both the **Floating Pill** and a **red-badged System Tray icon** whenever any mic or WASAPI capture is active—including when the main window is minimized.
>    * Store backend JWT/API tokens securely via Windows Credential Manager (`keyring`).
>
> #### Deliverable
> Provide `/desktop` directory structure, `requirements.txt`, and complete implementations for `capture.py`, `hotkey/manager.py`, `text_injector.py`, `floating_pill.py`, `main_window.py`, and `api_client.py` (REST + WebSocket).

---

### Prompt 5: Android Mobile Client (Flutter + Dart)

> Act as a Senior Flutter & Android Engineer. Build the **Android MVP** mobile application for **VoxNote AI** inside `/mobile`, adhering to the Shared Contracts (Section 2) and Design System tokens (Prompt 6A). *(Note: iOS audio session/background implementation is explicitly deferred to a future phase; keep platform-specific Android code cleanly isolated behind interfaces.)*
>
> #### Architecture & State Management
> * **Flutter (Dart 3+)**, **Riverpod**, **Dio** (REST + multipart uploads), **web_socket_channel**, **GoRouter**, **flutter_secure_storage** (auth tokens), and local lightweight persistence (`shared_preferences` / `sqflite` for recording & upload queue state).
> * Feature-First Clean Architecture: `lib/core/` (`theme`, `network`, `storage`, `permissions`) and `lib/features/` (`dashboard`, `voice_typing`, `meetings`, `library`, `personalization`, `settings`).
>
> #### Android Audio, Background & Offline Resilience
> * **Explicit Scope:** Microphone recording and local audio file upload (`.m4a`, `.mp3`, `.wav`). Do NOT attempt unsupported third-party app/call audio capture.
> * **Separate Audio Formats (per Section 2.1):**
>   * Meeting / Voice Recording uploads: Record via `record` package in **`16 kHz, Mono, AAC-LC (.m4a)`** at `64 kbps`.
>   * Live Dictation WebSocket: Stream **`16 kHz, Mono, PCM16`** binary frames with auto-reconnect backoff.
> * **Android Foreground Service:** Configure `flutter_foreground_task` with `FOREGROUND_SERVICE_TYPE_MICROPHONE` in `AndroidManifest.xml` and a persistent notification (elapsed time + Pause/Stop actions) so Android does not kill active meeting recordings when the screen locks.
> * **Crash-Safe State & Idempotent Upload Queue:**
>   * Persist active recording metadata and upload status locally using the unified enum (`recording | pending_upload | uploading | processing | completed | failed`) so the UI recovers gracefully if Android restarts the app.
>   * Assign every local recording a client-generated **`client_idempotency_key` (UUID)** sent on upload so network retries never create duplicate meetings.
>   * Retry policy: Automatic retry up to **3 attempts** (with exponential backoff) when `connectivity_plus` detects network return, plus a clear **Manual Retry** button on `failed` items.
>
> #### Streamlined Navigation (Same Features & Backend Contracts as Desktop)
> * **Bottom Navigation Bar (4 Tabs):**
>   1. `Home` (Quick actions: Voice Typing, New Meeting, Upload Audio + Recent 5 sessions + Search)
>   2. `Voice` (Accessible mic toggle, live transcript view, writing style picker, Copy/Share/Edit)
>   3. `Meetings` (Start/Pause/Stop meeting with consent banner, live timestamped transcript stream, MoM tab with `Needs Review` badges and editable Action Items)
>   4. `Library` (Unified searchable/filterable list of all Transcripts, Meeting Notes, Upload Queue statuses, and Exports)
> * **Navigation Drawer (5 Items):**
>   * `Personal Dictionary & Writing Styles` (includes pending correction approvals)
>   * `Integrations & Webhooks`
>   * `Usage & Performance`
>   * `Settings & Privacy` (Backend LAN/Cloud URL config, retention & delete controls)
>   * `About VoxNote AI`
>
> #### Deliverable
> Provide `pubspec.yaml`, `AndroidManifest.xml` permissions/foreground service declarations, `GoRouter` setup, Foreground Audio Recording Service, Resilient Upload Queue + API/WebSocket repositories, and complete UI screens for `Home`, `Voice`, `Meetings`, and `Library`.

---

### Prompt 6A: Cross-Platform UI/UX Design System (Desktop + Mobile)

> Act as a Product Designer & UI Systems Engineer. Create a unified, minimal **Design System** shared between **PySide6 (Desktop)** and **Flutter (Mobile)** for **VoxNote AI**.
>
> #### Core Visual Requirements
> 1. **Shared Semantic Tokens (Dark Mode Default + Light Mode):**
>    * Surfaces: `bg_primary`, `bg_elevated`, `bg_hover`, `border_subtle`.
>    * Text: `text_primary`, `text_secondary`, `text_muted`.
>    * Brand & Semantic States: Primary indigo/teal accent (`accent_primary`), **unmistakable crimson recording state** (`#EF4444`), amber `paused` / `needs_review` badge (`#F59E0B`), blue `processing` spinner/tint (`#3B82F6`), emerald `completed` (`#10B981`), and red `failed` (`#DC2626`).
> 2. **Typography & Spacing:** 8px spacing scale (`4, 8, 12, 16, 24, 32`); tabular monospace font tokens for timestamps (`00:14:22`) and latency/RTF metrics.
> 3. **Consistent Core Components:** Define matching visual specs across both platforms for **Buttons** (primary, secondary, ghost, danger/record), **Inputs & Search bars**, **Cards** (meeting/transcript cards), **Modals/Dialogs** (delete confirmation, consent banner), **Toast Notifications**, and **`Needs Review` highlight badges**.
> 4. **Accessibility & Privacy Cues:** Minimum `48dp` touch targets on mobile, full keyboard focus rings on desktop, persistent pulsing recording indicator whenever audio capture is active, and a clear pre-recording participant consent reminder for meetings.
>
> #### Deliverable
> Output concrete, ready-to-import theme files using identical token names:
> * `/desktop/ui/theme/tokens.py`, `/desktop/ui/theme/dark.qss`, `/desktop/ui/theme/light.qss`
> * `/mobile/lib/core/theme/app_tokens.dart`, `/mobile/lib/core/theme/app_theme.dart`

---

### Prompt 6B: Manifest-Validated Plugin & Webhook Architecture

> Act as a Platform Backend Engineer. Implement a safe, modular, event-driven **Integration & Plugin System** inside `/backend/app/services/plugins/` and `/backend/app/api/v1/plugins.py`.
>
> #### Strict MVP Security Boundary
> * MVP supports **manifest-validated predefined local handlers and outgoing webhooks ONLY**. **NO dynamic/arbitrary third-party Python code execution.**
> * Enforce clear separation between **Local Export Handlers** (writing to user-configured local paths validated against path traversal) and **External Webhooks** (outbound HTTP).
>
> #### Functional Requirements
> 1. **Manifest Validation (`manifest.py`):**
>    * Validate via Pydantic v2: `plugin_id` (unique slug), `name`, `version` (semver), `api_version` (must equal `"v1"`), `delivery_type` (`local_handler | webhook`), `events` (`transcript.completed`, `mom.generated`, `action_item.created`, `dictation.finalized`), `permissions` (strict allowlist: `read:transcript`, `read:mom`, `write:export`), and `config_schema`.
>    * **Webhook URL Validation (SSRF Guard):** Require `https://` for external webhooks and reject private/link-local/loopback IP ranges by default unless `ALLOW_LOCAL_WEBHOOKS=true` (for local VS Code extension/dev testing).
>
> 2. **Permission-Scoped Event Dispatcher (`event_bus.py`):**
>    * Asynchronous fire-and-forget dispatch so integrations never block ASR or MoM generation.
>    * **Strict Least-Privilege Filtering:** Build event payloads strictly from the plugin's granted permissions across ALL events (e.g., `read:mom` strips raw transcript segments; `read:transcript` strips summary/MoM fields unless both permissions are explicitly granted).
>    * **Idempotency & Signing:** Attach a unique `event_id` (UUID) in both JSON body and `X-VoxNote-Event-Id` header (enabling receiver deduplication), plus `X-VoxNote-Signature` (HMAC-SHA256 using the plugin's decrypted secret).
>    * **Retry Schedule & Circuit Breaker:** 5-second HTTP timeout; up to **3 delivery attempts** (`5 s`, `30 s`, `120 s` backoff). Persist every attempt in `PluginDeliveryLog`. Increment `PluginConfig.consecutive_failures` on final failure (reset to `0` on success) and **auto-disable the plugin after 5 consecutive failed events**, surfacing an alert in the Plugin API.
>
> 3. **Reference MVP Built-in Plugin (`handlers/markdown_export.py`):**
>    * Implement ONE complete built-in plugin supporting two modes:
>      * **Local Folder Exporter:** Writes formatted Markdown MoM + Action Items into a validated local directory (e.g., an Obsidian vault).
>      * **Webhook Notifier:** Sends permission-filtered JSON to a user-configured webhook URL (e.g., Slack/Discord/VS Code local listener) on `mom.generated`.
>
> 4. **Plugin Management API (`app/api/v1/plugins.py`):**
>    * Endpoints to register/validate manifest, list plugins, enable/disable (resets failure counter on manual re-enable), trigger a `test-fire` event, and inspect the last 20 entries from `PluginDeliveryLog`.
>
> #### Deliverable
> Provide complete implementations for `manifest.py`, `event_bus.py`, `handlers/markdown_export.py`, `app/api/v1/plugins.py`, and pytest tests covering SSRF blocking, HMAC signing, permission payload stripping, and the 5-failure auto-disable circuit breaker.

---

## 4. Recommended Build Order & Stage Checkpoints

Do not proceed to the next prompt solely because files were generated—pass each completion checkpoint first.

| Stage | Prompts | Implementation Scope | Mandatory Completion Checkpoint |
| :---: | :--- | :--- | :--- |
| **1** | **Prompt 1** | Monorepo, FastAPI core, SQLite WAL + FTS5, Alembic, Auth/Local mode | Server boots (`< 300 MB` RAM), `/api/v1/health` returns `200`, Alembic applies cleanly, `pytest` passes FTS5 insert/edit/delete search & atomic audio deletion. |
| **2** | **Prompt 2** | PyAV Normalizer, Silero ONNX VAD, `ASRJobQueue`, Faster-Whisper INT8, `ws.py` | Uploading `.m4a` and dual-channel `.wav` produces timestamped transcripts with `RTF <= 0.5x` on Ryzen 5 7520U; WS streams `final` + `status` events and cleans up on disconnect. |
| **3** | **Prompt 3** | Context Manager, Correction Engine, Evidence-Based MoM, DOCX/PDF/MD Export | Real Stage-2 transcript generates valid MoM JSON with verbatim `evidence_text` & `needs_review` flags, pending corrections wait for approval, and exported DOCX/PDF opens cleanly. |
| **4** | **Prompt 6A + Prompt 4** | Shared Design System + Windows PySide6 Client | Desktop dictates into Notepad/VS Code via safe Clipboard Swap without UI freeze, records synchronized Mic + WASAPI loopback, and shows persistent tray/pill indicator when minimized. |
| **5** | **Prompt 5** | Android Flutter Client (connecting over LAN IP to FastAPI) | Android records in background with screen off (foreground notification active), retries cleanly after toggling Airplane Mode without duplicate meetings, and renders Library + MoM. |
| **6** | **Prompt 6B** | Manifest-Validated Plugin & Webhook System | Reference plugin writes a Markdown MoM to a local folder and delivers a signed webhook on `mom.generated`; permission stripping, delivery logs, and 5-failure auto-disable pass `pytest`. |