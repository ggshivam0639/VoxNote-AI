# VoxNote AI — Technical Audit & Engineering Prompts

**Project:** VoxNote AI (Cross-Platform Voice Typing, Live Meeting Assistant & Integration Platform)  
**Target Dev Hardware:** Windows, AMD Ryzen 5 7520U (4C/8T, CPU-only), 16 GB RAM  
**Stack:** Python + FastAPI (Backend), PySide6 (Windows Desktop), Flutter + Dart (Android Mobile), Faster-Whisper (INT8), SQLite (WAL + FTS5)

---

## 1. Deep Technical Audit: Necessary Changes for Performance & Feasibility

The original project specification is well-structured and grounded in realistic hardware constraints. However, translating the blueprint into working code exposes several hardware bottlenecks, missing plumbing layers, and MVP scope traps. Below are the exact additions and deferrals needed for efficient performance.

| Category | Change vs. Original MD | Why This Change Is Necessary |
| :--- | :--- | :--- |
| **Include** | **Single-Worker ASR Inference Queue + `asyncio.to_thread`** | Faster-Whisper is CPU-bound. Running it directly in FastAPI routes blocks the event loop and freezes WebSockets. A `Semaphore(1)` queue prevents RAM spikes and CPU thrashing on a 4-core/8-thread Ryzen 5 7520U. |
| **Include** | **Unified Audio Normalization (16 kHz Mono PCM via `av`/`ffmpeg`)** | Mobile records `.m4a`/`.opus`, while Windows WASAPI captures 48 kHz stereo. Faster-Whisper and Silero VAD strictly expect 16 kHz mono float32/PCM16. |
| **Include** | **Dual-Channel Speaker Separation (Desktop)** | Running `pyannote.audio` diarisation on CPU takes longer than real-time and consumes heavy RAM. Separating **Mic = "You"** and **WASAPI Loopback = "Remote"** gives instant, zero-ML speaker labeling on Windows. |
| **Include** | **Clipboard-Swap Text Injection + `PyAudioWPatch`** | Standard PyAudio lacks reliable Windows WASAPI loopback; `PyAudioWPatch` solves this. Keystroke simulation (`pyautogui`) fails on Unicode/Hinglish and lags; clipboard-save → `Ctrl+V` → clipboard-restore is instant and Unicode-safe. |
| **Include** | **SQLite WAL Mode + FTS5 Virtual Tables** | Enables concurrent reads/writes during live meetings and sub-millisecond transcript search without deploying PostgreSQL or Elasticsearch in MVP. |
| **Include** | **VAD Boundary Chunking (Silence-Triggered)** | Fixed time-slicing cuts words mid-syllable and destroys accuracy. Silero VAD should flush chunks after 500–800 ms of silence (with a 15 s hard cap). |
| **Exclude / Defer** | **Simultaneous Local LLM + Local Whisper** | Running a local 7B+ LLM alongside Faster-Whisper, PySide6, and Android Studio/Emulator will exhaust 16 GB RAM. Default to a swappable cloud LLM API behind an abstract `LLMProvider` interface; keep local Ollama as an optional toggle. |
| **Exclude / Defer** | **Native Zoom / Meet / Teams Bots & Sandboxed Arbitrary Code Plugins** | Third-party meeting bots require commercial API approvals and cloud media servers. Replace in MVP with a **Manifest-Validated Webhook + Local Event Hook Plugin System** plus one concrete plugin (e.g., Markdown/Obsidian/VS Code webhook). |
| **Exclude / Defer** | **Redundant Mobile Navigation (13 Drawer Items)** | The original MD overlaps `History`, `Meeting History`, `My Transcripts`, `Saved Notes`, and `My Documents`. Consolidate to 4 bottom tabs + a lean 5-item drawer to cut UI boilerplate and state bugs. |
| **Exclude / Defer** | **Full Multi-Device Conflict-Resolution Sync** | Building CRDT/offline merge logic stalls the MVP. Use the FastAPI backend as the single source of truth with simple `updated_at` sync and local upload retry queues on mobile. |

---

## 2. Ready-to-Use Engineering Prompts

Use these prompts sequentially in your coding assistant (Cursor, Gemini Code Assist, Copilot, etc.). Each prompt enforces strict interfaces so your backend, desktop, and mobile apps connect cleanly.

---

### Prompt 1: Project Structure, Database Layer & FastAPI Core

> Act as a Senior Python Backend Architect. Design and scaffold the monorepo and core FastAPI backend for **VoxNote AI** (cross-platform voice typing, live meeting transcription, and MoM platform).
>
> #### Hardware & Operational Constraints
> - Target dev/local host: Windows, AMD Ryzen 5 7520U (4C/8T, CPU-only, no CUDA), 16 GB RAM.
> - Must run cleanly with low idle memory (<300 MB before ASR model load) and scale cleanly from SQLite (MVP) to PostgreSQL (future).
>
> #### 1. Monorepo Directory Structure
> Create a clean monorepo layout:
> - `/backend` (FastAPI, async SQLAlchemy 2.0, Alembic, Pydantic v2, pytest)
>   - `app/api/v1/` (routers: `auth`, `dictation`, `meetings`, `transcripts`, `mom`, `dictionary`, `corrections`, `plugins`, `export`, `ws`)
>   - `app/core/` (`config.py`, `security.py`, `logging.py`, `events.py`)
>   - `app/db/` (`session.py`, `models.py`, `fts.py`)
>   - `app/services/` (`audio/`, `asr/`, `llm/`, `context/`, `export/`, `plugins/`)
>   - `app/schemas/` (strict Pydantic v2 DTOs)
> - `/desktop` (PySide6 Windows client)
> - `/mobile` (Flutter Android client)
> - `/docs` (OpenAPI contracts, benchmarks)
>
> #### 2. Database Design (SQLite WAL + FTS5)
> Implement async SQLAlchemy 2.0 models using UUID primary keys and UTC timestamps:
> - `User`, `Meeting` (`status`: `recording | processing | ready | failed`), `Recording` (`source_type`: `mic | system | dual | upload`, `file_path`, `duration_sec`, `checksum`), `TranscriptSegment` (`meeting_id`, `start_sec`, `end_sec`, `speaker_label`, `raw_text`, `edited_text`, `confidence`), `MeetingSummary` (`overview`, `discussion_points_json`, `decisions_json`, `follow_ups_json`, `model_used`), `ActionItem` (`task`, `owner`, `deadline`, `status`, `source_timestamp_sec`), `DictionaryEntry` (`term`, `preferred_form`, `phonetic_hint`), `Correction` (`original_text`, `corrected_text`, `context_tag`, `frequency`), `PluginConfig` (`name`, `version`, `enabled`, `manifest_json`, `webhook_url`, `encrypted_secret`), `UserPreference`.
> - On SQLite connection startup, enforce: `PRAGMA journal_mode=WAL;`, `PRAGMA foreign_keys=ON;`, `PRAGMA synchronous=NORMAL;`.
> - Create an SQLite **FTS5 virtual table** (`transcript_fts`) synced via triggers on `TranscriptSegment` and `Meeting.title` for instant keyword search.
>
> #### 3. Core API & Security Requirements
> - Implement JWT authentication (with an optional `LOCAL_SINGLE_USER_MODE=true` env flag for frictionless desktop local testing).
> - Implement file upload validation: whitelist extensions (`.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.webm`), enforce max file size (default 200 MB), and save files under sanitized UUID filenames.
> - Add a `/health` endpoint reporting RAM usage (`psutil`), CPU load, loaded ASR model state, and DB connectivity.
> - Never log raw transcript text or secrets.
>
> #### Deliverable
> Output the complete directory tree, `requirements.txt`, `app/core/config.py`, `app/db/models.py`, `app/db/session.py` (with WAL + FTS5 setup), and `app/main.py` with lifespan management.

---

### Prompt 2: Audio Pipeline, Silero VAD & Hardware-Optimized ASR Service

> Act as an Audio ML Systems Engineer. Implement the Audio Processing, Silero VAD, and Faster-Whisper ASR pipeline for **VoxNote AI** inside `/backend/app/services/audio/` and `/backend/app/services/asr/`.
>
> #### Hardware & Performance Rules (CRITICAL)
> - CPU-only environment (AMD Ryzen 5 7520U, 16 GB RAM).
> - Use `faster-whisper` with `device="cpu"`, `compute_type="int8"`, `cpu_threads=4`, `num_workers=1`.
> - Default model: `base` (configurable via env: `tiny`, `base`, `small`). Support English (`en`) and Hindi-English mixed speech (auto-detect or `hi`/`en` hint).
> - **Singleton Model + Concurrency Lock:** Load the Whisper model and Silero VAD model ONCE at startup/lazy-init. Guard all inference calls with an `asyncio.Semaphore(1)` and execute blocking inference inside `asyncio.to_thread` (or a dedicated 1-worker `ThreadPoolExecutor`) so FastAPI and WebSockets never freeze.
>
> #### Functional Requirements
> 1. **Audio Normalizer (`audio_normalizer.py`):**
>    - Convert any incoming file or byte stream (`.m4a`, `.mp3`, `.webm`, 48kHz stereo WAV) to **16 kHz, Mono, 16-bit PCM / float32 numpy array** using `av` (PyAV) or `ffmpeg-python` without shelling out insecurely.
>    - Support **dual-channel WAV ingestion** (Desktop mode: Left = Mic `"You"`, Right = WASAPI System `"Remote"`): split channels, run VAD/ASR independently, and merge segments chronologically by `start_sec`.
>
> 2. **VAD Segmenter (`vad_service.py`):**
>    - Integrate `silero-vad` (ONNX runtime preferred over full PyTorch to save ~1.5 GB RAM).
>    - Provide two modes:
>      - **Batch mode (uploads):** Filter out silence before Whisper to prevent Whisper hallucinations on silent audio.
>      - **Streaming mode (WebSockets):** Maintain per-session ring buffer. Emit a speech chunk for transcription when Silero detects >= 600 ms trailing silence OR when buffered speech reaches 15 seconds (with 0.5 s overlap to prevent word clipping).
>
> 3. **ASR Service (`asr_service.py`):**
>    - Abstract base class `ASRProvider` with concrete `FasterWhisperProvider` (so cloud/future ASR engines can be swapped cleanly).
>    - Accept optional `initial_prompt` (built from user's top personal dictionary terms, strictly capped at <= 180 tokens).
>    - Enable `vad_filter=True` and `condition_on_previous_text=False` for noisy segments to prevent repetitive hallucination loops.
>    - Return structured segments with `start_sec`, `end_sec`, `text`, `avg_logprob` (mapped to 0–1 confidence), and processing latency metrics (`audio_duration_sec`, `inference_time_sec`, `rtf` Real-Time Factor).
>
> 4. **WebSocket Live Transcription Endpoint (`ws.py`):**
>    - Protocol: Client connects to `/api/v1/ws/transcribe?session_id=...&mode=dictation|meeting`.
>    - Client sends JSON config frame (`sample_rate`, `channels`, `language`), then binary PCM16 frames, then JSON `{"event": "stop"}`.
>    - Server streams back `{"type": "partial" | "final", "segment": {...}, "latency_ms": int}`.
>    - Handle client disconnects gracefully and clean up session buffers immediately to avoid memory leaks.
>
> #### Deliverable
> Provide complete, production-ready Python implementations for `audio_normalizer.py`, `vad_service.py` (ONNX-based), `asr_service.py`, and the WebSocket router `ws.py`, plus a benchmark script to measure RTF, latency, and RAM delta on sample audio.

---

### Prompt 3: Context Manager, Correction Learning, Anti-Hallucination MoM & Export

> Act as an Applied LLM Engineer. Build the Personalization Context Manager, Deterministic Correction Engine, AI Meeting Minutes (MoM) Generator, and Document Exporter for **VoxNote AI** inside `/backend/app/services/`.
>
> #### Strict Architectural Rules
> - Do NOT load a heavy local LLM alongside Faster-Whisper by default. Build an abstract `LLMProvider` interface with:
>   1. `OpenAICompatibleProvider` (works with Gemini OpenAI-compat endpoint, OpenAI, Groq, or OpenRouter via base URL + API key).
>   2. `OllamaLocalProvider` (optional toggle for high-RAM machines).
> - **Zero-Hallucination Policy:** The LLM must NEVER invent action owners, deadlines, decisions, or speakers. Missing owners/deadlines must be returned as `null` with `needs_review: true`.
>
> #### 1. Context Manager (`context/manager.py`)
> - Never dump full user history into prompts.
> - Given a `user_id`, `task_type` (`dictation_refine | meeting_mom`), `active_app` (optional, e.g., `"VS Code"`, `"Outlook"`), and `raw_text`:
>   - Retrieve only the top-K (max 25) relevant `DictionaryEntry` items (exact/fuzzy match against words in `raw_text` + high-frequency terms).
>   - Retrieve up to 10 most relevant `Correction` rules (`frequency >= 2`).
>   - Fetch the user's selected `writing_style` (`raw | clean_casual | formal_business | bullet_notes | technical`).
>   - Enforce a strict token budget (<= 500 context tokens) and return a compact `ContextBundle` object.
>
> #### 2. Deterministic Correction Engine (`context/corrections.py`)
> - Implement a fast pre-LLM / post-ASR pass that applies exact word-boundary dictionary replacements and high-confidence learned corrections without spending LLM tokens.
> - Expose a `record_user_edit(original_text, edited_text)` diff extractor (using `difflib`) that detects repeated word/phrase replacements and suggests adding them to `DictionaryEntry` once `frequency >= 2`.
>
> #### 3. LLM Formatting & MoM Service (`llm/mom_service.py`)
> - **Dictation Refinement:** Preserve user intent, fix punctuation/filler words ("um", "uh", Hinglish casing), apply `writing_style`, and respect `DictionaryEntry` terms.
> - **Meeting Minutes (MoM):** Enforce strict Pydantic structured JSON output:
>   - `title`: str
>   - `overview`: str (max 4 sentences)
>   - `discussion_points`: list[{`topic`, `summary`, `timestamp_ref`}]
>   - `decisions`: list[{`decision`, `timestamp_ref`, `needs_review`: bool}]
>   - `action_items`: list[{`task`, `owner`: Optional[str], `deadline`: Optional[str], `timestamp_ref`, `needs_review`: bool}]
>   - `follow_ups`: list[str]
> - For long meetings (> 6,000 tokens), implement a **Map-Reduce chunking strategy** (summarize 15-minute chunks first, then synthesize final structured MoM).
>
> #### 4. Export Service (`export/exporter.py`)
> - Generate clean, styled **DOCX** (`python-docx`) and **PDF** (`ReportLab`) documents containing: Header metadata, Overview, Decisions, Action Items Table (highlighting `Needs Review` cells), and Timestamped Transcript Appendix.
> - Support Markdown (`.md`) export as a lightweight third format.
>
> #### Deliverable
> Provide complete Python modules for `context/manager.py`, `context/corrections.py`, `llm/providers.py`, `llm/mom_service.py` (including exact system prompts and Pydantic schemas), and `export/exporter.py`.

---

### Prompt 4: Windows Desktop Client (PySide6 + WASAPI + Hotkeys + Text Injection)

> Act as a Senior Python Desktop Engineer specializing in Windows internals and PySide6 (Qt6). Build the Windows desktop application for **VoxNote AI** inside `/desktop`.
>
> #### Architecture & Threading Rules
> - Use **PySide6** with `qasync` (or `QThread` workers + Qt Signals/Slots) so audio capture, WebSocket streaming, and HTTP requests NEVER freeze the UI thread.
> - Follow an MVVM / Service-Repository structure: `ui/views/`, `ui/widgets/`, `ui/theme/`, `services/audio/`, `services/hotkey/`, `services/injector/`, `services/api_client.py`.
>
> #### Core Windows-Specific Implementations
> 1. **Audio Capture (`services/audio/capture.py`):**
>    - Use **`PyAudioWPatch`** (NOT standard PyAudio) to enumerate microphones AND Windows WASAPI loopback devices.
>    - **Handle WASAPI Silence Quirk:** Windows WASAPI loopback stops firing callbacks when no system audio is playing. Implement a clock-synced frame padder that inserts zero-frames during silence so Mic and System audio channels stay strictly synchronized during meetings.
>    - Emit live RMS audio level (0.0–1.0) via Qt Signal for the waveform visualizer.
>
> 2. **Global Hotkey Manager (`services/hotkey/manager.py`):**
>    - Register system-wide hotkeys (default: `Ctrl+Shift+Space` for push-to-talk / toggle voice typing, `Ctrl+Shift+M` for quick meeting start) using `pynput` or Win32 `RegisterHotKey`.
>    - Must work reliably when VoxNote is minimized to the System Tray.
>
> 3. **Safe Cross-App Text Injection (`services/injector/text_injector.py`):**
>    - Detect active foreground window title/process (`win32gui` / `psutil`) to pass optional app context (if user enabled it in Privacy settings).
>    - Inject dictated text cleanly into any focused Windows app (VS Code, Chrome, Word, Notepad) using **Clipboard Swap**:
>      1. Backup current clipboard content.
>      2. Write UTF-8 text (supports English + Hindi/Devanagari) to clipboard.
>      3. Wait 30 ms, simulate `Ctrl+V` via Win32 `SendInput`.
>      4. Wait 120 ms, restore original clipboard.
>    - Include a user toggle to fall back to "Copy to Clipboard Only" for restricted elevated windows.
>
> 4. **UI Screens & Floating Pill Widget:**
>    - **Main Window** with collapsible sidebar matching 8 clean sections: `Dashboard`, `Voice Typing`, `Live Meeting`, `Transcripts & Notes`, `Personal Dictionary`, `Integrations`, `Performance`, `Settings & Privacy`.
>    - **Floating Dictation Overlay (`FloatingPillWidget`):** Frameless, always-on-top, non-focus-stealing (`Qt.WindowDoesNotAcceptFocus`) mini-bar showing pulsing red recording indicator, live waveform bars, elapsed timer, and Stop/Cancel buttons.
>    - **System Tray Icon** with quick actions and explicit visual recording indicator for privacy compliance.
>    - Store backend API tokens securely using Windows Credential Manager via the `keyring` library.
>
> #### Deliverable
> Provide the `/desktop` folder structure, `requirements.txt`, complete implementations for `capture.py` (with PyAudioWPatch + silence sync), `text_injector.py`, `floating_pill.py`, `main_window.py`, and `api_client.py` (REST + WebSocket).

---

### Prompt 5: Android Mobile Client (Flutter + Dart)

> Act as a Senior Flutter & Android Engineer. Build the Android-first (iOS-ready) mobile application for **VoxNote AI** inside `/mobile`.
>
> #### Architecture & State Management
> - Use **Flutter (Dart 3+)** with **Riverpod** (or Bloc) for state management, **Dio** for REST + multipart uploads, **web_socket_channel** for live streaming, **GoRouter** for navigation, and **flutter_secure_storage** for auth tokens.
> - Structure using Feature-First Clean Architecture:
>   - `lib/core/` (theme, network, storage, permissions)
>   - `lib/features/` (`dashboard`, `voice_typing`, `meetings`, `transcripts`, `personalization`, `settings`)
>
> #### Platform Constraints & Must-Have Android Plumbing
> - **Explicit Scope:** Implement microphone recording and local audio file upload (`.m4a`, `.mp3`, `.wav`). Do NOT attempt unsupported third-party call/Zoom audio capture.
> - **Android Foreground Service:** Meetings run with the screen off. Configure `flutter_foreground_task` (or Android `FOREGROUND_SERVICE_TYPE_MICROPHONE` in `AndroidManifest.xml`) with a persistent notification showing recording duration + Pause/Stop actions so Android OS does not kill the microphone mid-meeting.
> - **Audio Capture:** Use the `record` package configured to capture **16 kHz Mono PCM/AAC** (reduces upload bandwidth by ~70% compared to default stereo).
> - **Resilient Offline Queue:** If network drops during a meeting or upload, save audio locally in app storage, mark status as `pending_upload`, and auto-retry when connectivity (`connectivity_plus`) returns.
>
> #### Streamlined Navigation (Consolidated for Clean UX)
> - **Bottom Navigation Bar (4 Tabs):**
>   1. `Home` (Quick actions: Voice Typing, New Meeting, Upload Audio + Recent 5 sessions + Search bar)
>   2. `Voice` (Large accessible mic button, live partial/final transcript box, writing style selector, Copy/Share/Edit)
>   3. `Meetings` (Start/Pause/Stop meeting, live timestamped transcript stream, MoM tab with editable Action Items & Decisions)
>   4. `Library` (Unified searchable & filterable list of all Transcripts, Meeting Notes, and Exports — eliminates duplicate drawer menus)
> - **Navigation Drawer (Lean 5 Items):**
>   - `Personal Dictionary & Writing Styles`
>   - `Integrations & Webhooks`
>   - `Usage & Performance Metrics`
>   - `Settings & Privacy` (Server URL config for local LAN/cloud backend, retention & delete-all controls)
>   - `About VoxNote AI`
>
> #### Deliverable
> Provide `pubspec.yaml`, required `AndroidManifest.xml` permissions/service declarations, GoRouter setup, the Foreground Audio Recording Service, API + WebSocket repository with reconnect backoff, and complete UI code for the `Home`, `Voice`, and `Meetings` screens.

---

### Prompt 6: Cross-Platform UI/UX Design System & Modular Plugin/Webhook Architecture

> Act as a Product Designer and Platform Engineer. Create two cohesive specifications for **VoxNote AI**: (A) a unified Design System shared between PySide6 (Desktop) and Flutter (Mobile), and (B) a safe, lightweight Integration & Plugin Architecture suitable for an MVP and extensible for future SDKs.
>
> #### Part A: Shared Design System (PySide6 QSS + Flutter ThemeData)
> Design a modern, minimal, high-clarity visual language inspired by productivity tools (e.g., Wispr Flow / Linear):
> 1. **Color Tokens (Dark Mode Default + Light Mode):**
>    - Neutral slate surfaces (`bg_primary`, `bg_elevated`, `border_subtle`), crisp text hierarchy (`text_primary`, `text_muted`), primary indigo/teal accent, **unmistakable crimson recording indicator** (`#EF4444`), and amber `Needs Review` badge for uncertain MoM items.
> 2. **Typography & Spacing:** 8px grid system, tabular monospace numerals for timestamps (`00:14:22`) and latency telemetry.
> 3. **Accessibility & Privacy Cues:** Minimum 48dp touch targets on mobile, keyboard-navigable desktop controls, persistent pulsing indicator whenever a mic or WASAPI stream is active, and non-intrusive consent banner before meeting recording begins.
> 4. **Output concrete code tokens:**
>    - `/desktop/ui/theme/tokens.py` + `dark.qss` / `light.qss`
>    - `/mobile/lib/core/theme/app_theme.dart`
>
> #### Part B: Modular Plugin & Webhook Architecture (`/backend/app/services/plugins/`)
> Avoid insecure dynamic arbitrary-code execution in MVP. Design an event-driven, manifest-validated extension system:
> 1. **Plugin Manifest Schema (`plugin_manifest.json` validated via Pydantic):**
>    - `id`, `name`, `version`, `api_version` (`v1`), `events` (`transcript.completed`, `mom.generated`, `action_item.created`, `dictation.finalized`), `permissions` (strict allowlist: `read:transcript`, `read:mom`, `write:export`), `delivery_type` (`webhook | local_handler`), `config_schema`.
> 2. **Event Dispatcher (`event_bus.py`):**
>    - Asynchronous fire-and-forget dispatcher with HMAC-SHA256 webhook payload signing (`X-VoxNote-Signature`), 3x exponential backoff retry, and 5-second timeout so a slow integration never stalls core transcription.
>    - Enforce permission filtering: strip full transcript text from payloads if the plugin only has `read:mom` permission.
> 3. **Reference MVP Plugin Implementation:**
>    - Build ONE fully working built-in plugin: **Markdown / Obsidian Vault & Webhook Exporter** (automatically pushes formatted MoM + Action Items to a local folder or a user-configured Discord/Slack/VS Code webhook when `mom.generated` fires).
> 4. **Plugin Management API:**
>    - Endpoints to list, register/validate manifest, enable/disable, test-fire webhook, and view last 10 delivery logs.
>
> #### Deliverable
> Provide both the complete Design System token files (`dark.qss`, `app_theme.dart`) and the full Backend Plugin/Webhook system (`manifest.py`, `event_bus.py`, `router.py`, and the reference Markdown/Webhook plugin).

---

## 3. Recommended Build Order

1. **Prompt 1 + Prompt 2:** Get audio upload → 16 kHz normalization → Silero VAD → Faster-Whisper INT8 → JSON transcript working and benchmarked on your Ryzen 5 7520U before touching UI.
2. **Prompt 3:** Wire up the Context Manager, MoM structured JSON generator, and DOCX/PDF export on top of real transcripts from Step 1.
3. **Prompt 6 (Part A) + Prompt 4:** Build the PySide6 desktop app against the live local backend (test WASAPI loopback + `Ctrl+V` dictation injection early).
4. **Prompt 5:** Connect the Flutter Android client to your PC's local IP (`http://<LAN-IP>:8000`) to validate cross-platform access and foreground recording.
5. **Prompt 6 (Part B):** Add the Webhook/Plugin system and reference plugin once the end-to-end flow is rock solid.