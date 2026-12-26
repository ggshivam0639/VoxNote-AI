# VoxNote AI

## AI-Powered Voice Typing, Live Meeting Assistant, and Integration Platform

**Project Type:** MCA Project\
**Student:** Shivam Gupta\
**Roll Number:** 26MCA034\
**Institution:** GNIMS\
**Academic Year:** 2026--2027\
**Batch:** 2026--2028\
**Project Guide:** Suraj Karnal Sir\
**Initial Platforms:** Windows Desktop and Android Mobile\
**Future Platform:** iOS

------------------------------------------------------------------------

## 1. Project Overview

VoxNote AI is a cross-platform voice productivity application. It
converts spoken words into text, helps users capture and understand
meetings, generates structured Minutes of Meeting (MoM), and connects
with supported applications through APIs and plugins.

The product will have two user-facing applications:

-   **Desktop application:** advanced voice typing, supported
    system-audio capture, meeting transcription, transcript editing,
    exports, and plugin management.
-   **Mobile application:** microphone-based voice typing, audio
    recording and upload, live transcription where supported, meeting
    summaries, and access to saved notes.

Both clients will use a shared backend and common AI services. This
avoids duplicating AI logic and provides a foundation for synchronizing
meetings and preferences between devices.

The first release will focus on a reliable Minimum Viable Product (MVP).
Advanced integrations, highly accurate speaker identification,
whisper-level speech recognition, and large-scale cloud infrastructure
are future enhancements.

## 2. Problem Statement

People often need to type notes while listening to meetings, lectures,
discussions, or their own thoughts. Manually typing everything can be
slow and distracting. Meeting recordings can also be difficult to review
because users must listen again to find decisions, important discussion
points, and tasks.

VoxNote AI aims to provide one platform for voice input, transcription,
meeting notes, searchable history, and integrations, while keeping the
interface simple and managing processing resources carefully.

## 3. Aim

To design and develop a cross-platform AI-powered voice assistant that
converts speech into text, assists with meeting transcription and
minutes, and provides an extensible integration system for supported
applications.

## 4. Objectives

1.  Build desktop and mobile applications with a consistent product
    experience.
2.  Record audio from supported microphones and process uploaded audio
    files.
3.  Convert speech into text using an Automatic Speech Recognition (ASR)
    engine.
4.  Display transcription progressively where streaming processing is
    supported.
5.  Generate meeting summaries, decisions, discussion points, and action
    items.
6.  Preserve timestamps and speaker labels when supported by the
    selected processing pipeline.
7.  Allow users to edit, search, save, and export transcripts and
    meeting notes.
8.  Provide personal vocabulary and writing-style preferences.
9.  Create a shared backend API for both applications.
10. Provide an extensible plugin and integration architecture.
11. Protect recordings and transcripts through clear permissions,
    privacy controls, and retention settings.
12. Measure and improve latency, memory use, CPU use, and transcription
    quality.

## 5. Target Platforms

### 5.1 Windows Desktop

**Recommended framework:** Python + PySide6.

The desktop application will support:

-   Voice typing into supported desktop applications.
-   Global keyboard shortcuts for starting and stopping dictation.
-   Microphone recording.
-   System-audio capture on supported Windows configurations using an
    appropriate audio interface such as WASAPI loopback.
-   Live meeting transcription.
-   Transcript editing and meeting-minute generation.
-   Document export.
-   Integration and plugin management.

Suggested desktop navigation:

-   Dashboard
-   Voice Typing
-   Live Meeting
-   Transcripts
-   Meeting Notes
-   Personal Dictionary
-   Integrations & Plugins
-   Analytics / Performance
-   Settings & Privacy

### 5.2 Android Mobile (iOS later)

**Recommended framework:** Flutter + Dart.

The mobile application will support:

-   Microphone-based voice recording.
-   Voice-to-text.
-   Recording and uploading audio files.
-   Live or near-live transcription where supported.
-   Meeting summaries and notes.
-   Meeting history and search.
-   Editing and exporting notes.
-   Synchronization through the shared backend.

Suggested bottom navigation:

-   Home
-   Voice
-   Meetings
-   History
-   Settings

Suggested navigation drawer:

-   Dashboard
-   My Transcripts
-   Meeting History
-   Saved Notes
-   My Documents
-   Personal Dictionary
-   AI Writing Styles
-   Integrations & Plugins
-   Usage & Performance
-   Settings
-   Privacy & Permissions
-   Help & Support
-   About VoxNote AI

**Mobile limitation:** Android and iOS restrict how applications capture
audio produced by other applications. Microphone recording and uploaded
audio should be implemented first. System-audio or in-call capture must
be investigated separately for each operating system and target app.
Universal Zoom, Meet, or Teams audio capture on mobile must not be
promised.

## 6. Core Modules and Features

### Module 1: Voice Typing

-   Start and stop dictation using an accessible control.
-   Capture microphone audio with user permission.
-   Convert speech into text.
-   Apply punctuation and basic formatting.
-   Offer optional text refinement and writing styles.
-   Maintain a personal dictionary for names and technical vocabulary.
-   Insert text into supported desktop applications.
-   Provide editable output and correction history.

### Module 2: Audio Capture and Processing

-   Capture microphone input.
-   Support audio-file upload.
-   On supported desktop configurations, capture system output audio
    using Windows WASAPI loopback.
-   Detect speech and silence using Voice Activity Detection (VAD).
-   Split audio into manageable chunks.
-   Handle recording errors and interruptions.
-   Display recording status clearly.

### Module 3: Speech-to-Text (ASR)

-   Use Faster-Whisper as the initial speech-recognition option.
-   Start with smaller model sizes and CPU-friendly settings during
    development.
-   Support language selection where available.
-   Evaluate English and Hindi-English mixed speech.
-   Use vocabulary hints or post-processing where supported.
-   Display partial results only when the selected pipeline supports
    streaming or incremental transcription.

### Module 4: Live Meeting Assistant

-   Start, pause, resume, and stop a meeting recording.
-   Capture supported microphone and system audio sources.
-   Display transcript text with timestamps.
-   Display speaker labels when diarisation is enabled and available.
-   Allow transcript editing.
-   Save the recording and transcript.
-   Generate meeting minutes after or during processing, depending on
    implementation.

### Module 5: AI Meeting Minutes (MoM)

Generate a structured meeting document containing:

-   Meeting title and date, when available.
-   Short meeting overview.
-   Main discussion points.
-   Decisions made.
-   Action items.
-   Owners and deadlines only when explicitly stated or reliably
    identified.
-   Follow-up points.
-   Timestamped transcript.

The application must not invent task owners, deadlines, decisions, or
speaker identities. Unclear information should be marked for user
review.

### Module 6: Personalization and Context Manager

Store and select useful context, such as:

-   Personal vocabulary.
-   Preferred writing style.
-   Frequently used names and technical terms.
-   Current application or task context, when available and permitted.
-   Recent relevant corrections.
-   Meeting-specific context.

The Context Manager should select only relevant information for a
processing request. It should not send the user's entire history to the
LLM by default.

### Module 7: Correction Learning

-   Allow users to correct transcription output.
-   Store original and corrected text when the user permits it.
-   Identify repeated vocabulary corrections.
-   Apply corrections only in suitable contexts.
-   Provide controls to review or delete learned preferences.

A correction history is not automatically model training. Initial
personalization can use dictionaries, rules, and selected context
without training a new model.

### Module 8: Integrations and Plugin System

The integration architecture should allow supported external services
and developer-created extensions to communicate with VoxNote.

Planned building blocks:

-   FastAPI-based integration API.
-   REST endpoints for standard requests.
-   WebSockets for live events and transcription updates.
-   Webhooks for outgoing event notifications.
-   Plugin registration and configuration.
-   Enable/disable controls.
-   Plugin permissions and lifecycle handling.
-   Versioned plugin interface or SDK.
-   Validation of plugin manifests and inputs.

Potential integrations to investigate:

-   Zoom
-   Google Meet
-   Microsoft Teams
-   Visual Studio Code
-   Other services with suitable APIs or supported operating-system
    integration methods

Each third-party integration depends on the provider's current APIs,
permissions, authentication, approval requirements, terms, and possible
charges. Do not assume every service exposes raw meeting audio or
unrestricted real-time access.

### Module 9: History, Search, and Export

-   Save recordings, transcripts, and generated notes.
-   Search meeting titles and transcript text.
-   Filter by date or type.
-   Edit and rename saved meetings.
-   Export notes to PDF or DOCX.
-   Allow users to delete recordings and related data.
-   Provide retention and storage controls.

### Module 10: Settings, Privacy, and Performance

-   Microphone permissions and device selection.
-   Language and transcription preferences.
-   AI provider/model settings.
-   Writing style and personal dictionary.
-   Theme and accessibility settings.
-   Recording retention and deletion.
-   Local/cloud processing preferences.
-   Usage and performance information.
-   Error reporting and diagnostics with user control.

## 7. Recommended Technology Stack

  -----------------------------------------------------------------------
  Layer                   Technology              Purpose
  ----------------------- ----------------------- -----------------------
  Desktop UI              Python + PySide6        Windows desktop
                                                  interface

  Mobile UI               Flutter + Dart          Android first; possible
                                                  iOS later

  Backend API             Python + FastAPI        Shared application
                                                  services

  API validation          Pydantic                Validate requests and
                                                  data

  Speech recognition      Faster-Whisper          Convert audio into text

  Audio capture           Platform-specific audio Capture
                          libraries               microphone/system audio
                                                  where permitted

  Desktop system audio    Windows WASAPI loopback Capture supported
                                                  Windows playback audio

  Voice activity          Silero VAD (optional)   Detect speech segments
  detection                                       

  AI summaries            LLM through selected    Generate summaries and
                          API or local runtime    MoM

  Database                SQLite initially;       Store users, meetings,
                          PostgreSQL later        transcripts, and
                                                  settings

  Live communication      WebSockets              Send incremental
                                                  updates

  Authentication          Secure sessions/tokens; Authenticate users and
                          OAuth where required    integrations

  Document export         python-docx and         Create DOCX and PDF
                          ReportLab               

  Version control         Git                     Track source code
                                                  changes
  -----------------------------------------------------------------------

This stack is a proposal and can be adjusted after a small technical
prototype. Avoid introducing every tool at the beginning.

## 8. High-Level Architecture

``` text
                 VOXNOTE AI CLIENTS
          +-------------------------------+
          |                               |
   +-------------+                 +-------------+
   | Desktop App |                 | Mobile App  |
   |  PySide6    |                 |   Flutter   |
   +------+------+                 +------+------+
          |                               |
          +---------------+---------------+
                          |
                  REST API / WebSocket
                          |
                 +--------v--------+
                 |  FastAPI Backend|
                 +--------+--------+
                          |
          +---------------+----------------+
          |               |                |
   +------v------+ +------v------+ +--------v-------+
   | Audio       | | AI / ASR    | | Context        |
   | Processing  | | Services    | | Manager        |
   +-------------+ +------+------+ +----------------+
                          |
                   +------v------+
                   | LLM Service |
                   | MoM / Format|
                   +------+-----+
                          |
                   +------v------+
                   | Database    |
                   | SQLite /    |
                   | PostgreSQL  |
                   +-------------+

             +--------------------------+
             | Integration / Plugin API |
             +--------------------------+
```

### Processing workflow

1.  The user starts dictation or meeting recording.
2.  The client requests required permissions and captures audio.
3.  Audio is processed in chunks or uploaded as a recording.
4.  VAD may identify speech segments and reduce unnecessary silence
    processing.
5.  The ASR engine converts speech into text.
6.  The Context Manager selects relevant vocabulary and context.
7.  The LLM optionally formats text or generates meeting minutes.
8.  Results are saved in the database.
9.  The client displays the transcript and generated notes.
10. The user can edit, search, export, or delete the result.

## 9. Performance and Resource Optimization

The initial development machine has 16 GB RAM and an AMD Ryzen 5 7520U
processor. The project should be designed to work within practical
hardware limits.

Initial engineering principles:

1.  Start with smaller speech-recognition models.
2.  Evaluate CPU INT8 inference where supported.
3.  Avoid loading multiple large models simultaneously.
4.  Load models once and reuse them where practical.
5.  Process audio in manageable chunks.
6.  Use VAD to avoid processing long periods of silence unnecessarily.
7.  Use asynchronous API operations for tasks that should not block the
    UI.
8.  Use background workers or a task queue for longer jobs when needed.
9.  Keep prompts concise and include only relevant context.
10. Store reusable preferences and vocabulary separately from full
    transcripts.
11. Cache only safe, reusable results.
12. Measure actual RAM, CPU, latency, and transcription quality before
    optimizing.

### Important performance distinctions

-   **RAM usage:** memory occupied by the application, audio buffers,
    and loaded models.
-   **Context window:** amount of text/token information an LLM can
    process in a request.
-   **Latency:** time taken to produce a result.
-   **Throughput:** how much work the system can process over time.

Reducing context tokens does not automatically reduce the RAM occupied
by a speech model. These need separate measurements and optimizations.

### Local, cloud, and hybrid processing

Keep the AI engine behind a clear service interface so processing can be
moved later.

-   **Local processing:** better offline potential and more direct
    control over data, but limited by user hardware.
-   **Cloud processing:** can use more powerful compute, but needs
    internet access and introduces hosting, privacy, and operating
    costs.
-   **Hybrid processing:** can use local processing for suitable tasks
    and cloud processing for heavier tasks, with clear user consent and
    configuration.

Do not upload recordings to a cloud service without informing the user
and obtaining the required permission.

## 10. User Interface Plan

### Mobile dashboard

Primary actions:

-   Voice Typing
-   New Meeting
-   Upload Audio
-   Quick Notes

Other elements:

-   Recent activity.
-   Recent meeting summaries.
-   Recording status.
-   Search.
-   Notifications, if required.

### Desktop dashboard

Primary navigation:

-   Dashboard
-   Voice Typing
-   Live Meeting
-   Transcripts
-   Meeting Notes
-   Personal Dictionary
-   Integrations & Plugins
-   Analytics / Performance
-   Settings & Privacy

Desktop-specific controls:

-   Global hotkey.
-   Floating recording widget.
-   Microphone and supported system-audio source selection.
-   Active application/text insertion settings.
-   Advanced integration and developer settings.

### Design principles

-   Modern, minimal interface.
-   Dark and light themes.
-   Clear recording indicator.
-   Large and accessible recording controls.
-   Avoid overcrowding the home screen.
-   Keep frequent actions visible.
-   Put advanced settings in a separate section.
-   Use consistent colors, icons, spacing, and terminology across
    platforms.

## 11. Initial Data Model

The following entities are a starting proposal, not a final database
schema.

  -----------------------------------------------------------------------
  Entity                              Example fields
  ----------------------------------- -----------------------------------
  User                                id, email, display_name, created_at

  Meeting                             id, user_id, title, started_at,
                                      ended_at, status

  Recording                           id, meeting_id, file_location,
                                      duration, source_type

  TranscriptSegment                   id, meeting_id, start_time,
                                      end_time, speaker_label, text,
                                      confidence

  MeetingSummary                      id, meeting_id, overview,
                                      discussion_points, decisions

  ActionItem                          id, meeting_id, task, owner,
                                      deadline, status

  DictionaryEntry                     id, user_id, term, preferred_form

  Correction                          id, user_id, original_text,
                                      corrected_text, context

  Plugin                              id, name, version, enabled,
                                      permissions

  UserPreference                      id, user_id, setting_key,
                                      setting_value
  -----------------------------------------------------------------------

Authentication tokens and API keys must be stored securely, not as plain
text.

## 12. Privacy, Consent, and Security

-   Show a clear recording indicator.
-   Ask for microphone and other required permissions.
-   Inform participants and obtain appropriate consent before recording
    meetings.
-   Follow applicable laws and meeting-platform terms.
-   Use HTTPS for network communication.
-   Authenticate API requests.
-   Validate and limit uploaded file types and sizes.
-   Restrict plugin permissions.
-   Protect API keys and OAuth tokens.
-   Provide deletion controls for recordings, transcripts, and account
    data.
-   Define retention periods.
-   Avoid logging sensitive audio or transcript content unnecessarily.
-   Make cloud processing optional and transparent where possible.

## 13. Development Roadmap

The stages below are milestones, not fixed deadlines.

### Phase 1 -- Foundation and prototype

-   Set up Git repository and project structure.
-   Learn required Dart and Flutter basics.
-   Set up the Python backend.
-   Build a microphone recording prototype.
-   Test Faster-Whisper on sample recordings.
-   Return transcription results through an API.

**Deliverable:** A basic client sends audio to the backend and displays
the resulting text.

### Phase 2 -- Core voice typing

-   Build desktop and mobile voice screens.
-   Add recording controls and permissions.
-   Add transcription history.
-   Add basic punctuation and formatting.
-   Add personal vocabulary.

**Deliverable:** Usable microphone-based voice-to-text workflow.

### Phase 3 -- Meeting assistant

-   Add meeting recording sessions.
-   Add timestamped transcript segments.
-   Investigate speaker diarisation.
-   Generate summaries and structured MoM.
-   Add transcript editing and export.

**Deliverable:** A user can record or upload a meeting and produce
editable meeting notes.

### Phase 4 -- Live transcription

-   Add WebSocket communication.
-   Send audio chunks or incremental transcript events.
-   Display partial results where supported.
-   Handle network interruptions and reconnection.
-   Measure end-to-end latency.

**Deliverable:** A working near-real-time transcription experience.

### Phase 5 -- Cross-platform synchronization

-   Add user accounts if required.
-   Synchronize meeting history and preferences.
-   Test desktop and mobile access to the same records.
-   Resolve conflict and offline-state behavior.

**Deliverable:** Users can access supported VoxNote data on both
clients.

### Phase 6 -- Integrations and plugins

-   Define a versioned plugin interface.
-   Create plugin manifests and validation.
-   Add enable/disable and permission controls.
-   Build one practical integration first.
-   Investigate official APIs for Zoom, Google Meet, Microsoft Teams,
    and VS Code.

**Deliverable:** A documented extension mechanism and a tested first
integration.

### Phase 7 -- Optimization and release preparation

-   Test on different hardware and phone specifications.
-   Measure latency, CPU, RAM, battery, and transcription quality.
-   Test permissions, failures, and recovery.
-   Review security and privacy.
-   Package the desktop application and Android build.
-   Prepare user documentation.

**Deliverable:** A tested MVP suitable for demonstration and further
development.

## 14. Testing Strategy

### Functional testing

-   Microphone permission and recording.
-   Audio upload.
-   Speech-to-text.
-   Transcript editing and saving.
-   MoM generation.
-   Search and export.
-   API authentication and validation.
-   Plugin enable/disable behavior.

### Performance testing

Measure:

-   Time from stopping speech to final text.
-   Time to first partial transcript.
-   Model loading time.
-   CPU and RAM use.
-   Audio processing speed.
-   Battery impact on mobile.
-   Behavior under weak network conditions.

### Quality testing

Use test recordings with different speakers, accents, noise levels,
speaking speeds, English and Hindi-English mixed speech, technical
vocabulary, and recording durations.

Compare transcription with manually prepared reference text. Track
errors and improvements rather than relying only on subjective
impressions.

## 15. Scope and Limitations

The initial project prioritizes:

-   Android and Windows clients.
-   Microphone-based voice typing.
-   Audio upload and transcription.
-   AI-generated meeting minutes.
-   Meeting history and export.
-   Shared backend services.

Advanced or externally dependent features include:

-   Universal capture of audio from every mobile application.
-   Reliable speaker identity recognition.
-   Whisper-level or subvocal speech recognition.
-   Full support for every language and code-switching combination.
-   Deep integration with every meeting platform.
-   Large-scale, high-availability cloud infrastructure.
-   Automatic insertion of text into every third-party mobile
    application.

These are future research or enhancement areas, not guaranteed
first-release features.

## 16. Expected Outcomes

At the end of the initial project, VoxNote AI is expected to provide:

1.  A working Windows desktop client.
2.  A working Android mobile client.
3.  A shared Python backend.
4.  Microphone-based speech-to-text.
5.  Audio-file transcription.
6.  Editable transcripts with timestamps.
7.  AI-generated meeting summaries and action items.
8.  Meeting history and search.
9.  Document export.
10. Basic personalization through vocabulary and writing preferences.
11. A documented foundation for future integrations and plugins.
12. Performance and quality measurements from practical tests.

## 17. Risks and Mitigation

  -----------------------------------------------------------------------
  Risk                                Mitigation
  ----------------------------------- -----------------------------------
  Slow local inference                Start with smaller models and
                                      measure performance

  High RAM usage                      Reuse models, control concurrency,
                                      avoid unnecessary model loading

  Poor transcription in noise         Test audio quality, VAD, and
                                      supported noise handling

  Weak mixed-language accuracy        Evaluate representative recordings
                                      and document limitations

  Mobile background restrictions      Design around OS rules and test on
                                      real devices

  Third-party API restrictions        Verify official provider
                                      documentation before implementation

  Cloud cost                          Set usage limits and provide
                                      configurable processing options

  Privacy concerns                    Clear consent, secure transport,
                                      retention and deletion controls

  Scope becoming too large            Complete the MVP before advanced
                                      integrations
  -----------------------------------------------------------------------

## 18. References and Further Reading

Verify current documentation and licensing before choosing dependencies
or integrating external services.

### Product and engineering inspiration

-   Wispr Flow: https://wisprflow.ai/
-   Wispr Flow -- Technical challenges and breakthroughs:
    https://wisprflow.ai/post/technical-challenges
-   Wispr Flow -- Official blog: https://wisprflow.ai/blog

### Development documentation

-   Flutter: https://docs.flutter.dev/
-   Dart: https://dart.dev/guides
-   PySide6: https://doc.qt.io/qtforpython-6/
-   FastAPI: https://fastapi.tiangolo.com/
-   Faster-Whisper: https://github.com/SYSTRAN/faster-whisper
-   Pydantic: https://docs.pydantic.dev/
-   SQLite: https://www.sqlite.org/docs.html
-   PostgreSQL: https://www.postgresql.org/docs/
-   WebSockets (MDN):
    https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API
-   Android audio capture:
    https://developer.android.com/media/platform/av-capture
-   Android microphone foreground services:
    https://developer.android.com/develop/background-work/services/foreground-services
-   VS Code Extension API: https://code.visualstudio.com/api

### Meeting platform integrations

-   Zoom Developer Platform: https://developers.zoom.us/
-   Google Meet API: https://developers.google.com/workspace/meet/api
-   Microsoft Graph: https://learn.microsoft.com/graph/

## 19. Final Project Direction

VoxNote AI will be developed as a **shared AI platform with separate
desktop and mobile interfaces**.

Recommended starting architecture:

-   **Desktop:** Python + PySide6.
-   **Mobile:** Flutter + Dart, Android first.
-   **Backend:** Python + FastAPI.
-   **Speech recognition:** Faster-Whisper.
-   **Database:** SQLite for the initial prototype, with a path to
    PostgreSQL.
-   **Live updates:** WebSockets.
-   **AI summaries:** A replaceable LLM service.
-   **Integrations:** A modular API and plugin architecture.

The main development principle is to build a small, reliable end-to-end
workflow first: record audio, transcribe it, display the text, save it,
and generate a useful summary. Once that works consistently, expand into
live meetings, synchronization, personalization, and plugins.
