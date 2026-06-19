# ATLAS: Advanced Tactical Linguistic Assistant System

**ATLAS** is a high-fidelity, JARVIS-inspired personal AI assistant designed to serve as a seamless bridge between human intent and digital execution. Built with a focus on low-latency voice interaction, advanced automation, and a cinematic HUD experience, ATLAS transforms a standard workstation into an intelligent, responsive environment.

---

## 🛠 Project Identity
- **Current Version**: v1.0 (Stable Core)
- **Developer**: Aditya
- **Design Philosophy**: Cyberpunk/Jarvis Aesthetic (Glassmorphism, Neon Blue accents)
- **Primary Interface**: Voice-first with a persistent, transparent holographic Desktop HUD.

---

## 🚀 Current Feature List

### 1. Neural Core & Intelligence
*   **Hybrid LLM Architecture**: 
    *   **Cloud Logic**: Powered by **Groq** (`llama-3.3-70b-versatile` for chat, `llama-3.1-8b-instant` for fast tool extraction) and **Google AI Studio** (`gemini-3.1-flash-lite` for automated email summaries) for lightning-fast reasoning and background summarization.
    *   **Local Processing**: Powered by **Ollama** running **liquidai/lfm2.5-1.2b-instruct** to handle domain classification, sensitive data processing, and offline fallback.
*   **Persistent Memory**: Integrated **ChromaDB** vector database allowing ATLAS to remember past conversations, user preferences, and specific details using **nomic-embed-text**.

### 2. Voice Interaction (Hands-Free)
*   **Custom Wake Word**: "Hey Atlas" activation via a dedicated background inference engine.
*   **Natural Speech-to-Text**: High-accuracy transcription using **Whisper**.
*   **Neural TTS**: High-fidelity, cloud-powered text-to-speech using **Microsoft Edge TTS** (Azure Neural voices) with seamless offline fallback to local **Piper TTS** models, tuned with asynchronous streaming and silence stripping for ultra-low latency.
*   **Voice Activity Detection (VAD)**: Intelligent silence detection for seamless conversational flow.

### 3. Desktop & Application Automation
*   **Universal OS Control**: Deep integration via **AutoHotkey** and **Win32 APIs (ctypes)** to control Windows, manage files, and execute system commands.
*   **Advanced Window Management**: Seamless window tiling (grid, side-by-side, left-stacked), resizing, moving, and dynamic window transparency controls (auto-applied glass effect on focus/launch).
*   **Interactive Messaging**: Specialized background-running **WhatsApp** agent powered by a Node.js bridge and Win32 subclassing, supporting browser-mode composition, voice notes (PTT), and HUD-based quick replies.
*   **Media Control**: Real-time **Spotify** integration and system-wide volume/media management.
*   **Application Launcher**: Instant access to VS Code, Discord, Valorant, Brave, and other workspace tools with automatic lifecycle management (graceful close/force kill) and system telemetry monitoring.

### 4. Advanced Browser Agent
*   **Autonomous Browsing**: Uses **browser-use** (Playwright-based) to navigate the web, perform research, fill forms, and interact with complex web apps.
*   **BrowserOS via MCP**: Deep integration with BrowserOS through Model Context Protocol (MCP) for evaluating scripts, precise DOM interactions, and native screenshotting.
*   **Chrome Profile Integration**: Seamless handoff between ATLAS and the user's primary browser sessions.

### 5. Computer Vision & System Monitoring
*   **Visual Intelligence**: Powered by **Moondream**, allowing ATLAS to "see" and describe the user's screen or camera feed.
*   **Real-time HUD**:
    *   **Hardware Telemetry**: Live tracking of CPU, RAM, GPU, and Disk usage via dynamic ring-gauges.
    *   **Central Reactor**: An animated core visualizer that reacts to voice and system activity.
    *   **Environmental Data**: Integrated Weather and Location tracking.

## ✅ Capabilities & Tasks

ATLAS is designed as a modular, multimodal assistant that performs a wide range of user-facing and background tasks. Key capabilities and example tasks include:

- **Conversational Assistant**: Hold contextual multi-turn conversations, answer questions, and take follow-up instructions using local or cloud LLMs.
- **Voice Interaction**: Wake-word activation, continuous VAD, high-quality STT (Whisper), and expressive neural TTS (Piper) for natural spoken dialogue.
- **Summarization & Research**: Summarize web pages, YouTube videos, transcripts, or long documents into concise notes, highlights, or action items.
- **Browser Automation**: Autonomous navigation and interaction with web apps (form filling, data lookup, scraping, multi-step workflows) via Playwright-style agents.
- **System & Application Control**: Launch apps, control media, adjust system volume, run scripts, and execute AutoHotkey macros for deep OS automation.
- **Messaging & Communication**: Draft and send messages (WhatsApp, email via Google APIs), manage simple conversational flows for messaging bots.
- **Productivity & Task Management**: Direct integration with Google Tasks for creating, moving, and completing tasks on the fly.
- **Media & Entertainment**: Native YouTube search, playback, and summarization, alongside real-time Spotify control.
- **Memory & Contextual Recall**: Store and retrieve past interactions, user preferences, and important facts using Chroma vector memory for personalized responses.
- **Multimodal Perception**: Screen and camera analysis for visual descriptions, screenshot-based automation, and basic object/scene recognition.
- **Developer & Productivity Help**: Code search, snippet generation, repo summaries, and context-aware assistance for debugging or task automation.
- **Local & Offline Operation**: Use local ONNX models and Ollama integrations for privacy-sensitive processing when offline.
- **Extensibility**: Loadable modules for adding new agents, integrations, or language models; configurable pipelines for custom workflows.

**Integrations & Data Sources**

- Google APIs (Gmail, Calendar, Drive, Tasks)
- Media & Social: Spotify, YouTube, Discord, WhatsApp (automation agents)
- Ecosystems: Browser profiles (Playwright + BrowserOS via MCP)
- Local speech models (Whisper, ONNX), TTS engines (Piper ONNX), and hardware telemetry

**Notes on Safety & Privacy**

- Sensitive data can be processed locally when possible; cloud LLM usage is configurable per-task.
- Memory retention and deletion policies are configurable via the `data/chroma_memory` store.

## 🎯 Intent Router

ATLAS uses a sophisticated multi-stage intent router to intelligently direct requests with minimal latency:

- **Stage 0: Fast Rule Path**: The router first evaluates requests against optimized regex keyword rules. Common requests (media controls, simple window management like focus/minimize, volume adjustments, and basic chat) are matched instantly, completely bypassing LLMs for zero-latency execution.
- **Stage 1: Local Domain Classification**: If no fast rules match, the request goes to a local Ollama model (currently `lfm2.5:1.2b-instruct`) which acts as a lightweight domain classifier. It categorizes the request into one of five domains: `media`, `communication`, `system`, `web`, or `chat`.
- **Stage 2: Cloud Tool Extraction**: Once the domain is identified, a specialized prompt is sent to a fast Groq model (`llama-3.1-8b-instant`) to accurately extract the specific tool and structured arguments required (e.g., determining if a song request is for a track, album, or playlist).
- **Safety Gate**: Dangerous actions are blocked or flagged for confirmation, while safe desktop/system actions can be passed through.

**Models used by the intent router**

- **Domain Classifier (Local)**: `liquidai/lfm2.5-1.2b-instruct` in Ollama, as configured in `config/settings.yaml`. Ensures fast, private pre-routing.
- **Tool Router (Cloud)**: `llama-3.1-8b-instant` in Groq. Provides intelligent argument extraction and intent resolution within the selected domain.

## 💬 General Chat Handling

General conversation is handled by the `Brain` component, which keeps ATLAS responsive while still preserving context.

- **Conversation memory window**: ATLAS stores a rolling history of the last turns in a deque, with the size controlled by the Groq config's `max_history_turns` setting.
- **Primary response path**: It prefers the cloud Groq client when available, then falls back to local Ollama if the cloud call fails.
- **Assistant behavior**: The system prompt keeps responses concise, voice-assistant friendly, and locked to the user's configured name.
- **Memory-aware replies**: When relevant persistent memory is supplied, it is appended to the system prompt so the assistant can use facts without exposing the retrieval process.
- **Recovery**: If response generation fails, ATLAS returns a safe fallback message instead of crashing.

## 🧠 Memory Persistence

ATLAS stores long-term memory separately from the short conversational history so it can remember facts, preferences, and past tasks across sessions.

- **Persistent store**: `MemoryAgent` saves data in ChromaDB under `data/chroma_memory/`.
- **Embedding model**: Memory items are encoded with `nomic-embed-text` through Ollama before being stored.
- **Fallback mode**: If ChromaDB is unavailable, ATLAS uses an in-memory fallback for the current session.
- **What is saved**: User facts, preferences, important notes, recent conversations, and task history can all be stored.
- **How retrieval works**: ATLAS embeds the query, retrieves semantically similar memories, and ranks them using semantic match, importance, recency, and access count.
- **Memory actions**: It can explicitly store new facts, answer recall-style questions, and include relevant memory context in future responses.

**Persistence behavior in practice**

- `record_conversation()` stores the user and assistant exchange as `recent_conversation`.
- `record_task()` stores the task intent and result as `task_history`.
- `save_fact()` writes a durable fact using the memory classifier.
- `get_context()` and `get_formatted_memory()` prepare memory snippets for chat injection.

## 💬 WhatsApp Agent Module

The WhatsApp Agent is a core communication module in ATLAS that enables hands-free messaging, contact resolution, and notification management. It is designed to act as a background automation agent, minimizing screen disruption while maintaining full conversational capability.

### 1. Architecture & Bridge Service
*   **Node.js Bridge (`services/wa-bridge/`)**: The module runs a background Node.js service using `whatsapp-web.js` (an API client that interfaces with WhatsApp Web via Puppeteer/Chromium).
*   **Communication Protocol**: The bridge exposes a REST API for executing actions (sending messages, navigating, querying active states) and a WebSocket endpoint for streaming real-time events (incoming messages, connection state changes, QR codes, user typing).
*   **Session Lifecycle & QR Pairing**: If the session is unlinked, the bridge exposes the pairing QR code, which ATLAS captures and renders on the holographic Desktop HUD. Pair confirmation speaks a notification to the user, and the session is cached locally under `.wwebjs_cache`.

### 2. Window Subclassing & Invisible Mode
*   **Win32 Window Subclassing**: Rather than running in a standard window, the WhatsApp browser process window is subclassed via ctypes and Win32 APIs.
*   **WM_CLOSE Redirection**: When a close event (`WM_CLOSE` or `SC_CLOSE`) is sent to the WhatsApp window, it is intercepted and overridden. Instead of exiting the browser process, the window is moved off-screen (to coordinate `-3000, 0`) and hidden. This preserves the Chromium session state and avoids slow process restarts.
*   **Invisible Mode**: By default, WhatsApp runs in "Invisible Mode", running off-screen until explicitly requested on-screen.

### 3. Messaging Workflows (Interaction Flows)
*   **Flow A: Browser Show from Notification**: When the user asks to view a new notification, the browser window moves on-screen and navigates to the active conversation thread.
*   **Flow B: Browser Drafting**: Translates spoken text to drafts typed directly into the browser's chat input area. The agent reads back the message and waits for a voice confirmation ("send it" / "cancel") or a 30-second inactivity timeout.
*   **Flow C: Contact Navigation**: Uses a contact query to fuzzy match and navigate the browser to a specific chat, automatically bringing it into the foreground.
*   **Flow D: Direct HUD Reply**: Allows the user to compose and send messages to notifications directly from the transparent HUD without showing or opening the browser window.
*   **Voice Notes (Push-to-Talk)**: Integrates with the system microphone (`AudioRecorder`) to record voice notes and send them as native `.ogg` audio file attachments.

### 4. Advanced Interaction Telemetry
*   **Phonetic & Fuzzy Contact Resolver**: A three-layer matching engine (phonetic algorithms + Levenshtein distance) resolves voice-transcribed names to the correct WhatsApp contact IDs.
*   **Active Chat Polling**: Periodically queries the browser to track active chats. If the user manually switches contacts or starts typing manually, the agent automatically clears its draft state and yields control.
*   **User Typing Back-off**: Listens to browser events via WebSockets. If the user starts typing manually on the physical keyboard while the agent is preparing a draft, the agent instantly stops, cancels the audio confirmation, and releases command context.

## 🧠 Models Used

This section maps core tasks and subsystems in ATLAS to the primary models and local artifacts used by the project.

- **LLMs (reasoning & dialog)**
    - **Groq Chat Model**: `llama-3.3-70b-versatile` — cloud-first model for conversational depth, complex multi-step reasoning, and general chat.
    - **Groq Tool Model**: `llama-3.1-8b-instant` — ultra-fast model used specifically for structured tool extraction and argument parsing in Stage 2 routing.
    - **Google AI Studio Model**: `gemini-3.1-flash-lite` — used as the summarizing client for the Gmail agent.
    - **Ollama Models**: `liquidai/lfm2.5-1.2b-instruct` handles local domain classification (Stage 1 routing), offline brain chat fallback, and offline fallback Stage 2 tool extraction.

- **Embeddings & Memory**
    - **nomic-embed-text** — embedding model used to encode memories for vector search.
    - **ChromaDB** — vector store used for persistent memory and similarity search (stores embeddings and metadata under `data/chroma_memory`).

- **Speech-to-Text (ASR)**
    - **Whisper** — primary STT engine for transcriptions and real-time/recorded speech processing.

- **Wake-word & VAD**
    - **Custom wake-word inference engine** — local lightweight model for detecting the "Hey Atlas" wake phrase.
    - **VAD module** — efficient voice-activity detection used to gate STT and avoid false triggers.

- **Text-to-Speech (TTS)**
    - **Edge TTS** — Primary high-fidelity cloud neural TTS (using Microsoft Azure voices). Features native audio decoding via `soundfile`, extreme low-latency streaming, and strict baked-in silence trimming.
    - **Piper TTS** — Robust local fallback engine used when offline, ensuring uninterrupted speech capability.

- **Vision & Perception**
    - **Moondream** — visual analysis model used for screen/camera descriptions and basic object/scene recognition.

- **Local ONNX / ORT Models (task-specific inference)**
    - ONNX files in `models/` (e.g. `Atlas_20260504_050921.onnx`, `Hey_Atlas_20260204_070916.onnx`) and ORT artifacts in `bin/` (e.g. `libtashkeel_model.ort`) — used for local intent detection, wake/intention modeling, diacritization, or other task-specific inference where low-latency local execution is required.

- **Other components (non-ML)**
    - **Playwright / browser-use & BrowserOS (MCP)** — used for autonomous browser automation and deep DOM evaluation.
    - **AutoHotkey & Windows Win32 APIs** — used for deep OS-level automation, macro execution, and window management.

If you want, I can expand this with exact file paths and which Python modules invoke each model (e.g., map `core/listener.py` → Whisper, `core/brain.py` → LLM routing). 

---

## 🔮 Possible Future Upgrades

### 1. Enhanced Visual Cognition
*   **Continuous Video Stream Analysis**: Moving beyond snapshots to real-time object/gesture recognition.
*   **AR/VR Integration**: Bringing the ATLAS HUD into mixed-reality environments.

### 2. Deep Ecosystem Integration
*   **IoT & Smart Home**: Control over lights, thermostats, and other smart devices via Home Assistant or direct protocols.
*   **Mobile Companion App**: A dedicated mobile interface for remote access and real-time telemetry.

### 3. Proactive Autonomous Workflows
*   **Scheduled Tasks**: Ability for ATLAS to perform complex tasks (like daily news summaries or repo backups) while the user is away.
*   **Self-Healing Scripts**: Enabling ATLAS to identify and fix errors in its own code or local configuration.

### 4. Personality & Emotional Intelligence
*   **Dynamic Personas**: Customizable assistant attitudes (e.g., "Professional Assistant," "Sarcastic AI," or "Technical Advisor").
*   **Long-term Relationship Modeling**: Improved memory categorization to better understand user intent over months of interaction.

---
