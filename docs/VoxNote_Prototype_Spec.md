# VoxNote AI — Final Prototype Specification (v3)

**Purpose:** single source of truth to build a demonstrable prototype.
**Supersedes:** `voxnote_ai_engineering_prompts_audit.md` (v1) and `voxnote_ai_engineering_prompts_audit (1).md` (v2).
**Base document:** `VoxNote_AI_Project.md` (scope, objectives, privacy intent) — kept as-is.
**Target machine:** Windows, AMD Ryzen 5 7520U (4C/8T, no CUDA), 16 GB RAM, Python 3.12.5, no ffmpeg installed, no Flutter installed.

**How to use this file:** hand Sections 4–7 to your coding assistant prompt by prompt. Section 1 lists exactly what changes versus the existing documents; Section 8 is the build order and the demo that proves each stage works.

---

## 1. Delta vs. existing documents (what to change, and why)

| # | Issue in current docs | Change / addition | Why it blocks the prototype |
| :-- | :--- | :--- | :--- |
| 1 | Two audit files (v1, v2) with conflicting details (e.g. `Semaphore(1)` vs `ASRJobQueue`, 13 drawer items vs consolidated) | Keep **v2** as the base and delete v1 from the repo; this file overrides both | Two conflicting instruction sets produce inconsistent code |
| 2 | Prototype covers backend + desktop + Android at once | **P0 = backend + Windows desktop only.** Mobile becomes P1 "upload-only" (see §2) | 3 clients in one academic prototype is not finishable; Flutter is not even installed |
| 3 | Transcription is only specified over WebSocket | Add **`POST /api/v1/dictation/transcribe`** (multipart, returns `202` + `meeting_id`) | Stage-1 checkpoint ("upload audio → transcript") cannot be met with WS alone |
| 4 | No owner/lifecycle for a WS session; unclear who writes `TranscriptSegment` | WS `start` creates a `Meeting` (`kind=dictation\|meeting`) or attaches to an existing `meeting_id`; `final` events are persisted server-side; `stop` marks `completed`/`failed` | Otherwise transcripts are lost on disconnect and the DB fills with orphans |
| 5 | `User.password_hash` exists but **no auth endpoints are specified**; `LOCAL_SINGLE_USER_MODE` refuses non-loopback hosts while mobile needs LAN access | Add `POST /auth/login`, `GET /auth/me`, `DELETE /auth/me` + a seed script. Rule: desktop demo = single-user loopback; LAN/mobile demo = `LOCAL_SINGLE_USER_MODE=false`, `HOST=0.0.0.0`, JWT from login | The two requirements directly contradict each other; without a rule the app either refuses to boot or cannot be reached from a phone |
| 6 | Assumes a cloud LLM API key is available | Add **`StubLLMProvider`** (`LLM_PROVIDER=stub`) and **`HeuristicMoMProvider`** (regex/timestamp-based MoM, no model) | A demo must not depend on paid API keys, internet, or sending transcripts to a third party |
| 7 | PDF export via ReportLab | **P0 = DOCX + Markdown.** PDF only via Qt `QTextDocument.printToPdf()` on desktop (or defer) | ReportLab cannot shape Devanagari/Hindi conjuncts — Hindi PDFs render broken in the viva demo |
| 8 | FTS5 with default `unicode61` tokenizer | `transcript_fts` uses **`tokenize='trigram'`** | `unicode61` splits Hindi poorly and gives no substring search; trigram fixes both (cost: larger index) |
| 9 | Dual-channel interleaved WAV with clock-synced zero padding | **Record two separate mono WAVs** (`mic.wav`, `system.wav`) per meeting, upload both against one `meeting_id`, merge segments by start offset | Interleaving two independent audio devices is the single hardest bug in Prompt 4; separate files removes clock-drift padding from P0 entirely |
| 10 | No first-run model download plan | `scripts/fetch_models.py` downloads Whisper + Silero into `./models`; set `HF_HOME`, then `HF_HUB_OFFLINE=1` | First run otherwise stalls for ~10–20 min mid-demo, or fails offline |
| 11 | Partials and finals share the single ASR worker with no priority | Rule: **partials are skipped whenever `queue_depth > 0`**; only finals enqueue | On 4 cores, partials starve finals and latency spirals in long meetings |
| 12 | No bounded WebSocket buffers | Cap per-session ring buffer at **60 s**; on overflow drop oldest and emit `OVERFLOW` status | Unbounded buffers OOM a 1-hour meeting |
| 13 | "PyAV **or** ffmpeg-python" left open | **PyAV only** (wheels bundle FFmpeg); never shell out | ffmpeg is not installed on the target machine; shelling out is also an injection surface |
| 14 | Android client assumed to reach the backend over LAN | Add `network_security_config.xml` (or `android:usesCleartextTraffic="true"` for debug) | Android 9+ blocks plain HTTP — the phone cannot talk to `http://<LAN-IP>:8000` at all |
| 15 | No reference audio or quality measurement | `tests/fixtures/audio/` + `expected/*.txt` + `scripts/benchmark_asr.py` printing RTF **and WER** | "Transcription quality" claims in the report are otherwise unverifiable |
| 16 | No run/install path | `.env.example`, `requirements.txt` (pinned at install, then `pip freeze`), `scripts/dev.ps1`, `README.md` run steps | The prototype must start with two commands on a clean machine |
| 17 | Consent is a "banner" with no record | Add `Meeting.consent_ack_at` + a blocking consent checkbox before meeting recording; require the visible indicator in acceptance tests | Recording people without recorded consent is both a legal and a viva-ethics failure |
| 18 | No way to test live WS without Flutter | Add `tools/ws_test.html` (one file, no build step) | Keeps mobile off the critical path — desktop is already the WS client |
| 19 | PyAudioWPatch availability on cp312 unverified | 30-minute spike **before** desktop work; fallback `soundcard` for loopback + `sounddevice` for mic | If no cp312 wheel exists, the whole desktop meeting-capture plan changes |
| 20 | No timeboxing | Sprint map with a demoable checkpoint per week (§8) | An unbounded plan is how the prototype never ships |

**Delete from v1 after merging:** the `Semaphore(1)`-only queue description, ReportLab PDF as a P0 requirement, `pyautogui` keystroke injection, the 13-item mobile drawer.

---

## 2. Locked prototype scope

### P0 — must work for the demo
1. Backend boots on `127.0.0.1:8000`, `/api/v1/health` green, SQLite WAL + FTS5 search working.
2. Upload `.wav`/`.m4a` → timestamped transcript, saved, searchable.
3. Desktop: record mic → transcribe → **insert into Notepad/VS Code** via safe clipboard swap.
4. Meeting: mic + system audio captured as two files → merged timestamped transcript with `You` / `Remote` labels, consent acknowledged.
5. MoM: overview, discussion points, decisions, action items with **verbatim `evidence_text` + `timestamp_ref`**, `needs_review` on anything uncertain.
6. Export DOCX + Markdown; delete meeting removes rows **and** audio files.
7. Dictionary + pending-correction approval, applied deterministically before the LLM.
8. One webhook plugin (`mom.generated` → local Markdown folder / webhook), permission-filtered and HMAC-signed.

### P1 — only after P0 demo passes
Mobile Flutter client: login over LAN, record `.m4a`, upload with `client_idempotency_key`, read Library + MoM. No live WS on mobile.

### Explicitly out of the prototype
Speaker diarisation (`pyannote`), native Zoom/Meet/Teams bots, iOS, CRDT multi-device sync, arbitrary plugin code execution, resumable chunked uploads, PyInstaller packaging, token refresh/rotation, rate limiting, Docker/Kubernetes.

---

## 3. Locked technical decisions

| Area | Decision |
| :--- | :--- |
| Backend | FastAPI + async SQLAlchemy 2.0 + Alembic + Pydantic v2 + `aiosqlite` |
| ASR | `faster-whisper`, `device="cpu"`, `compute_type="int8"`, `cpu_threads=4`, `num_workers=1`, model `base` (env: `tiny\|base\|small`) |
| ASR scheduling | one `ASRJobQueue` (`asyncio.Queue(maxsize=10)`) + single-worker `ThreadPoolExecutor`; `503 ASR_QUEUE_FULL` + `Retry-After: 5` when full |
| VAD | Silero VAD **ONNX** via `onnxruntime` (do not install PyTorch); 600 ms trailing silence, 15 s hard cap, 0.5 s overlap |
| Audio contract | in: `.wav .mp3 .m4a .ogg .flac .webm`, ≤ 200 MB; internal: **16 kHz mono float32**; reject 0-byte/unreadable/< 0.2 s → `422 AUDIO_INVALID` |
| Decoding | PyAV (`av`) only |
| DB | SQLite, `journal_mode=WAL`, `foreign_keys=ON`, `synchronous=NORMAL`, UUID PKs, UTC |
| LLM | `LLMProvider` interface: `stub` (default), `openai_compatible`, `ollama` (off by default) |
| Desktop | PySide6 + `qasync`; `PyAudioWPatch` for capture; `keyring` for tokens; `pywin32` for clipboard/SendInput |
| Export | DOCX (`python-docx`) + Markdown; PDF optional via Qt |
| Packaging | run from venv for the prototype; no installer |

RAM budget: idle < 300 MB; Whisper `base` INT8 + Silero ONNX < 1.2 GB; ASR RTF ≤ 0.5× on this CPU (10 s audio in ≤ 5 s).

---

## 4. Repository layout

```text
voxnote/
├─ backend/
│  ├─ app/
│  │  ├─ api/v1/{auth,dictation,meetings,transcripts,mom,dictionary,corrections,plugins,export,ws}.py
│  │  ├─ core/{config,security,errors,logging}.py
│  │  ├─ db/{session,models,fts}.py
│  │  ├─ schemas/*.py
│  │  └─ services/
│  │     ├─ audio/{normalizer,vad}.py
│  │     ├─ asr/{queue,service,providers}.py
│  │     ├─ llm/{providers,mom_service,heuristic_mom}.py
│  │     ├─ context/{manager,corrections}.py
│  │     ├─ export/exporter.py
│  │     └─ plugins/{manifest,event_bus,handlers/markdown_export}.py
│  ├─ alembic/ , tests/ , requirements.txt , .env.example
├─ desktop/  (ui/views, ui/widgets, ui/theme, services/{audio,hotkey,injector,api_client}.py)
├─ mobile/   (P1)
├─ tools/ws_test.html
├─ scripts/{dev.ps1,fetch_models.py,seed_demo.py,benchmark_asr.py}
├─ docs/{api.md,benchmarks.md}
└─ README.md
```

Rules: FastAPI is the **only** process that touches SQLite or the audio store. Clients never read `voxnote.db` or files directly.

---

## 5. Data model (final for P0)

Keep the v2 entities. Additions only:

| Table | Add | Why |
| :--- | :--- | :--- |
| `Meeting` | `kind` (`dictation \| upload \| meeting`) | one entity serves dictation, uploads and meetings — no separate job table |
| `Meeting` | `consent_ack_at` (nullable UTC) | required for `kind=meeting` |
| `Meeting` | `error_code`, `error_message` | UI shows why processing failed |
| `Recording` | `channel` (`mic \| system \| upload`) | two files per meeting, labelled `You` / `Remote` |
| `TranscriptSegment` | `channel` (nullable) | survives merge and transcript edits |

Status enum (one enum everywhere): `recording → uploading → processing → completed | failed`. `pending_upload` is client-local only.

Search: `transcript_fts` over `COALESCE(edited_text, raw_text)` with `tokenize='trigram'`, `meeting_fts` over `Meeting.title`, both kept in sync by `AFTER INSERT/UPDATE/DELETE` triggers, including on cascade delete.

---

## 6. API contract (P0)

Base `/api/v1`. Every error body:

```json
{"error":{"code":"ASR_QUEUE_FULL","message":"Transcription queue is at capacity. Retry shortly.","details":{},"request_id":"uuid4"}}
```

| Method | Path | Notes |
| :--- | :--- | :--- |
| POST | `/auth/login` | `{email,password}` → `{access_token,expires_in}` |
| GET | `/auth/me` | profile |
| DELETE | `/auth/me` | deletes user, meetings, audio files, FTS rows |
| POST | `/dictation/transcribe` | multipart `file`, `language`, `writing_style` → `202 {meeting_id,status}` |
| GET | `/meetings` | `?q=&kind=&status=&from=&to=&limit=&offset=` (FTS when `q`) |
| GET | `/meetings/{id}` | meeting + segments + summary + action items |
| PATCH | `/meetings/{id}` | rename / retitle |
| DELETE | `/meetings/{id}` | rows + FTS + audio files, atomic |
| POST | `/meetings/{id}/recordings` | multipart, `channel=mic\|system`, `client_idempotency_key` |
| PATCH | `/meetings/{id}/segments/{seg}` | transcript edit → triggers `record_user_edit` |
| POST | `/meetings/{id}/mom` | generate/regenerate → structured MoM |
| GET | `/meetings/{id}/export?format=docx\|md` | file download |
| GET/POST/PATCH/DELETE | `/dictionary`, `/dictionary/{id}` | personal vocabulary |
| GET | `/corrections/pending` | `frequency>=2` and unapproved |
| POST | `/corrections/{id}/approve` \| `/reject` | explicit user decision |
| GET/POST/PATCH | `/plugins`, `/plugins/{id}/enable`, `/plugins/{id}/test-fire` | plus `GET /plugins/{id}/deliveries` |
| GET | `/health` | RAM (`psutil`), CPU, DB, ASR state, `queue_depth`, `active_job_id` |

WebSocket `/api/v1/ws/transcribe?session_id=&mode=dictation|meeting&meeting_id=`

- Client: JSON config (`sample_rate`, `channels`, `language`, `enable_partials`) → binary PCM16 → `{"event":"stop"}`.
- Server: `{"type":"status","state":"listening|queued|transcribing","queue_depth":n}`, `{"type":"final","segment":{"start_sec","end_sec","speaker_label","text","confidence"},"latency_ms":n}`, `{"type":"partial","text":...}` (dictation only, ≤ 1 per 2 s, dropped when queue busy), `{"type":"error","code","message"}`.
- `finally`: cancel tasks, free buffers, mark meeting `completed`/`failed`.

Auth rule: `LOCAL_SINGLE_USER_MODE=true` requires loopback `HOST` (refuse to boot otherwise) and bypasses JWT only — never file validation, Pydantic validation, or plugin permissions.

---

## 7. Processing flows

**Dictation (desktop):** mic 16 kHz mono PCM16 → on stop, POST WAV → normalize → VAD → queue → segments → dictionary/correction pass → optional LLM clean-up → save → clip → clipboard swap insert.

**Upload:** multipart → validate type/size/duration → save as UUID under `STORAGE_DIR/{user}/{meeting}/` → `processing` → normalize → VAD → ASR (speaker `Speaker`) → segments → `completed`.

**Meeting:** both recorders start together, two mono WAVs written continuously; on stop, upload `mic.wav` (`You`) then `system.wav` (`Remote`) against the same `meeting_id`; the queue serialises them; segments merged chronologically by start offset; `system` missing → mono `You` fallback with a warning.

**MoM:** build timestamped transcript (`[HH:MM:SS] text`); if > 6,000 tokens, map-reduce in ~15-minute chunks keeping verbatim timestamps and evidence quotes; strict Pydantic output; anything unsupported → `null` + `needs_review: true`; persist; fire `mom.generated`.

**Non-negotiables:** never log transcript text, audio bytes, or secrets; every decision/action item carries `evidence_text`; unknown owner/deadline = `null`; consent recorded; recording indicator visible while any stream is active; webhook SSRF guard (https only, no private/loopback unless `ALLOW_LOCAL_WEBHOOKS=true`); local export paths resolved and rejected on traversal.

---

## 8. Build order, checkpoints, and the demo

| Sprint | Work | Pass checkpoint |
| :--- | :--- | :--- |
| **0 (1–2 days)** | venv on Python 3.12, install/pin deps, `fetch_models.py`, **spikes: PyAudioWPatch wheel, `av` decode, Silero ONNX, Whisper `base` RTF on one sample** | one script prints RTF and RAM for a 60 s clip; loopback device opens |
| **1 (week 1)** | Prompt 1 + dictation REST + upload → VAD → ASR → transcript; FTS5; health; login/seed | `curl` upload of `.m4a` and dual WAV returns timestamped transcript; restart → data still searchable |
| **2 (week 2)** | Prompt 4 desktop: record, floating pill, tray indicator, clipboard-swap insert, settings | dictating into Notepad and VS Code works, Hinglish included, UI never freezes |
| **3 (week 3)** | Prompt 3: dictionary, corrections approval, MoM (stub + cloud), DOCX/MD export, Library screen | real meeting transcript → MoM with `evidence_text`/`needs_review`; DOCX opens with Devanagari intact |
| **4 (week 4)** | Prompt 2: WS live transcription, queue priority, two-file meeting capture, consent gate | 10-minute meeting streams finals live, reconnect works, disconnect frees buffers, tray indicator on |
| **5 (optional)** | Prompt 5 mobile upload-only + Prompt 6B webhook plugin | phone uploads over LAN without duplicate meetings; plugin writes Markdown + signed webhook |

**Demo script (what the viva shows):** upload a real Hinglish meeting recording → transcript with timestamps → MoM with flagged uncertainty → export DOCX → then live: hotkey, dictate into VS Code, start a meeting with mic + system audio, watch finals appear, show consent record, show search by a spoken phrase, delete it and show the audio file is gone.

**Definition of done:** the 10-step demo runs twice in a row without a manual DB edit or restart.

---

## 9. Machine-specific setup notes

- `py -3.12 -m venv .venv` (only 3.12 installed). Pin deps with `pip freeze` on day one.
- **No system ffmpeg** — rely on `av` wheels; do not add an ffmpeg install step.
- **No Flutter** — mobile is P1; do not let it block the desktop demo.
- Set `HF_HOME=./models`; run `fetch_models.py` once; then `HF_HUB_OFFLINE=1` for demos.
- Silero: download `silero_vad.onnx` directly and use `onnxruntime` — the `silero-vad` pip package pulls torch (~2 GB).
- `.env.example`: `ENV, HOST, PORT, LOCAL_SINGLE_USER_MODE, DATABASE_URL, STORAGE_DIR, ASR_MODEL_SIZE, LLM_PROVIDER, LLM_API_KEY, LLM_BASE_URL, ALLOW_LOCAL_WEBHOOKS, HF_HOME`.
- `scripts/dev.ps1`: activate venv → Alembic upgrade → uvicorn `--reload` → optional desktop launch.
- Two commands on a clean machine: `.\scripts\dev.ps1` and `python -m desktop`.

---

## 10. Risks that actually bite this prototype

| Risk | Trigger | Mitigation |
| :--- | :--- | :--- |
| No `PyAudioWPatch` wheel for cp312 | Sprint 0 spike | fallback `soundcard` (loopback) + `sounddevice` (mic); worst case mic-only meeting |
| WASAPI loopback returns silence | headphones on / no playback | users must play audio through the default device; detect all-zero stream and warn |
| Whisper `base` mangles Hinglish | demo recording | try `small` and measure RTF; keep dictionary `initial_prompt`; document the limit honestly in the report |
| 4-core CPU cannot keep up live | 2× ASR + UI | finals-only, 15 s cap, 600 ms silence, partials disabled by default |
| LLM invents owners/deadlines | MoM demo | evidence quotes + `needs_review` + stub provider for offline demo |
| Hindi PDF garbled | export demo | DOCX/MD in P0; PDF via Qt only |
| Mobile can't reach backend | LAN test | `HOST=0.0.0.0`, cleartext config, firewall rule, JWT login |
| Scope creep back to 3 clients | mid-project | P0 list in §2 is the contract |

---

## 11. Testing bar (prototype-level, not exhaustive)

Unit: normalizer rejects corrupt/empty/short audio; VAD chunk boundaries + overlap dedupe; queue backpressure returns `503`; FTS5 triggers on insert/edit/delete/rename; MoM schema rejects invented owners; SSRF guard blocks `10.0.0.0/8` and `http://`; HMAC signature verifies.
Integration: upload WAV → transcript persisted and searchable; two-channel merge orders by offset; delete removes files.
Script: `benchmark_asr.py --file sample.wav` prints duration, inference time, RTF, RAM delta, and WER against `expected.txt`.

---

## 12. Deliberately skipped

iOS, diarisation, meeting-platform bots, arbitrary plugin code, multi-device sync, resumable uploads, refresh tokens/rate limiting, Docker, installer packaging, ReportLab Hindi PDF.

**Risk you must know:** the P0 plan drops three things the original documents promised as product features — mobile at launch, PDF export as specified, and interleaved dual-channel audio. If your guide expects any of those in the prototype, promote them from P1 now, not in week 4.
