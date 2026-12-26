# VoxNote AI — working prototype

Voice → transcript → minutes → export, plus dictation into any Windows app.
Backend is FastAPI; the desktop client is PySide6. One machine, local only.

## Run

```powershell
# once
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
python scripts\fetch_models.py        # downloads Whisper once (~150 MB)

# every time
.\run.ps1                             # backend on http://127.0.0.1:8000
.\run-desktop.ps1                     # desktop client (second terminal)
```

Prove the whole pipeline without a microphone (Windows speech synthesis → upload):

```powershell
python scripts\demo.py
```

API docs: http://127.0.0.1:8000/docs

## What works

| Flow | How |
| :--- | :--- |
| Record → transcript | `● Record` in the desktop app, stop, wait |
| Language | dropdown defaults to **Hinglish** (Hindi+English mixed, written in Latin script, e.g. `mera naam shivam hai`); **English** for English speech; **English (translate)** turns any language into English |
| Re-transcribe | select a meeting, choose a language above, click `Re-transcribe` (minutes are cleared because the transcript changed) |
| System audio | tick `Capture system audio` (WASAPI loopback; headphones help) |
| Voice typing | `Insert into active app` — clipboard swap, Unicode/Hinglish safe |
| Minutes | `Summary + minutes` — summary, overview, decisions, action items (offline extractive by default) |
| Fix names | seeded alias dictionary (`VoxNote`, `Wispr Flow`, `Shivam`, `FastAPI`…); add more via `POST /api/v1/dictionary` |
| Export | `Export MD` / `Export DOCX` |
| Search | search box hits titles + transcripts (SQLite FTS5 trigram) |
| Dictionary | `POST /api/v1/dictionary` improves prompting + fixes known terms |
| Delete | removes rows, FTS entries and audio files |

## Layout

```
backend/app/   config, db (sqlite+fts5), audio, asr, llm, service, export, api, main
desktop/       main (UI), capture (mic/loopback), injector (clipboard), api_client
scripts/       demo.py, fetch_models.py
```

Data lives in `backend/data/` unless `VOXNOTE_DATA_DIR` is set.

## Measured on this machine

Whisper `small` (default for English/translate), 64 s of real speech: **29.3 s warm,
RTF 0.46**, backend RSS **410 MB**. `base` is roughly 2× faster (232 MB) but mishears
brand names ("TECHXTREME" → "extreme", "Wispr Flow" → "whisper flow").
Use `tiny` only when speed beats accuracy.

Hinglish/Hindi uses `large-v3-turbo`, 29 s of speech: **55 s, RTF 1.86**, ~1.5 GB
on disk. `small` is 5× faster (RTF 0.37) but its Hindi is much worse
("hum log ne banaya" → "ham lon lon le bana"). `medium` was measured at RTF 7.6
and is unusable here. `large-v3-turbo` is the only local model that improved
Hindi; anything better needs a cloud ASR.

## Deliberate prototype cuts

No auth (loopback only), no ORM/Alembic (stdlib `sqlite3`), no PDF (ReportLab
cannot shape Devanagari), no live WebSocket transcription, no speaker
diarisation, no mobile client, no dictionary editor UI. Each is marked with a
`shortcut:` comment at the point where it matters. Sequence and upgrade paths:
`docs/VoxNote_Prototype_Spec.md`.

The offline summary is **extractive** (it selects the most informative
sentences, it does not rewrite them). Set `LLM_PROVIDER=openai` + `LLM_API_KEY`
for an abstractive summary. Alias repair is literal, so unheard variants must
be added to the dictionary.

## Settings

Copy `backend/.env.example` to `backend/.env`.
`ASR_MODEL_SIZE=tiny|base|small` (used for English and translation).
`ASR_MODEL_HINGLISH` picks the model for Hinglish/Hindi — defaults to `ASR_MODEL_SIZE`;
set it to `large-v3-turbo` for better Hindi accuracy (bigger download, slower).
`DEFAULT_LANGUAGE=hinglish|english|translate`. Hinglish decodes Hindi then romanises it,
so it is slower than English. English/translate can only output English — other targets need an LLM.
`LLM_PROVIDER=heuristic|openai` (openai needs
`LLM_API_KEY`; any OpenAI-compatible `LLM_BASE_URL` works).
