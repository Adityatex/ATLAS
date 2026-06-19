import threading
import base64
import os
import re
import requests
import time
import urllib.parse
import yaml
import numpy as np

def _load_env():
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    os.environ.setdefault(key.strip(), val.strip())

_load_env()

import sounddevice as sd
from core.logger import logger
from core.brain import Brain
from core.listener import Listener
from core.speaker import Speaker
from core.memory import Memory
from core.router import IntentRouter, Intent
from core.browser.browseros_mcp import BrowserOSMCPClient
from core.browser.browser_service import BrowserService
from core.browser.task_orchestrator import TaskOrchestrator
from core.tools.desktop_agent import DesktopToolWrapper
from core.tools.desktop_apps import DesktopAppIntent
from core.tools.fast_query import FastQueryHandler
from core.persona import PersonaManager
from core.hud_bridge import HudBridge
from core.tools.vision_agent import VisionAgent
from core.tools.filesystem_agent import FilesystemAgent
from modules.whatsapp.agent import WhatsAppAgent
from core.tools.gmail_agent import GmailAgent
from core.tools.calendar_agent import CalendarAgent
from core.tools.tasks_agent import TasksAgent
from core.tools.youtube_agent import YouTubeAgent
from core.wake_word import WakeWordEngine
from core.vad import VadDetector
from core.tools.dispatcher import TaskDispatcher

try:
    import keyboard
except ImportError:
    keyboard = None

class AtlasCore:
    def __init__(self, config_path="config/settings.yaml"):
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)

        self.brain = Brain(config_path)
        self.listener = Listener(config_path)
        self.speaker = Speaker(config_path)
        self.memory = Memory(config_path)
        self.router = IntentRouter(config_path)
        self.hud = HudBridge(self, self.config)
        
        ww_cfg = self.config.get('wake_word', {})
        self.vad = VadDetector(
            speech_threshold=ww_cfg.get('vad_speech_threshold', 0.02),
            silence_duration=ww_cfg.get('vad_silence_duration', 0.8),
            pre_speech_timeout=ww_cfg.get('vad_pre_speech_timeout', 5.0),
            max_record_time=ww_cfg.get('vad_max_record_time', 15.0)
        )
        
        self.desktop = DesktopToolWrapper(config_path)
        self.desktop.set_core(self)

        browseros_cfg = self.config.get("browseros", {})
        self.browseros_mcp = BrowserOSMCPClient(
            mcp_url=browseros_cfg.get("mcp_url", "http://127.0.0.1:9000/mcp"),
            executable_path=browseros_cfg.get("executable_path", ""),
            auto_launch=browseros_cfg.get("auto_launch", True),
        )
        self.browser_service = BrowserService(self.config, mcp_client=self.browseros_mcp)
        self.task_orchestrator = TaskOrchestrator(self.browser_service, self.brain.cloud_client, self.brain.local_client)
        
        self.files = FilesystemAgent()
        self.whatsapp = WhatsAppAgent(
            config=self.config,
            hud=self.hud,
            brain=self.brain,
            speaker=self.speaker,
        )
        self.gmail = GmailAgent(llm_client=self.brain.cloud_client, summarize_client=self.brain.gemma_client)
        self.gmail.core = self
        self.calendar = CalendarAgent(llm_client=self.brain.cloud_client)
        self.tasks = TasksAgent(llm_client=self.brain.cloud_client)
        self.youtube_agent = YouTubeAgent()
        self.fast_query = FastQueryHandler()
        self.vision = VisionAgent()
        logger.info("Vision stream is off by default; screen capture will run only for vision tasks.")

        # Persona system
        persona_cfg = self.config.get("persona", {})
        self.persona = PersonaManager(
            brain=self.brain,
            db_path=persona_cfg.get("db_path"),
            default=persona_cfg.get("default", "butler"),
            speaker=self.speaker,
        )
        
        try:
            from core.tools.spotify_agent import SpotifyAgent
            self.spotify = SpotifyAgent()
        except:
            self.spotify = None

        self.android = None
        self.wake_engine = WakeWordEngine(self.config, on_wake=self._on_wake_word)
        
        self._mode = "idle" 
        self._mode_lock = threading.Lock()
        self._chime_path = self.config['wake_word']['chime_path']
        self._ensure_chime()
        
        self.active_context = None
        self.pending_input_task = None
        self.last_assistant_result = None
        self.status_speech_thread = None
        
        self.task_thread = None
        self.task_stop_event = threading.Event()
        self.browser_hide_timer = None
        self._hot_mic_active = False
        self._hot_mic_timeout = 8.0
        self._youtube_playing = False
        self._youtube_starting = False
        self._youtube_starting_time = 0.0

    def start(self):
        logger.info("ATLAS Core starting...")
        self._warm_up_models()
        self.hud.on_command = self.handle_hud_command
        self.hud.on_confirm = self.handle_hud_confirm
        self.hud.on_deny = self.handle_hud_deny
        self.hud.start()
        self.desktop.start_background_services()
        self.wake_engine.start()
        self.whatsapp.start()
        logger.info(f"Wake word armed: {self.wake_engine.stats}")
        
        # Spawn YouTube playback monitor thread
        threading.Thread(target=self._youtube_monitor_loop, daemon=True).start()
        if keyboard is not None:
            keyboard.add_hotkey(self.config['system']['hotkey'], self._on_wake_word)
            logger.info(f"Hotkey armed: {self.config['system']['hotkey']}")
        else:
            logger.warning("keyboard module not available; global hotkey disabled.")

        try:
            while True: time.sleep(1)
        except KeyboardInterrupt: self.stop()

    def stop(self):
        self.wake_engine.stop()
        self.vision.stop_stream()
        self.browser_service.stop()
        self.desktop.stop_background_services()
        self.whatsapp.stop()
        if keyboard is not None:
            try:
                keyboard.unhook_all()
            except Exception as e:
                logger.debug(f"Failed to unhook keyboard: {e}")
        os._exit(0)

    def start_youtube_playback(self):
        self._youtube_playing = True
        self._youtube_starting = True
        self._youtube_starting_time = time.time()
        logger.info("YouTube playback state updated to PLAYING (startup active)")

    def stop_youtube_playback(self):
        self._youtube_playing = False
        self._youtube_starting = False
        logger.info("YouTube playback state updated to STOPPED")

    def _youtube_monitor_loop(self):
        logger.info("Starting background YouTube playback state monitor...")
        while True:
            try:
                if getattr(self, "_youtube_playing", False) and self.browser_service.is_running:
                    state = self.browser_service.get_youtube_playback_state()
                    if isinstance(state, dict):
                        paused = state.get("paused")
                        ended = state.get("ended")
                        
                        if getattr(self, "_youtube_starting", False):
                            if not paused:
                                self._youtube_starting = False
                                logger.info("YouTube playback started playing, monitoring active.")
                            elif time.time() - getattr(self, "_youtube_starting_time", 0) > 10.0:
                                self._youtube_starting = False
                                logger.info("YouTube playback startup timeout, monitoring active.")
                        else:
                            if ended or paused:
                                logger.info(f"YouTube playback state monitor triggered: paused={paused}, ended={ended}")
                                self._youtube_playing = False
                                
                                # Exit PiP robustly
                                self.browser_service.exit_pip()
                                
                                # Restore window via PID-based helper
                                from core.tools.dispatcher import TaskDispatcher
                                TaskDispatcher._restore_browseros(self)
                                
                                # Update HUD state
                                if ended:
                                    self.hud.set_browser(status="idle", target="YouTube", result="Playback ended", pip=False)
                                    self.speaker.speak("Video playback finished.")
                                else:
                                    self.hud.set_browser(status="paused", target="YouTube", result="Paused", pip=False)
            except Exception as e:
                logger.debug(f"Error in YouTube monitor loop: {e}")
            time.sleep(2.0)

    def _on_wake_word(self):
        with self._mode_lock:
            if self._mode != "idle":
                logger.info(f"Wake trigger ignored because ATLAS is currently {self._mode}.")
                return
            self._mode = "listening"
        logger.info("Wake trigger accepted. ATLAS is listening now.")
        self.hud.set_microphone(active=True, level=85, device=self._microphone_device_name())
        threading.Thread(target=self._play_chime, daemon=True).start()
        threading.Thread(target=self._capture_and_process, daemon=True).start()

    def _capture_and_process(self):
        cap_stop = threading.Event()
        self.wake_engine.pause()
        logger.info("Capture started. VAD is watching for speech and silence.")
        try:
            got_speech = self.listener.record_until_silence(cap_stop, self.vad)
        except Exception as exc:
            logger.error(f"Capture failed: {exc}")
            got_speech = False

        if not got_speech:
            logger.info("Capture ended with no speech. Resetting VAD and re-arming wake word.")
            self.hud.set_microphone(active=False, level=12)
            with self._mode_lock: self._mode = "idle"
            self.vad.reset()
            if self._hot_mic_active:
                self._end_hot_mic(default_to_no=True)
                return
            logger.info(f"VAD reset: {self.vad.stats}")
            self.wake_engine.resume()
            return

        with self._mode_lock: self._mode = "processing"
        logger.info("Speech captured. Transcribing microphone audio...")
        try:
            text = self.listener.transcribe()
            logger.info(f"Microphone transcription: {text or '<empty>'}")
            if text and len(text.strip()) > 1:
                self._handle_input_text(text, source="speech")
            else:
                logger.info("Transcription was empty. Resetting VAD and re-arming wake word.")
                self.wake_engine.resume()
        except Exception as exc:
            logger.error(f"Pipeline error: {exc}")
            self.wake_engine.resume()
        finally:
            self.vad.reset()
            logger.info(f"VAD reset: {self.vad.stats}")
            with self._mode_lock: self._mode = "idle"

    def _handle_input_text(self, text, source="voice"):
        cleaned = (text or "").strip()
        if not cleaned: return
        
        # Fix for Whisper misinterpreting "WhatsApp" as "what is up"
        cleaned = re.sub(
            r"(?i)\b(open|close|show|dismiss|hide|start|launch|quit|exit|on|using|via|message|check)\s+(?:my\s+|the\s+)?(what is up|what\'s up|whats up)\b",
            r"\1 WhatsApp",
            cleaned
        )
        
        logger.info(f"Input received from {source}: {cleaned}")
        
        active_session = self.get_active_email_session()
        if active_session:
            self._handle_email_composition_input(cleaned, source)
            return
        
        normalized = re.sub(r"[^\w\s]", "", cleaned).strip().lower()

        if normalized in {"stop", "cancel", "abort", "quiet"}:
            self._abort_current_task()
            self.speaker.speak("Stopping.")
            self.active_context = None
            self.pending_input_task = None
            self.wake_engine.resume()
            return

        ai_on_cmds = {"turn on ai mode", "enable ai mode", "activate ai mode", "search in ai mode"}
        ai_off_cmds = {"turn off ai mode", "disable ai mode", "deactivate ai mode"}
        if normalized in ai_on_cmds:
            self._toggle_ai_mode(True)
            prev_msgs = self.memory._get_recent_context(1)
            if prev_msgs:
                prev_query = prev_msgs[0]
                self.speaker.speak(f"AI search mode enabled. Re-searching for: {prev_query}")
                self._start_task(self._process_pipeline, prev_query, source="speech")
            else:
                self.speaker.speak("AI search mode is now enabled.")
                self.wake_engine.resume()
            return
        elif normalized in ai_off_cmds:
            self._toggle_ai_mode(False)
            self.speaker.speak("AI search mode is now disabled.")
            self.wake_engine.resume()
            return

        if self.active_context:
            ctx = self.active_context
            self.active_context = None

            task_type = ctx.get("task")
            orig_text = ctx.get("text")
            orig_data = ctx.get("data")

            if task_type == "whatsapp_browser_send":
                is_rejection = self._is_rejection(cleaned) or self.whatsapp.handle_cancel(cleaned)
                is_confirmation = self._is_confirmation(cleaned) or self.whatsapp.handle_confirm(cleaned)
                if is_rejection:
                    try:
                        self.whatsapp.browser_type_message("")
                    except Exception:
                        pass
                    self.whatsapp.cancel_prepared_message()
                    self.whatsapp.cancel_draft_timeout_timer()
                    self.speaker.speak("Cancelled.")
                    self.hud.clear_pending_action()
                    self.wake_engine.resume()
                elif is_confirmation:
                    self.whatsapp.cancel_draft_timeout_timer()
                    self.whatsapp.confirm_browser_send()
                    self.wake_engine.resume()
                else:
                    self.speaker.speak("Did you want to send it or cancel?")
                    self.active_context = ctx
                    self._start_followup_listening()
                return

            elif task_type == "whatsapp_disambiguate":
                alts = orig_data["alternatives"]
                message = orig_data["message"]
                send_immediately = orig_data.get("send_immediately", False)
                
                matched_contact = None
                normalized_input = cleaned.lower()
                for alt in alts:
                    alt_name = (alt.get("name") or "").lower()
                    alt_push = (alt.get("pushname") or "").lower()
                    alt_short = (alt.get("shortName") or "").lower()
                    if normalized_input in alt_name or alt_name in normalized_input or normalized_input in alt_push or normalized_input in alt_short:
                        matched_contact = alt
                        break
                        
                if matched_contact:
                    self._proceed_with_resolved_contact(matched_contact, message, send_immediately)
                else:
                    if self._is_rejection(cleaned) or cleaned.lower() in {"neither", "cancel", "none"}:
                        self.speaker.speak("Cancelled.")
                        self.hud.clear_pending_action()
                        self.wake_engine.resume()
                    else:
                        alt_names = [c.get("name") or c.get("pushname") or "Unknown" for c in alts]
                        msg_tts = f"I didn't catch that. Did you mean {' or '.join(alt_names)}?"
                        self.speaker.speak(msg_tts)
                        self.active_context = ctx
                        self._start_followup_listening()
                return

            elif task_type == "whatsapp_fuzzy_confirm":
                contact = orig_data["contact"]
                message = orig_data["message"]
                send_immediately = orig_data.get("send_immediately", False)
                
                if self._is_confirmation(cleaned) or self.whatsapp.handle_confirm(cleaned):
                    self._proceed_with_resolved_contact(contact, message, send_immediately)
                else:
                    self.speaker.speak("Cancelled.")
                    self.hud.clear_pending_action()
                    self.wake_engine.resume()
                return

            # Hot mic has its own refined routing — handle before generic rejection
            if task_type == "youtube_hot_mic":
                logger.info(f"Routing YouTube hot-mic follow-up: '{cleaned}'")
                self._hot_mic_active = False
                if hasattr(self, '_saved_vad_params') and self._saved_vad_params:
                    self.vad.silence_duration = self._saved_vad_params["silence_duration"]
                    self.vad.pre_speech_timeout = self._saved_vad_params["pre_speech_timeout"]
                    self.vad.max_record_time = self._saved_vad_params["max_record_time"]
                    self._saved_vad_params = None
                
                classification = self.router.classify(cleaned, hot_mic=True)
                tool = classification.get("tool")
                data = classification.get("data") or {}
                
                if tool == "youtube_search_latest":
                    new_channel = data.get("channel")
                    if new_channel:
                        self.active_context = {"task": "youtube_hot_mic", "text": f"Play latest video from {new_channel}", "data": {"channel": new_channel}}
                        self._start_task(self._process_youtube_search_latest, new_channel)
                    else:
                        self.speaker.speak("Sorry, which channel would you like to search?")
                        self._start_hot_mic_listening()
                    return
                elif tool == "youtube_play_pip":
                    self._start_task(self._process_youtube_play_pip, orig_data.get("url", ""))
                    return
                elif tool == "youtube_stay_results":
                    self.active_context = None
                    self.pending_input_task = None
                    self.hud.clear_pending_action()
                    self.wake_engine.resume()
                    self.hud.set_microphone(active=False, level=12, device=self._microphone_device_name(), hot_mic=False)
                    self.speaker.speak("Alright.")
                    return
                elif tool == "youtube_search_select":
                    # Pass through to youtube_search_hot_mic handler
                    self.active_context = ctx
                    # Route to selection dispatcher
                    self._start_task(TaskDispatcher.process_youtube_search_select, self, cleaned)
                    return
                else:
                    self.speaker.speak("Sorry, was that yes or no?")
                    self._start_hot_mic_listening()
                    return

            if task_type == "youtube_search_hot_mic":
                logger.info(f"Routing YouTube search hot-mic follow-up: '{cleaned}'")
                self._hot_mic_active = False
                if hasattr(self, '_saved_vad_params') and self._saved_vad_params:
                    self.vad.silence_duration = self._saved_vad_params["silence_duration"]
                    self.vad.pre_speech_timeout = self._saved_vad_params["pre_speech_timeout"]
                    self.vad.max_record_time = self._saved_vad_params["max_record_time"]
                    self._saved_vad_params = None

                classification = self.router.classify(cleaned, hot_mic=True)
                tool = classification.get("tool")
                data = classification.get("data") or {}

                if tool == "youtube_search_select":
                    self.active_context = ctx
                    self._start_task(TaskDispatcher.process_youtube_search_select, self, cleaned)
                    return
                elif tool == "youtube_stay_results":
                    self.active_context = None
                    self.pending_input_task = None
                    self.hud.clear_pending_action()
                    self.wake_engine.resume()
                    self.hud.set_microphone(active=False, level=12, device=self._microphone_device_name(), hot_mic=False)
                    self.speaker.speak("Alright.")
                    return
                else:
                    # Try treating as a title-based selection directly
                    self.active_context = ctx
                    self._start_task(TaskDispatcher.process_youtube_search_select, self, cleaned)
                    return

            if self._is_rejection(cleaned):
                self.handle_hud_deny()
                return

            is_confirmed = self._is_confirmation(cleaned)

            if task_type == "youtube":
                logger.info(f"Routing YouTube follow-up: '{cleaned}'")
                self._start_task(self._process_youtube_task, cleaned, confirmed=is_confirmed, data_override=orig_data)
            elif task_type == "gmail":
                logger.info(f"Routing Gmail follow-up: '{cleaned}'")
                self._start_task(self._process_gmail_task, cleaned, confirmed=is_confirmed, data_override=orig_data)
            elif task_type == "calendar":
                logger.info(f"Routing Calendar follow-up: '{cleaned}'")
                self._start_task(self._process_calendar_task, cleaned, confirmed=is_confirmed, data_override=orig_data)
            elif task_type == "tasks":
                logger.info(f"Routing Tasks follow-up: '{cleaned}'")
                self._start_task(self._process_tasks_task, cleaned, confirmed=is_confirmed, data_override=orig_data)
            elif task_type == "desktop":
                self._start_task(self._process_desktop_task, cleaned, confirmed=is_confirmed, data_override=orig_data)
            return

        if self.pending_input_task:
            task_text, action, data = self.pending_input_task
            self.pending_input_task = None
            if action == "whatsapp_send":
                data["message"] = cleaned
                self._start_task(self._process_desktop_task, task_text, data_override=data)
            elif action == "whatsapp_send_browser":
                self._start_task(TaskDispatcher.process_whatsapp_browser_send, self, task_text, cleaned)
            elif action == "whatsapp_send_browser_message":
                chat_id = data.get("chat_id")
                contact_name = data.get("contact_name")
                send_immediately = data.get("send_immediately", False)
                
                current_chat = self.whatsapp._orchestrator._get_current_chat()
                active_id = current_chat.get("id") if current_chat else None
                if not active_id:
                    active_id = self.whatsapp.context.active_chat_id
                
                if active_id != chat_id:
                    self.whatsapp.browser_navigate_to_chat(chat_id)
                    
                self.whatsapp.context.active_chat_id = chat_id
                self.whatsapp.context.active_chat_name = contact_name
                
                self._start_task(TaskDispatcher.process_whatsapp_browser_send, self, task_text, cleaned, send_immediately=send_immediately)
            return

        from modules.whatsapp.state import WAState
        if self.whatsapp.is_initialized and self.whatsapp.context.state in (WAState.BROWSER_VISIBLE, WAState.MESSAGE_PREPARED):
            msg, recipient = self._extract_whatsapp_message(cleaned)
            if msg is not None:
                send_immediately = False
                compound_match = re.search(r"(?i)\s+and\s+send\s+it\s*[.!?]*$", cleaned)
                if compound_match:
                    send_immediately = True
                
                if recipient:
                    self._start_task(self._process_whatsapp_browser_send_override, cleaned, recipient, msg, send_immediately=send_immediately)
                else:
                    if msg == "":
                        self.speaker.speak("What would you like to say?")
                        self.pending_input_task = (cleaned, "whatsapp_send_browser", {"recipient": ""})
                        self._start_followup_listening()
                    else:
                        self._start_task(TaskDispatcher.process_whatsapp_browser_send, self, cleaned, msg, send_immediately=send_immediately)
                return

        self._start_task(self._process_pipeline, cleaned, source=source)

    def _extract_whatsapp_message(self, text):
        cleaned = text.strip()
        
        m = re.match(
            r"^(?:send a message to|send message to|text|message|tell)\s+(.+?)\s+(?:that|saying|says)\s+(.+)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            return m.group(2).strip(), m.group(1).strip()
            
        m = re.match(
            r"^(?:send a message to|send message to|text|message|tell)\s+(.+?)\s*:\s*(.+)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            return m.group(2).strip(), m.group(1).strip()
            
        m = re.match(
            r"^send\s+(.+?)\s+(?:a message|messages)\s+(?:that|saying|says)\s+(.+)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            return m.group(2).strip(), m.group(1).strip()
            
        m = re.match(
            r"^send\s+(.+?)\s+(?:a message|messages)\s*:\s*(.+)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            return m.group(2).strip(), m.group(1).strip()
            
        m = re.match(
            r"^(?:send a message to|send message to|text|message|tell)\s+(.+)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            return "", m.group(1).strip()
            
        m = re.match(
            r"^send\s+(.+?)\s+(?:a message|messages)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            return "", m.group(1).strip()
            
        m = re.match(
            r"^(?:send a message|send message|text|tell him|tell her|say)\s+(?:that|saying|says)\s+(.+)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            return m.group(1).strip(), None
            
        m = re.match(
            r"^(?:send|type|say)\s+(.+)$",
            cleaned,
            re.IGNORECASE
        )
        if m:
            msg = m.group(1).strip()
            msg_lower = msg.lower()
            if not msg_lower.startswith(("email", "it", "the email", "to the desktop")):
                return msg, None
                
        return None, None

    def _process_whatsapp_browser_send_override(self, original_text, recipient, message, send_immediately=False, stop_event=None):
        try:
            logger.info(f"WhatsApp override start: recipient='{recipient}', message='{message}'")
            
            clean_recipient = recipient.strip()
            clean_query = re.sub(r"(?i)^(the group|group|someone named like|someone named)\s+", "", clean_recipient).strip()
            
            if re.match(r"^\+?\d+$", clean_query.replace(" ", "")):
                digits = re.sub(r"\D", "", clean_query)
                resolved_id = f"{digits}@c.us"
                contact = {"id": resolved_id, "name": clean_query}
                self._proceed_with_resolved_contact(contact, message, send_immediately)
                return

            cached_contacts = self.whatsapp.get_cached_contacts()
            matching_contacts = []
            query_words = clean_query.lower().split()
            if query_words:
                for c in cached_contacts:
                    c_name = (c.get("name") or c.get("pushname") or "").lower()
                    c_words = c_name.split()
                    match = True
                    for q_word in query_words:
                        word_match = False
                        for c_word in c_words:
                            if c_word.startswith(q_word) or q_word in c_word:
                                word_match = True
                                break
                        if not word_match:
                            match = False
                            break
                    if match:
                        matching_contacts.append(c)

            if len(matching_contacts) > 1:
                status = "disambiguate"
                alts = matching_contacts
                contact = None
            elif len(matching_contacts) == 1:
                status = "found"
                contact = matching_contacts[0]
                alts = []
            else:
                resolved = self.whatsapp.resolve_contact(clean_query)
                status = resolved.get("status", "none")
                contact = resolved.get("contact")
                alts = resolved.get("alternatives", [])

            if status == "found":
                is_fuzzy_request = "someone named like" in recipient.lower()
                
                if is_fuzzy_request:
                    contact_name = contact.get("name") or contact.get("pushname") or "Unknown"
                    self.speaker.speak(f"Did you mean {contact_name}?")
                    self.active_context = {
                        "task": "whatsapp_fuzzy_confirm",
                        "text": original_text,
                        "data": {
                            "contact": contact,
                            "message": message,
                            "send_immediately": send_immediately
                        }
                    }
                    self._start_followup_listening()
                else:
                    self._proceed_with_resolved_contact(contact, message, send_immediately)
                    
            elif status == "disambiguate":
                alt_names = [c.get("name") or c.get("pushname") or "Unknown" for c in alts]
                if len(alt_names) == 2:
                    msg_tts = f"I found two {clean_query}s. Did you mean {alt_names[0]} or {alt_names[1]}?"
                else:
                    msg_tts = f"I found {len(alts)} matching contacts. Did you mean {', '.join(alt_names[:-1])} or {alt_names[-1]}?"
                
                self.speaker.speak(msg_tts)
                self.active_context = {
                    "task": "whatsapp_disambiguate",
                    "text": original_text,
                    "data": {
                        "alternatives": alts,
                        "message": message,
                        "send_immediately": send_immediately
                    }
                }
                self._start_followup_listening()
                
            else:
                self.speaker.speak(f"I couldn't find anyone named {clean_query} in your contacts.")
                self.hud.clear_pending_action()
                
        except Exception as e:
            logger.error(f"Error in whatsapp browser override send: {e}")
            self.speaker.speak("I ran into an error trying to find that contact.")
        finally:
            if not self.active_context and not self.pending_input_task:
                TaskDispatcher.finalize_task_flow(self, stop_event)

    def _proceed_with_resolved_contact(self, contact, message, send_immediately):
        contact_id = contact["id"]
        contact_name = contact.get("name") or contact.get("pushname") or "Unknown"
        
        if not message:
            self.speaker.speak("What would you like to say?")
            self.pending_input_task = (
                f"Send message to {contact_name}",
                "whatsapp_send_browser_message",
                {
                    "chat_id": contact_id,
                    "contact_name": contact_name,
                    "send_immediately": send_immediately
                }
            )
            self._start_followup_listening()
            return

        current_chat = self.whatsapp._orchestrator._get_current_chat()
        active_id = current_chat.get("id") if current_chat else None
        if not active_id:
            active_id = self.whatsapp.context.active_chat_id
            
        if active_id != contact_id:
            self.whatsapp.browser_navigate_to_chat(contact_id)
            
        self.whatsapp.context.active_chat_id = contact_id
        self.whatsapp.context.active_chat_name = contact_name
        
        self._start_task(
            TaskDispatcher.process_whatsapp_browser_send,
            self,
            f"Send message to {contact_name}",
            message,
            send_immediately=send_immediately
        )

    def _trigger_followup_if_needed(self):
        if self.active_context or self.pending_input_task:
            time.sleep(0.4)
            self._start_followup_listening()

    def _start_followup_listening(self):
        with self._mode_lock:
            if self._mode != "idle":
                logger.info(f"Follow-up listening skipped because ATLAS is currently {self._mode}.")
                return
            self._mode = "listening"
        logger.info("Follow-up listening started.")
        self.hud.set_microphone(active=True, level=72, device=self._microphone_device_name())
        threading.Thread(target=self._capture_and_process, daemon=True).start()

    def _start_hot_mic_listening(self):
        self._hot_mic_active = True
        self._saved_vad_params = {
            "silence_duration": self.vad.silence_duration,
            "pre_speech_timeout": self.vad.pre_speech_timeout,
            "max_record_time": self.vad.max_record_time,
        }
        self.vad.pre_speech_timeout = self._hot_mic_timeout
        self.vad.silence_duration = 1.5
        self.vad.max_record_time = 20.0
        logger.info(f"Hot mic listening started (pre_speech_timeout={self._hot_mic_timeout}s, silence_duration=1.5s)")
        self.hud.set_microphone(active=True, level=85, device="Hot Mic", hot_mic=True)
        threading.Thread(target=self._capture_and_process, daemon=True).start()

    def _end_hot_mic(self, default_to_no=True):
        self._hot_mic_active = False
        if hasattr(self, '_saved_vad_params') and self._saved_vad_params:
            self.vad.silence_duration = self._saved_vad_params["silence_duration"]
            self.vad.pre_speech_timeout = self._saved_vad_params["pre_speech_timeout"]
            self.vad.max_record_time = self._saved_vad_params["max_record_time"]
            self._saved_vad_params = None
        if default_to_no:
            self.active_context = None
            self.pending_input_task = None
            self.hud.clear_pending_action()
        self.wake_engine.resume()
        self.hud.set_microphone(active=False, level=12, device=self._microphone_device_name(), hot_mic=False)
        logger.info("Hot mic ended, returning to wake-word mode.")

    def handle_hud_command(self, text):
        self._handle_input_text(text, source="hud")

    def handle_hud_confirm(self):
        self._cancel_confirm_timer()
        if self.active_context:
            self._handle_input_text("yes")
        
    def handle_hud_deny(self):
        self._cancel_confirm_timer()
        self.active_context = None
        self.pending_input_task = None
        self.hud.clear_pending_action()
        self.speaker.speak("Cancelled.")

    def _cancel_confirm_timer(self):
        if hasattr(self, '_confirm_timer') and self._confirm_timer:
            self._confirm_timer.cancel()
            self._confirm_timer = None

    def _start_task(self, func, *args, **kwargs):
        self._abort_current_task()
        self.task_stop_event.clear()
        
        is_testing = (self.__class__.__name__ in ("TestingCore", "MockCore") or os.environ.get("ATLAS_TESTING") == "true")
        
        target_func = func
        func_args = args
        func_kwargs = {**kwargs, 'stop_event': self.task_stop_event} if 'stop_event' in func.__code__.co_varnames else kwargs
        
        if is_testing:
            target_func(*func_args, **func_kwargs)
        else:
            self.task_thread = threading.Thread(target=target_func, args=func_args, kwargs=func_kwargs)
            self.task_thread.start()

    def _abort_current_task(self):
        self._cancel_confirm_timer()
        self.task_stop_event.set()
        sd.stop()
        self.hud.clear_pending_action()
        
    def _process_pipeline(self, text, stop_event=None, source="speech"):
        self._filler_played = False
        task_flow_finalized = False
        try:
            self.hud.add_conversation("system", "Pipeline", f"Input: {text}")
            logger.info(f"Pipeline started: source={source}, text={text}")
            
            if source == "speech":
                # Only play early filler for explicit informational queries to hide classification delays.
                # Do not trigger for conversational statements or simple questions.
                text_lower = text.lower()
                is_explicit_query = text_lower.startswith((
                    "what is", "what's", "who is", "who's", "where is", "where's", 
                    "how do i", "explain", "define", "calculate", "convert", "tell me about",
                    "can you tell me the difference", "what are the"
                ))
                
                if is_explicit_query:
                    self._play_filler("thought")
                    self._filler_played = True

            classification = self.router.classify(text, youtube_active=getattr(self, "_youtube_playing", False))
            intent = classification["intent"]
            logger.info(f"Gatekeeper route: {intent} (raw={classification})")
            
            if intent == Intent.STOP_ACTION.value:
                self._abort_current_task()
                self.speaker.speak("Stopping.")
                return

            if classification.get("path") in {"fast", "llm_tool"} and self._dispatch_tool_route(text, classification, stop_event):
                task_flow_finalized = True
                return

            if intent == Intent.VISION_SCREEN.value:
                if not getattr(self, '_filler_played', False):
                    self._play_filler("action")
                    self._filler_played = True
                TaskDispatcher.process_vision_screen_task(self, text, stop_event)
                task_flow_finalized = True
                return

            if intent == Intent.VISION_CAMERA.value:
                if not getattr(self, '_filler_played', False):
                    self._play_filler("action")
                    self._filler_played = True
                TaskDispatcher.process_vision_camera_task(self, text, stop_event)
                task_flow_finalized = True
                return

            memory_context = self.memory.get_context(text, limit=3)


                
            # Dynamic injection to prevent duplicate acknowledgments for Butler
            if getattr(self, '_filler_played', False) and self.persona.current == "butler":
                inj = "[SYSTEM: You already acknowledged the user. DO NOT start your response with phrases like 'Certainly, Sir', 'Yes, Sir', or 'Of course, Sir'. Go straight to the answer.]"
                memory_context = f"{memory_context}\n{inj}" if memory_context else inj

            response = self.brain.generate_response(text, route=intent, memory_context=memory_context)
            
            rem_patterns = [
                r"<REMEMBER>(.*?)</REMEMBER>",
                r"\(REMEMBER:\s*(.*?)\)"
            ]
            
            memory_saved = False
            for pattern in rem_patterns:
                rem_match = re.search(pattern, response, re.IGNORECASE)
                if rem_match:
                    fact = rem_match.group(1).strip()
                    self.memory.save_fact(fact)
                    logger.info(f"Learned new fact: {fact}")
                    response = re.sub(pattern, "", response, flags=re.IGNORECASE).strip()
                    memory_saved = True
            
            if memory_saved and not response:
                response = "Got it."

            if "TOOL:" in response:
                self._execute_local_tool(response, text, stop_event)
            elif intent == Intent.ROUTE_LOCAL_TOOL.value:
                if not (stop_event and stop_event.is_set()):
                    self.speaker.speak(response)
            elif intent == Intent.ROUTE_CLOUD_COMPLEX.value:
                if not (stop_event and stop_event.is_set()): self.speaker.speak(response)
            else:
                if not (stop_event and stop_event.is_set()): self.speaker.speak(response)
                
            self.memory.record_conversation(text, response)
            
        except Exception as e:
            logger.error(f"Pipeline error: {e}")
        finally:
            if not task_flow_finalized:
                self._finalize_task_flow(stop_event)

    def _dispatch_tool_route(self, text, classification, stop_event=None):
        intent = classification.get("intent", "")
        tool = classification.get("tool", intent)
        data = classification.get("data") or {}
        logger.info(f"Dispatching tool route: tool={tool}, intent={intent}, data={data}")

        if intent == Intent.PERSONA_SWITCH.value:
            target_persona = data.get("persona")
            if target_persona:
                ack = self.persona.switch(target_persona)
                if not (stop_event and stop_event.is_set()):
                    self.speaker.speak(ack)
            else:
                if not (stop_event and stop_event.is_set()):
                    self.speaker.speak("I'm not sure which mode to switch to.")
            return True

        if intent == Intent.GENERAL_CHAT.value:
            return False

        if intent == Intent.FAST_QUERY.value:
            if not getattr(self, '_filler_played', False):
                self._play_filler("query")
                self._filler_played = True
            TaskDispatcher.process_fast_query(self, data.get("query") or text, stop_event=stop_event)
            return True

        browser_intents = {
            Intent.YOUTUBE_PLAY.value, Intent.YOUTUBE_SEARCH.value, Intent.GMAIL_CHECK.value,
            Intent.GMAIL_SEND.value, Intent.GMAIL_GET_MESSAGE.value, Intent.GMAIL_REPLY.value,
            Intent.GMAIL_BATCH_MODIFY.value, Intent.GMAIL_URGENT.value,
            Intent.BROWSER_SEARCH.value, Intent.BROWSER_OPEN_URL.value,
            Intent.BROWSER_EXTRACT.value,
        }
        custom_filler_intents = {
            Intent.GMAIL_URGENT.value, 
            Intent.GMAIL_GET_MESSAGE.value, Intent.GMAIL_CHECK.value
        }
        if intent in browser_intents:
            if not getattr(self, '_filler_played', False) and intent not in custom_filler_intents:
                self._play_filler("query")
                self._filler_played = True
            if not self.browser_service.is_running:
                self.browser_service.start()

        action_intents = {
            Intent.DESKTOP_VOLUME.value, Intent.SPOTIFY_PLAY.value, Intent.SPOTIFY_CONTROL.value, Intent.SPOTIFY_LIKE.value,
            Intent.WHATSAPP_SEND.value, Intent.DESKTOP_LAUNCH.value, Intent.DESKTOP_HOTKEY.value,
            Intent.DESKTOP_FILE.value, Intent.DESKTOP_WORKFLOW.value, Intent.DESKTOP_CONTROL.value,
            Intent.DESKTOP_WINDOW.value, Intent.DESKTOP_SYSTEM.value,
            Intent.VISION_SCREEN.value, Intent.VISION_CAMERA.value
        }
        if intent in action_intents:
            if not getattr(self, '_filler_played', False):
                self._play_filler("action")
                self._filler_played = True

        if intent == Intent.DESKTOP_VOLUME.value:
            payload = {"app": "system", **data}
            if "action" not in payload:
                payload["action"] = tool
            TaskDispatcher.process_desktop_task(self, text, stop_event=stop_event, data_override=payload)
            return True

        if intent in (Intent.SPOTIFY_PLAY.value, Intent.SPOTIFY_CONTROL.value, Intent.SPOTIFY_LIKE.value):
            payload = {"app": "spotify", **data}
            if intent == Intent.SPOTIFY_PLAY.value:
                payload.setdefault("action", "play")
            elif intent == Intent.SPOTIFY_LIKE.value:
                # If tool was spotify_unlike etc, action might be missing if fast-rule data override isn't perfectly mapped
                # but Gatekeeper/LLM data usually provides it. We can default to like if missing.
                payload.setdefault("action", "like")
            TaskDispatcher.process_desktop_task(self, text, stop_event=stop_event, data_override=payload)
            return True

        if intent == Intent.WHATSAPP_SEND.value:
            payload = {"app": "whatsapp", "action": "send", **data}
            TaskDispatcher.process_desktop_task(self, text, stop_event=stop_event, data_override=payload)
            return True

        if intent == Intent.WHATSAPP_CHECK.value:
            default_action = data.pop("action", "check") if isinstance(data, dict) else "check"
            payload = {"app": "whatsapp", "action": default_action, **data}
            TaskDispatcher.process_desktop_task(self, text, stop_event=stop_event, data_override=payload)
            return True

        if intent in (Intent.DESKTOP_LAUNCH.value, Intent.DESKTOP_HOTKEY.value, Intent.DESKTOP_FILE.value, Intent.DESKTOP_WORKFLOW.value, Intent.DESKTOP_CONTROL.value):
            TaskDispatcher.process_desktop_task(self, text, stop_event=stop_event, data_override=data)
            return True

        if intent in (Intent.DESKTOP_WINDOW.value, Intent.DESKTOP_SYSTEM.value):
            TaskDispatcher.process_desktop_task(self, text, stop_event=stop_event, data_override=data)
            return True

        tool = classification.get("tool", intent)
        if intent in (Intent.YOUTUBE_PLAY.value, Intent.YOUTUBE_SEARCH.value) or tool.startswith("youtube_"):
            if tool == "youtube_search_latest":
                channel = data.get("channel", "")
                if not channel and data.get("query"):
                    channel = data["query"]
                if not channel:
                    channel_match = re.search(r"(?:from|by)\s+(.+?)\s*[.!?]*$", text)
                    channel = channel_match.group(1).strip() if channel_match else ""
                if not channel and data.get("contextual"):
                    if self.active_context and self.active_context.get("data", {}).get("channel"):
                        channel = self.active_context["data"]["channel"]
                TaskDispatcher.process_youtube_search_latest(self, channel, stop_event=stop_event)
                return True
            if tool == "youtube_search":
                query = data.get("query", "")
                if not query:
                    query_match = re.search(r"(?:search|find)\s+(?:on\s+|in\s+)?youtube\s+(?:for\s+)?(.+?)\s*[.!?]*$", text, re.IGNORECASE)
                    query = query_match.group(1).strip() if query_match else ""
                TaskDispatcher.process_youtube_search(self, query, stop_event=stop_event)
                return True
            if tool == "youtube_search_select":
                TaskDispatcher.process_youtube_search_select(self, text, stop_event=stop_event)
                return True
            if tool == "youtube_play_pip":
                video_url = data.get("url", "")
                if not video_url and self.active_context and self.active_context.get("data", {}).get("url"):
                    video_url = self.active_context["data"]["url"]
                if video_url:
                    TaskDispatcher.process_youtube_play_pip(self, video_url, stop_event=stop_event)
                else:
                    TaskDispatcher.process_youtube_task(self, text, stop_event=stop_event, data_override=data)
                return True
            if tool == "youtube_stay_results":
                TaskDispatcher.process_youtube_stay_results(self, stop_event=stop_event)
                return True
            if tool == "youtube_pause":
                TaskDispatcher.process_youtube_pause(self, stop_event=stop_event)
                return True
            if tool == "youtube_resume":
                TaskDispatcher.process_youtube_resume(self, stop_event=stop_event)
                return True
            if tool == "youtube_next":
                TaskDispatcher.process_youtube_next(self, stop_event=stop_event)
                return True
            if tool == "youtube_prev":
                TaskDispatcher.process_youtube_prev(self, stop_event=stop_event)
                return True
            payload = {"action": data.get("action", "play"), **data}
            TaskDispatcher.process_youtube_task(self, text, stop_event=stop_event, data_override=payload)
            return True

        if tool.startswith("whatsapp_"):
            payload = dict(data)
            payload.setdefault("app", "whatsapp")
            payload.setdefault("action", tool.removeprefix("whatsapp_"))
            TaskDispatcher.process_desktop_task(self, text, stop_event=stop_event, data_override=payload)
            return True

        if intent in (Intent.GMAIL_CHECK.value, Intent.GMAIL_SEND.value, Intent.GMAIL_GET_MESSAGE.value, Intent.GMAIL_REPLY.value, Intent.GMAIL_BATCH_MODIFY.value, Intent.GMAIL_URGENT.value):
            payload = dict(data)
            if intent == Intent.GMAIL_CHECK.value:
                payload.setdefault("action", "check")
            if intent == Intent.GMAIL_SEND.value:
                payload.setdefault("action", "send")
                if "recipient" in payload and "to" not in payload:
                    payload["to"] = payload.pop("recipient")
            if intent == Intent.GMAIL_GET_MESSAGE.value:
                payload.setdefault("action", "get_message")
            if intent == Intent.GMAIL_REPLY.value:
                payload.setdefault("action", "reply")
                if self.active_context and self.active_context.get("data", {}).get("thread_id"):
                    payload.setdefault("thread_id", self.active_context["data"]["thread_id"])
            if intent == Intent.GMAIL_BATCH_MODIFY.value:
                payload.setdefault("action", "batch_modify")
            if intent == Intent.GMAIL_URGENT.value:
                payload.setdefault("action", "urgent")
                
            if intent in (Intent.GMAIL_URGENT.value, Intent.GMAIL_GET_MESSAGE.value, Intent.GMAIL_CHECK.value):
                self.speaker.speak_async("Reading your email..." if intent == Intent.GMAIL_GET_MESSAGE.value else "Checking your emails...")
                
            TaskDispatcher.process_gmail_task(self, text, stop_event=stop_event, data_override=payload or None)
            return True

        if intent in (Intent.CALENDAR_LIST.value, Intent.CALENDAR_CREATE.value, Intent.CALENDAR_FREEBUSY.value, Intent.CALENDAR_DELETE.value, Intent.CALENDAR_UPDATE.value):
            payload = dict(data)
            if intent == Intent.CALENDAR_LIST.value:
                payload.setdefault("action", "list_events")
            if intent == Intent.CALENDAR_CREATE.value:
                payload.setdefault("action", "create_event")
            if intent == Intent.CALENDAR_FREEBUSY.value:
                payload.setdefault("action", "freebusy")
            if intent == Intent.CALENDAR_DELETE.value:
                payload.setdefault("action", "delete_event")
            if intent == Intent.CALENDAR_UPDATE.value:
                payload.setdefault("action", "update_event")
            TaskDispatcher.process_calendar_task(self, text, stop_event=stop_event, data_override=payload or None)
            return True

        if intent in (Intent.TASKS_CREATE.value, Intent.TASKS_LIST.value, Intent.TASKS_COMPLETE.value, Intent.TASKS_DELETE.value, Intent.TASKS_MOVE.value):
            payload = dict(data)
            if intent == Intent.TASKS_CREATE.value:
                payload.setdefault("action", "create_task")
            if intent == Intent.TASKS_LIST.value:
                payload.setdefault("action", "list_tasks")
            if intent == Intent.TASKS_COMPLETE.value:
                payload.setdefault("action", "complete_task")
            if intent == Intent.TASKS_DELETE.value:
                payload.setdefault("action", "delete_task")
            if intent == Intent.TASKS_MOVE.value:
                payload.setdefault("action", "move_task")
            TaskDispatcher.process_tasks_task(self, text, stop_event=stop_event, data_override=payload or None)
            return True

        if intent in (Intent.BROWSER_SEARCH.value, Intent.BROWSER_OPEN_URL.value, Intent.BROWSER_EXTRACT.value):
            TaskDispatcher.process_browser_task(self, data.get("query") or data.get("url") or text, stop_event=stop_event)
            return True


        if intent == Intent.VISION_SCREEN.value:
            TaskDispatcher.process_vision_screen_task(self, data.get("question") or text, stop_event=stop_event)
            return True

        if intent == Intent.VISION_CAMERA.value:
            TaskDispatcher.process_vision_camera_task(self, data.get("question") or text, stop_event=stop_event)
            return True

        return False

    def _is_question(self, text):
        text = text.strip().lower()
        if text.endswith('?'):
            return True
        question_words = ["what", "when", "where", "who", "whom", "which", "whose", "why", "how", "can", "could", "would", "should", "is", "are", "do", "does", "did", "will", "tell", "explain"]
        first_word = text.split()[0] if text else ""
        if first_word in question_words:
            return True
        return False

    def _play_filler(self, filler_type, force=False):
        if getattr(self, "_filler_played", False) and not force:
            return
        self._filler_played = True
        import random
        persona = self.persona.current
        phrases = {
            "butler": {
                "action": ["Right away, Sir.", "At once, Sir.", "I shall see to it immediately, Sir."],
                "query": ["Let me check that, Sir.", "Retrieving the requested data, Sir.", "Allow me to look that up, Sir."],
                "thought": ["Just a moment, Sir.", "Allow me to process that, Sir.", "One moment, Sir."],
            },
            "friend": {
                "action": ["On it.", "You got it.", "Consider it done."],
                "query": ["Let me look that up.", "Checking now.", "I'm on it, give me a sec."],
                "thought": ["Give me a second.", "Let me think...", "Hold on a sec."],
            }
        }
        fallback = {"action": ["Processing."], "query": ["Checking."], "thought": ["Thinking."]}
        
        pool = phrases.get(persona, fallback).get(filler_type, ["Just a moment."])
        phrase = random.choice(pool)
        self.speaker.speak_async(phrase)

    def _naturalize(self, text):
        if not text or text.endswith("?") or len(text) < 30:
            return text
        try:
            return self.brain.naturalize(text)
        except Exception:
            return text

    def _parse_brain_params(self, tool_text):
        after_name = re.sub(r"^TOOL:\s*[a-zA-Z_]+", "", tool_text).strip()
        pairs = re.findall(r'(\w+)=([\w+\-%.]+)', after_name)
        if not pairs:
            return None
        return {k: urllib.parse.unquote_plus(v) for k, v in pairs}

    def _brain_params_to_data_override(self, brain_params):
        if not brain_params:
            return None

        query = brain_params.get("track") or brain_params.get("song") or brain_params.get("query")
        if query:
            override = {"query": query, "type": "track"}
            artist = brain_params.get("artist")
            if artist:
                override["query"] = f"{query} {artist}"
                override["artist"] = artist
            if brain_params.get("album"):
                override["query"] = brain_params["album"]
                override["type"] = "album"
            return override

        album = brain_params.get("album")
        if album:
            return {"query": album, "type": "album"}

        playlist = brain_params.get("playlist")
        if playlist:
            return {"query": playlist, "type": "playlist"}

        return None

    def _execute_local_tool(self, tool_text, original_text, stop_event=None):
        TaskDispatcher.execute_local_tool(self, tool_text, original_text, stop_event)

    def _execute_spotify_tool(self, tool_name, original_text, stop_event=None):
        TaskDispatcher.execute_spotify_tool(self, tool_name, original_text, stop_event)

    def _finalize_task_flow(self, stop_event=None):
        TaskDispatcher.finalize_task_flow(self, stop_event)

    def _process_youtube_task(self, text, stop_event=None, confirmed=False, data_override=None):
        TaskDispatcher.process_youtube_task(self, text, stop_event, confirmed, data_override)

    def _process_youtube_search_latest(self, channel, stop_event=None):
        TaskDispatcher.process_youtube_search_latest(self, channel, stop_event)

    def _process_youtube_search(self, query, stop_event=None):
        TaskDispatcher.process_youtube_search(self, query, stop_event)

    def _process_youtube_play_pip(self, video_url, stop_event=None):
        TaskDispatcher.process_youtube_play_pip(self, video_url, stop_event)

    def _process_gmail_task(self, text, stop_event=None, confirmed=False, data_override=None):
        TaskDispatcher.process_gmail_task(self, text, stop_event, confirmed, data_override)

    def _process_calendar_task(self, text, stop_event=None, confirmed=False, data_override=None):
        TaskDispatcher.process_calendar_task(self, text, stop_event, confirmed, data_override)

    def _process_tasks_task(self, text, stop_event=None, confirmed=False, data_override=None):
        TaskDispatcher.process_tasks_task(self, text, stop_event, confirmed, data_override)

    def _process_desktop_task(self, text, stop_event=None, confirmed=False, data_override=None):
        TaskDispatcher.process_desktop_task(self, text, stop_event, confirmed, data_override)

    def _process_browser_task(self, text, stop_event=None):
        TaskDispatcher.process_browser_task(self, text, stop_event)

    def _process_fast_query(self, text, stop_event=None):
        TaskDispatcher.process_fast_query(self, text, stop_event)

    def _process_general_chat(self, text, stop_event=None):
        TaskDispatcher.process_general_chat(self, text, stop_event)

    def _process_vision_screen_task(self, text, stop_event=None):
        TaskDispatcher.process_vision_screen_task(self, text, stop_event)

    def _process_vision_camera_task(self, text, stop_event=None):
        TaskDispatcher.process_vision_camera_task(self, text, stop_event)

    def _warm_up_models(self):
        logger.info("Starting model warm-up...")
        for attempt in range(3):
            try:
                self.brain.warmup()
                break
            except Exception as e:
                if attempt < 2:
                    logger.warning(f"Brain warm-up attempt {attempt+1} failed, retrying... ({e})")
                    time.sleep(2.0)
                else:
                    logger.warning(f"Brain warm-up failed after 3 attempts: {e}")
        try:
            self.router.warmup()
            logger.info("All models warmed up and ready.")
        except Exception as e:
            logger.warning(f"Gatekeeper warm-up failed: {e}")

    def _play_chime(self):
        try:
            import winsound
            import os
            abs_path = os.path.abspath(self._chime_path)
            winsound.PlaySound(abs_path, winsound.SND_FILENAME)
        except: pass

    def _ensure_chime(self):
        if os.path.exists(self._chime_path): return
        try:
            import scipy.io.wavfile as wav_write
            os.makedirs(os.path.dirname(self._chime_path), exist_ok=True)
            fs, duration = 22050, 0.28
            t = np.linspace(0, duration, int(fs * duration), endpoint=False)
            tone = np.sin(2 * np.pi * 880.0 * t)
            chime = (tone * 0.15 * 32767).astype(np.int16)
            wav_write.write(self._chime_path, fs, chime)
        except: pass

    def _microphone_device_name(self):
        try: return self.config.get("audio", {}).get("input_device", "Default")
        except: return "Default"

    def _remember_assistant_result(self, res):
        if res: self.last_assistant_result = res

    def _speak_status_async(self, text):
        self._wait_for_status_speech(0.1)
        self.status_speech_thread = threading.Thread(target=self.speaker.speak, args=(text,), daemon=True)
        self.status_speech_thread.start()

    def _wait_for_status_speech(self, timeout=None):
        if self.status_speech_thread and self.status_speech_thread.is_alive():
            self.status_speech_thread.join(timeout=timeout)

    def _is_confirmation(self, text):
        cleaned = re.sub(r"[^\w\s]", "", text).strip().lower()
        if cleaned in {"yes", "yeah", "yep", "confirm", "do it", "watch it", "play it", "ok", "okay", "sure", "that one"}:
            return True
        if re.search(r"(?i)\b(?:yes|play\s+it|that\s+one|sure)\b", cleaned):
            return True
        return False

    def _is_rejection(self, text):
        cleaned = re.sub(r"[^\w\s]", "", text).strip().lower()
        if cleaned in {"no", "nope", "cancel", "stop", "dont", "abort", "nah", "skip", "not this one"}:
            return True
        if re.search(r"(?i)\b(?:no|nah|don'?t|skip|cancel)\b", cleaned):
            return True
        return False

    def _toggle_ai_mode(self, enabled):
        if "browser" not in self.config:
            self.config["browser"] = {}
        self.config["browser"]["ai_mode"] = enabled
        
        config_path = "config/settings.yaml"
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                content = f.read()
            
            new_val = "true" if enabled else "false"
            if re.search(r"^\s*ai_mode:\s*(true|false)", content, flags=re.MULTILINE):
                content = re.sub(r"^\s*ai_mode:\s*(true|false)", f"  ai_mode: {new_val}", content, flags=re.MULTILINE)
            else:
                # Fallback if the line somehow got deleted, though it shouldn't
                pass
            
            with open(config_path, "w", encoding="utf-8") as f:
                f.write(content)
            logger.info(f"AI search mode toggled to {enabled}")
        except Exception as e:
            logger.error(f"Failed to save AI mode to settings: {e}")

    def get_active_email_session(self):
        from core.composition_sessions import SessionManager
        session = SessionManager().get_active_session()
        if session:
            return session.to_dict()
        return None

    def update_active_email_session(self, data):
        from core.composition_sessions import SessionManager
        session_mgr = SessionManager()
        for field in ["recipient", "sender", "subject", "body"]:
            if field in data:
                session_mgr.update_field(field, data[field], modified_by="ui")

    def commit_active_email_session_action(self, action, instruction=None):
        from core.composition_sessions import SessionManager
        session_mgr = SessionManager()
        session = session_mgr.get_active_session()
        if not session:
            return

        action_upper = action.upper()
        if action_upper == "SEND" or action_upper == "COMMIT_SEND":
            recipient = session.recipient.strip()
            if not recipient or "@" not in recipient:
                self.speaker.speak("The recipient email address appears to be invalid. Please check and try again.")
                return

            self.speaker.speak_async("Sending email...")
            ok, msg = self.gmail.send_email_from_session(session)
            if ok:
                session.status = "sent"
                self.speaker.speak("Email sent.")
                self._learn_from_session(session)
                session_mgr.destroy_session()
                self.active_context = None
                self.pending_input_task = None
                self.wake_engine.resume()
            else:
                self.speaker.speak(f"Failed to send email. {msg}")

        elif action_upper == "DRAFT" or action_upper == "COMMIT_DRAFT" or action_upper == "SAVE_DRAFT":
            self.speaker.speak_async("Saving draft...")
            ok, msg = self.gmail.save_draft_from_session(session)
            if ok:
                session.status = "draft"
                self.speaker.speak("Saved to drafts.")
                self._learn_from_session(session)
                session_mgr.destroy_session()
                self.active_context = None
                self.pending_input_task = None
                self.wake_engine.resume()
            else:
                self.speaker.speak(f"Failed to save draft. {msg}")

        elif action_upper == "DISCARD" or action_upper == "COMMIT_DISCARD" or action_upper == "ABORT":
            self.speaker.speak("Discarded.")
            session_mgr.destroy_session()
            self.active_context = None
            self.pending_input_task = None
            self.wake_engine.resume()

        elif action_upper == "REGENERATE":
            session.regenerate_count += 1
            user_name = self.config.get("system", {}).get("user_name", "Aditya")
            self.speaker.speak_async("Regenerating email content...")

            from core.email_composer import EmailComposer
            composer = EmailComposer(self.brain)

            new_subject, new_body = composer.compose(
                recipient_name=session.recipient,
                user_name=user_name,
                context_info=session.context_info,
                details=session.details,
                previous_body=session.body,
                previous_subject=session.subject,
                instruction=instruction or "make it better"
            )
            session.subject = new_subject
            session.body = new_body
            self.speaker.speak("Preview updated.")

        elif action_upper == "APPEND" or action_upper == "VOICE_APPEND":
            self.email_session_expecting_append = True
            self.speaker.speak("What would you like to add?")
            self._start_hot_mic_listening()

    def _handle_email_composition_input(self, cleaned, source):
        from core.composition_sessions import SessionManager
        session_mgr = SessionManager()
        session = session_mgr.get_active_session()
        if not session:
            return

        is_expecting_append = getattr(self, "email_session_expecting_append", False)
        self.email_session_expecting_append = False

        normalized = cleaned.lower().strip()

        send_match = re.match(r"^(send|send it|send the email|yes send)", normalized)
        discard_match = re.match(r"^(discard|abort|delete|cancel|forget it)", normalized)
        draft_match = re.match(r"^(save as draft|draft it|save draft)", normalized)

        edit_match = re.match(
            r"^(?:change|edit|update|make)\s+(?:the\s+)?(subject|body|recipient|to|from|sender)\s+(?:to|is)\s+(.+)$",
            normalized
        )

        regen_match = re.match(
            r"^(regenerate|rewrite|make it more formal|make it casual|make it shorter|make it longer|shorter|longer|more formal|more casual)$",
            normalized
        )

        append_match = re.match(r"^(?:add|append|also mention)\s+(.+)$", normalized)

        if send_match:
            self.commit_active_email_session_action("SEND")
        elif discard_match:
            self.commit_active_email_session_action("DISCARD")
        elif draft_match:
            self.commit_active_email_session_action("DRAFT")
        elif edit_match:
            field = edit_match.group(1).strip()
            if field == "to":
                field = "recipient"
            elif field == "from":
                field = "sender"
            val = edit_match.group(2).strip()

            if field == "recipient":
                val = val.replace(" ", "")
                if "@" not in val:
                    val += "@gmail.com"

            session_mgr.update_field(field, val, modified_by="voice")
            self.speaker.speak(f"{field.capitalize()} updated.")
            self.wake_engine.resume()
        elif regen_match:
            instruction = regen_match.group(1).strip()
            self.commit_active_email_session_action("REGENERATE", instruction=instruction)
            self.wake_engine.resume()
        elif append_match:
            append_text = append_match.group(1).strip()
            self.commit_active_email_session_action("REGENERATE", instruction=f"Professionally incorporate/add this: {append_text}")
            self.wake_engine.resume()
        else:
            if is_expecting_append:
                self.commit_active_email_session_action("REGENERATE", instruction=f"Professionally incorporate/add this: {cleaned}")
                self.wake_engine.resume()
            else:
                recipient_name = session.recipient.split("@")[0]
                self.speaker.speak(f"We're still working on the email to {recipient_name}. Did you want to send it, edit it, or discard it?")
                self.wake_engine.resume()

    def resolve_recipient_email(self, recipient_raw):
        name_clean = recipient_raw.strip().lower()
        if "@" in name_clean:
            return name_clean

        memories = self.memory.search(name_clean, collection="facts", limit=5)
        for mem in memories:
            email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', mem)
            if email_match:
                logger.info(f"Resolved recipient email '{email_match.group(0)}' from memory: {mem}")
                return email_match.group(0)

        sanitized = re.sub(r'\s+', '', name_clean)
        return f"{sanitized}@gmail.com"

    def _learn_from_session(self, session):
        try:
            recipient = session.recipient
            context_info = session.context_info

            memories = self.memory.search(recipient, collection="facts", limit=1)
            if not memories:
                fact = f"Contact: {recipient} is associated with {context_info or 'email conversations'}."
                self.memory.save_fact(fact, importance=4)
                logger.info(f"Learned new contact fact: {fact}")

            if "omx technologies" in context_info.lower() or "omx" in context_info.lower():
                fact = f"OMX Technologies is associated with contact {recipient}."
                self.memory.save_fact(fact, importance=4)
                logger.info(f"Learned company mapping: {fact}")

            if session.regenerate_count >= 3:
                fact = f"Procedural preference: For email templates regarding {context_info or 'general topics'}, user prefers a modified format."
                self.memory.save_fact(fact, importance=3)
                logger.info(f"Learned tone preference fact: {fact}")

            orig = session.original_body.strip()
            final = session.body.strip()
            if orig and final and orig != final:
                fact = f"Preference hint: When writing emails about {context_info or 'topics'}, user prefers to make edits like: {final[:100]}..."
                self.memory.save_fact(fact, importance=3)
                logger.info(f"Learned email preference hint from corrections.")
        except Exception as e:
            logger.error(f"Error learning from email session: {e}")

if __name__ == "__main__": AtlasCore().start()
