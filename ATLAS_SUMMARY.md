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
    *   **Cloud Logic**: Powered by **Groq (Llama-3.1-8b-instant)** for lightning-fast, complex reasoning.
    *   **Local Processing**: **Ollama (Qwen2.5)** handles sensitive data and offline classification.
*   **Persistent Memory**: Integrated **ChromaDB** vector database allowing ATLAS to remember past conversations, user preferences, and specific details using **nomic-embed-text**.

### 2. Voice Interaction (Hands-Free)
*   **Custom Wake Word**: "Hey Atlas" activation via a dedicated background inference engine.
*   **Natural Speech-to-Text**: High-accuracy transcription using **Whisper**.
*   **Neural TTS**: High-fidelity text-to-speech powered by **Kokoro (v0.19)** with native asynchronous streaming for ultra-low latency. **Piper** acts as a reliable fallback.
*   **Voice Activity Detection (VAD)**: Intelligent silence detection for seamless conversational flow.

### 3. Desktop & Application Automation
*   **Universal OS Control**: Deep integration via **AutoHotkey** to control Windows, manage files, and execute system commands.
*   **Interactive Messaging**: Specialized **WhatsApp** agent capable of multi-step contact selection and message drafting.
*   **Media Control**: Real-time **Spotify** integration and system-wide volume/media management.
*   **Application Launcher**: Instant access to VS Code, Discord, Valorant, Brave, and other workspace tools.

### 4. Advanced Browser Agent
*   **Autonomous Browsing**: Uses **browser-use** (Playwright-based) to navigate the web, perform research, fill forms, and interact with complex web apps.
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
- **Memory & Contextual Recall**: Store and retrieve past interactions, user preferences, and important facts using Chroma vector memory for personalized responses.
- **Multimodal Perception**: Screen and camera analysis for visual descriptions, screenshot-based automation, and basic object/scene recognition.
- **Developer & Productivity Help**: Code search, snippet generation, repo summaries, and context-aware assistance for debugging or task automation.
- **Local & Offline Operation**: Use local ONNX models and Ollama integrations for privacy-sensitive processing when offline.
- **Extensibility**: Loadable modules for adding new agents, integrations, or language models; configurable pipelines for custom workflows.

**Integrations & Data Sources**

- Google APIs (Gmail, Calendar, Drive)
- Spotify, Discord, WhatsApp (automation agents)
- Browser profiles and Playwright automation
- Local speech models (Whisper, ONNX), TTS engines (Piper, espeak-ng data), and hardware telemetry

**Notes on Safety & Privacy**

- Sensitive data can be processed locally when possible; cloud LLM usage is configurable per-task.
- Memory retention and deletion policies are configurable via the `data/chroma_memory` store.

## 🎯 Intent Router

ATLAS uses a layered intent router to decide what to do with each user request before the main assistant responds.

- **Fast keyword path**: The router checks for regex patterns first. Common requests like conversational greetings (e.g., "hello", "introduce yourself"), stopping actions, sending messages, or controlling the desktop are classified instantly, completely bypassing LLM latency.
- **LLM fallback path**: If no keyword rule matches, the router sends the request to a local Ollama classifier with a strict prompt to determine a single intent label.
- **Output**: The router returns an intent, a confidence score, and whether clarification is needed.
- **Safety gate**: Dangerous actions are blocked or flagged for confirmation, while safe desktop/system actions can be passed through.

**Model used by the intent router**

- **Default classifier model**: `qwen2.5:0.5b` in Ollama, loaded from `config/settings.yaml`. This ultra-lightweight model is specifically configured to ensure sub-second routing, avoiding the heavy delays of 3B+ models.
- **Behavior**: This model is only used when keyword rules do not already identify the task, keeping routing instant for everyday commands and intelligent for ambiguous ones.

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

## 🧠 Models Used

This section maps core tasks and subsystems in ATLAS to the primary models and local artifacts used by the project.

- **LLMs (reasoning & dialog)**
    - **Groq**: `Llama-3.1-8b-instant` — cloud-first model for high-throughput reasoning, long-form planning, and complex multi-step tasks.
    - **Ollama**: `Qwen2.5` — local model for privacy-sensitive classification, offline reasoning, and quick local inference.
    - **Ollama classifier**: `qwen2.5:0.5b` — used by the intent router as the default label model when keyword matching is not enough.

- **Embeddings & Memory**
    - **nomic-embed-text** — embedding model used to encode memories for vector search.
    - **ChromaDB** — vector store used for persistent memory and similarity search (stores embeddings and metadata under `data/chroma_memory`).

- **Speech-to-Text (ASR)**
    - **Whisper** — primary STT engine for transcriptions and real-time/recorded speech processing.

- **Wake-word & VAD**
    - **Custom wake-word inference engine** — local lightweight model for detecting the "Hey Atlas" wake phrase.
    - **VAD module** — efficient voice-activity detection used to gate STT and avoid false triggers.

- **Text-to-Speech (TTS)**
    - **Kokoro** (`kokoro-v0_19.onnx`) — primary high-fidelity neural TTS. It uses an asynchronous streaming architecture to seamlessly yield audio chunks, eliminating sentence-boundary pauses and latency.
    - **Piper** (`Ryan-Medium`) — fast fallback neural TTS.
    - **espeak-ng** — ultimate fallback TTS engine.

- **Vision & Perception**
    - **Moondream** — visual analysis model used for screen/camera descriptions and basic object/scene recognition.

- **Local ONNX / ORT Models (task-specific inference)**
    - ONNX files in `models/` (e.g. `Atlas_20260504_050921.onnx`, `Hey_Atlas_20260204_070916.onnx`) and ORT artifacts in `bin/` (e.g. `libtashkeel_model.ort`) — used for local intent detection, wake/intention modeling, diacritization, or other task-specific inference where low-latency local execution is required.

- **Other components (non-ML)**
    - **Playwright / browser-use** — used for autonomous browser automation (not a learned model).
    - **AutoHotkey** — used for deep OS-level automation and macros.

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
