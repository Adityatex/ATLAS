import os
import re
import threading
import time
import urllib.parse
import sounddevice as sd
from core.logger import logger
from core.tools.desktop_apps import DesktopAppIntent

class TaskDispatcher:
    @staticmethod
    def execute_local_tool(core, tool_text, original_text, stop_event=None):
        """Parses 'TOOL: tool_name' and executes the corresponding agent."""
        try:
            # Simple regex parser for 'TOOL: name'
            match = re.search(r"TOOL:\s*([a-zA-Z_]+)", tool_text)
            if not match:
                core.speaker.speak(tool_text.replace("TOOL:", ""))
                return

            tool_name = match.group(1).lower()
            
            # 1. Robust Tool Mapping (Fix Hallucinations)
            tool_mapping = {
                "search_media": "youtube_play",
                "define": "browser_search",
                "news_aggregator": "browser_search",
                "web_search": "browser_search",
                "google_search": "browser_search"
            }
            if tool_name in tool_mapping:
                logger.info(f"Mapping hallucinated tool '{tool_name}' -> '{tool_mapping[tool_name]}'")
                tool_name = tool_mapping[tool_name]

            logger.info(f"Executing Local Tool: {tool_name}")

            # Extract brain-level params (e.g. track=Blinding+Lights) and convert to data_override
            brain_params = core._parse_brain_params(tool_text)
            data_override = core._brain_params_to_data_override(brain_params)

            # 2. Execution Dispatch
            if tool_name in ("youtube_play",) or ("youtube" in original_text.lower() and tool_name.startswith("media_")):
                TaskDispatcher.process_youtube_task(core, original_text, stop_event=stop_event)

            elif tool_name in ("youtube_search_latest",):
                TaskDispatcher.process_youtube_search_latest(core, original_text, stop_event=stop_event)

            elif tool_name in ("youtube_play_pip",):
                TaskDispatcher.process_youtube_play_pip(core, original_text, stop_event=stop_event)

            elif tool_name in ("youtube_stay_results",):
                TaskDispatcher.process_youtube_stay_results(core, stop_event=stop_event)

            elif tool_name in ("youtube_pause",):
                TaskDispatcher.process_youtube_pause(core, stop_event=stop_event)

            elif tool_name in ("youtube_resume",):
                TaskDispatcher.process_youtube_resume(core, stop_event=stop_event)

            elif tool_name in ("youtube_next",):
                TaskDispatcher.process_youtube_next(core, stop_event=stop_event)

            elif tool_name in ("youtube_prev",):
                TaskDispatcher.process_youtube_prev(core, stop_event=stop_event)

            elif tool_name == "gmail_agent" or ("gmail" in original_text.lower() or "email" in original_text.lower()):
                TaskDispatcher.process_gmail_task(core, original_text, stop_event=stop_event)

            elif tool_name == "calendar_agent" or ("calendar" in original_text.lower() or "schedule" in original_text.lower()):
                TaskDispatcher.process_calendar_task(core, original_text, stop_event=stop_event)

            elif tool_name == "tasks_agent" or tool_name.startswith("tasks_") or ("task" in original_text.lower() or "tasks" in original_text.lower() or "plate" in original_text.lower()):
                TaskDispatcher.process_tasks_task(core, original_text, stop_event=stop_event)

            elif tool_name == "browser_search" or any(w in original_text.lower() for w in ["search", "what is", "who is", "meaning of"]):
                TaskDispatcher.process_browser_task(core, original_text, stop_event=stop_event)

            elif tool_name in ("spotify_like", "spotify_unlike", "spotify_save_album", "spotify_remove_album"):
                TaskDispatcher.execute_spotify_tool(core, tool_name, original_text, stop_event=stop_event)

            elif tool_name.startswith(("desktop_control", "media_", "volume_control")):
                TaskDispatcher.process_desktop_task(core, original_text, stop_event=stop_event, data_override=data_override)

            else:
                logger.warning(f"Unknown tool '{tool_name}', falling back to intent parsing")
                TaskDispatcher.process_desktop_task(core, original_text, stop_event=stop_event, data_override=data_override)

        except Exception as e:
            logger.error(f"Tool execution error: {e}")
            core.speaker.speak("I ran into an error trying to execute that task.")

    @staticmethod
    def execute_spotify_tool(core, tool_name, original_text, stop_event=None):
        action_map = {
            "spotify_like": "like",
            "spotify_unlike": "unlike",
            "spotify_save_album": "save_album",
            "spotify_remove_album": "remove_album",
        }
        action = action_map.get(tool_name)
        if not action:
            return
        intent = DesktopAppIntent("spotify", action, {}, original_text)
        result = core.desktop.run_app_task(intent, stop_event=stop_event)
        core.speaker.speak(core._naturalize(core.desktop.format_speech_output(result)))

    @staticmethod
    def finalize_task_flow(core, stop_event=None):
        if stop_event and stop_event.is_set():
            logger.info("Task flow finalized: task was stopped; re-arming wake word.")
            core.wake_engine.resume()
            return
        if core.active_context or core.pending_input_task:
            logger.info("Task flow finalized: follow-up input required.")
            core._trigger_followup_if_needed()
        else:
            logger.info("Task flow finalized: no follow-up required; re-arming wake word.")
            core.wake_engine.resume()

    @staticmethod
    def process_youtube_task(core, text, stop_event=None, confirmed=False, data_override=None):
        try:
            logger.info(f"YouTube task started: text={text}, confirmed={confirmed}, data_override={data_override}")
            result = core.youtube_agent.run_command(text, confirmed=confirmed, stop_event=stop_event, data_override=data_override)
            logger.info(
                f"YouTube result: action={result.action}, "
                f"requires_confirmation={result.requires_confirmation}, requires_input={getattr(result, 'requires_input', False)}"
            )
            response = result.user_message

            if result.requires_confirmation:
                core.active_context = {"task": "youtube", "text": text, "data": result.data}
                core.hud.set_pending_action(command=text, category="youtube", title="YouTube", preview=result.user_message, target="YouTube")
                
                # Step 1: Just show search results while asking
                if result.action == "search_result":
                    if not core.browser_service.is_running: core.browser_service.start()
                    if result.data.get("query"):
                        core.browser_service.open_youtube(result.data.get("query"))
                    elif result.data.get("url"):
                        core.browser_service.navigate(result.data.get("url"))

                # Step 2: User chose Summary - Check current page first, then navigate if needed
                elif result.action == "provide_summary":
                    if not core.browser_service.is_running: core.browser_service.start()
                    
                    # 1. Check current page (Search Results) - Wait up to 5 seconds for it to appear
                    native_summary = None
                    for _ in range(10): # 10 * 0.5s = 5s
                        native_summary = core.browser_service.get_youtube_summary()
                        if native_summary and len(native_summary) > 40: break
                        time.sleep(0.5)
                    
                    # 2. If not found on search page, try navigating to the video
                    if (not native_summary or len(native_summary) < 40) and result.data.get("url"):
                        logger.info("Summary not found on search page, navigating to video...")
                        core.browser_service.navigate(result.data.get("url"))
                        time.sleep(2.0)
                        core.browser_service.pause_youtube_video()
                        time.sleep(2.0)
                        native_summary = core.browser_service.get_youtube_summary()
                    
                    if native_summary:
                        response = f"Sure. Here's the native summary: {native_summary}. Would you like to play the video now?"
                        core.hud.set_browser(status="success", result=f"Summary: {native_summary[:100]}...")
                        # Update context so "Yes" plays the video
                        result.data["action"] = "pending_decision" 
                    else:
                        response = "I couldn't find a native summary for this video. Would you like to watch it anyway?"
                        # Keep context so "Yes" plays the video
                        result.data["action"] = "pending_decision"
                
                if not (stop_event and stop_event.is_set()): core.speaker.speak(core._naturalize(response))
                # Re-set context to ensure follow-ups (like "Yes") work correctly
                core.active_context = {"task": "youtube", "text": text, "data": result.data}
                return

            # Final Action: Start Playback
            if result.action == "play_video":
                if not core.browser_service.is_running: core.browser_service.start()
                if result.data.get("url"):
                    # Check if we are already on the right page
                    core.browser_service.navigate(result.data.get("url"))
                    time.sleep(1.0)
                
                # Ensure it's playing (idempotent)
                core.browser_service.play_youtube_video()
                
                # AUTO-PiP: Trigger PiP (BrowserOS stays open for viewing)
                time.sleep(0.5)
                core.browser_service.toggle_pip(True)
                
                core.hud.set_browser(status="executing", target="YouTube", result=f"Playing: {result.data.get('title', 'Video')}")
                if not (stop_event and stop_event.is_set()): core.speaker.speak(core._naturalize(response))
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_gmail_task(core, text, stop_event=None, confirmed=False, data_override=None):
        try:
            logger.info(f"Gmail task started: text={text}, confirmed={confirmed}, data_override={data_override}")

            action = ""
            if data_override:
                action = data_override.get("action", "")
            else:
                parsed = core.gmail._parse(text)
                if parsed:
                    action = parsed.get("action", "")

            was_running = core.browser_service.is_running
            if not was_running:
                core.browser_service.start()
                
            for _ in range(10):
                if core.browser_service.open_gmail():
                    break
                time.sleep(1.0)

            persona_val = core.persona.current if hasattr(core, "persona") else "butler"
            result = core.gmail.run_command(text, confirmed=confirmed, stop_event=stop_event, data_override=data_override, persona=persona_val)
            logger.info(
                f"Gmail result: action={result.action}, requires_confirmation={result.requires_confirmation}, "
                f"requires_input={result.requires_input}"
            )
            if result.requires_input or result.requires_confirmation:
                core.active_context = {"task": "gmail", "text": text, "data": result.data}
                core.hud.set_pending_action(command=text, category="gmail", title="Gmail", preview=result.input_prompt or result.confirmation_prompt, target="Gmail")

                if not (stop_event and stop_event.is_set()): core.speaker.speak(result.input_prompt or result.confirmation_prompt)
                return

            if not (stop_event and stop_event.is_set()): core.speaker.speak(result.user_message)
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_calendar_task(core, text, stop_event=None, confirmed=False, data_override=None):
        try:
            logger.info(f"Calendar task started: text={text}, confirmed={confirmed}, data_override={data_override}")

            was_running = core.browser_service.is_running
            if not was_running:
                core.browser_service.start()
                
            for _ in range(10):
                if core.browser_service.open_calendar():
                    break
                time.sleep(1.0)

            result = core.calendar.run_command(text, confirmed=confirmed, stop_event=stop_event, data_override=data_override)
            logger.info(
                f"Calendar result: action={result.action}, requires_confirmation={result.requires_confirmation}, "
                f"requires_input={result.requires_input}"
            )
            if result.requires_input or result.requires_confirmation:
                core.active_context = {"task": "calendar", "text": text, "data": result.data}
                core.hud.set_pending_action(
                    command=text,
                    category="calendar",
                    title="Calendar",
                    preview=result.input_prompt or result.confirmation_prompt,
                    target="Calendar",
                )
                if not (stop_event and stop_event.is_set()):
                    core.speaker.speak(result.input_prompt or result.confirmation_prompt)
                return

            if not (stop_event and stop_event.is_set()):
                core.speaker.speak(core._naturalize(result.user_message))
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_desktop_task(core, text, stop_event=None, confirmed=False, data_override=None):
        try:
            logger.info(f"Desktop task started: text={text}, confirmed={confirmed}, data_override={data_override}")
            result = core.desktop.run_command(text, confirmed=confirmed, stop_event=stop_event, data_override=data_override)
            logger.info(
                f"Desktop result: target={result.target}, action={result.action}, "
                f"requires_confirmation={result.requires_confirmation}, requires_input={result.requires_input}"
            )
            response = core.desktop.format_speech_output(result)

            if result.requires_input or result.requires_confirmation:
                if result.action == "whatsapp_send" and result.requires_input:
                    core.pending_input_task = (text, "whatsapp_send", result.data)
                else:
                    core.active_context = {"task": "desktop", "text": text, "data": result.data}
                core.hud.set_pending_action(
                    command=text, 
                    category="desktop", 
                    title="Desktop", 
                    preview=result.input_prompt or result.confirmation_prompt, 
                    target=result.target or "System"
                )
                if result.requires_confirmation and result.confirmation_timeout > 0:
                    timeout = result.confirmation_timeout
                    logger.info(f"Starting confirmation timeout: {timeout}s for action={result.action}")
                    core._confirm_timer = threading.Timer(
                        timeout,
                        core.handle_hud_deny,
                    )
                    core._confirm_timer.daemon = True
                    core._confirm_timer.start()
                if not (stop_event and stop_event.is_set()): core.speaker.speak(response)
                return

            if not (stop_event and stop_event.is_set()): core.speaker.speak(core._naturalize(response))
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_search_latest(core, channel, stop_event=None):
        try:
            logger.info(f"YouTube search_latest started: channel={channel}")
            if not core.browser_service.is_running:
                core.browser_service.start()

            channel_clean = channel.strip()
            core.browser_service.navigate_to_channel_videos(channel_clean)
            time.sleep(3.0)

            videos = core.browser_service.get_visible_videos()
            logger.info(f"Found {len(videos)} visible videos")

            if not videos:
                core.speaker.speak(f"I couldn't find any videos from {channel}.")
                core.wake_engine.resume()
                return

            best = videos[0]
            title = best.get("title", "Untitled")
            relative_time = best.get("relativeTime", "recently")
            video_url = best.get("url", "")

            tts_message = f"{channel}'s latest video is '{title}', uploaded {relative_time}. Play it?"
            core.active_context = {
                "task": "youtube_hot_mic",
                "text": f"Play the latest video from {channel}",
                "data": {"url": video_url, "title": title, "channel": channel},
            }

            core.hud.set_pending_action(
                command=f"Play latest video from {channel}",
                category="youtube",
                title="YouTube",
                preview=f"{title} ({relative_time})",
                target="YouTube",
            )

            if not (stop_event and stop_event.is_set()):
                core.speaker.speak(core._naturalize(tts_message))

            core._start_hot_mic_listening()

        except Exception as e:
            logger.error(f"YouTube search_latest error: {e}")
            core.speaker.speak("I ran into an error finding the latest video.")
            core.wake_engine.resume()

    @staticmethod
    def process_youtube_play_pip(core, video_url, stop_event=None):
        try:
            logger.info(f"YouTube play_pip started: url={video_url}")
            if not core.browser_service.is_running:
                core.browser_service.start()

            core.browser_service.navigate(video_url)
            time.sleep(2.0)
            core.browser_service.play_youtube_video()
            time.sleep(0.5)
            core.browser_service.enter_pip()
            time.sleep(0.3)

            core.hud.set_browser(status="executing", target="YouTube", result="Playing in PiP")
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak("Playing.")
        except Exception as e:
            logger.error(f"YouTube play_pip error: {e}")
            core.speaker.speak("I ran into an error starting playback.")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_stay_results(core, stop_event=None):
        try:
            logger.info("YouTube stay_results: leaving results page visible, closing mic.")
            core.hud.clear_pending_action()
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak("Alright.")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_pause(core, stop_event=None):
        try:
            logger.info("YouTube pause started")
            core.browser_service.pause_youtube_video()
            time.sleep(0.3)
            core.browser_service.exit_pip()
            core.hud.set_browser(status="paused", target="YouTube", result="Paused")
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak("Paused.")
        except Exception as e:
            logger.error(f"YouTube pause error: {e}")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_resume(core, stop_event=None):
        try:
            logger.info("YouTube resume started")
            core.browser_service.play_youtube_video()
            time.sleep(0.3)
            core.browser_service.enter_pip()
            core.hud.set_browser(status="executing", target="YouTube", result="Playing in PiP")
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak("Resuming.")
        except Exception as e:
            logger.error(f"YouTube resume error: {e}")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_next(core, stop_event=None):
        try:
            logger.info("YouTube next video started")
            core.browser_service.click_next_video()
            time.sleep(1.0)
            core.browser_service.play_youtube_video()
            core.hud.set_browser(status="executing", target="YouTube", result="Next video")
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak("Skipping to next.")
        except Exception as e:
            logger.error(f"YouTube next error: {e}")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_prev(core, stop_event=None):
        try:
            logger.info("YouTube previous video started")
            core.browser_service.click_prev_video()
            time.sleep(1.0)
            core.browser_service.play_youtube_video()
            core.hud.set_browser(status="executing", target="YouTube", result="Previous video")
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak("Going back.")
        except Exception as e:
            logger.error(f"YouTube prev error: {e}")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_browser_task(core, text, stop_event=None):
        try:
            logger.info(f"Browser task started: text={text}")
            core.hud.set_browser(status="executing", target=text, result="Searching...")
            result = core.task_orchestrator.execute_task(text, stop_event=stop_event)
            logger.info(f"Browser task result: {result}")
            if not (stop_event and stop_event.is_set()): core.speaker.speak(core._naturalize(result.get("text", "Done.")))
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_fast_query(core, text, stop_event=None):
        try:
            logger.info(f"Fast query started: text={text}")
            res = core.fast_query.handle(text)
            logger.info(f"Fast query result: {res}")
            if not (stop_event and stop_event.is_set()): core.speaker.speak(core._naturalize(res))
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_general_chat(core, text, stop_event=None):
        try:
            logger.info(f"General chat started: text={text}")
            res = core.brain.generate_response(text, memory_context=core.memory.get_context(text))
            logger.info(f"General chat response: {res}")
            if not (stop_event and stop_event.is_set()): core.speaker.speak(res)
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_vision_screen_task(core, text, stop_event=None):
        try:
            logger.info(f"Vision screen task started: text={text}, stream_state={core.vision.stats}")
            core.hud.set_camera(label="Screen", status="capturing", source="desktop")
            res = core.vision.describe_screen(text)
            logger.info(f"Vision screen result: {res}")
            core.hud.set_camera(label="Screen", status="idle", source="desktop")
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak(res)
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_vision_camera_task(core, text, stop_event=None):
        try:
            logger.info(f"Vision camera task started: text={text}, stream_state={core.vision.stats}")
            core.hud.set_camera(label="Camera", status="capturing", source="webcam")
            res = core.vision.describe_camera()
            logger.info(f"Vision camera result: {res}")
            core.hud.set_camera(label="Camera", status="idle", source="webcam")
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak(res)
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_tasks_task(core, text, stop_event=None, confirmed=False, data_override=None):
        try:
            logger.info(f"Tasks task started: text={text}, confirmed={confirmed}, data_override={data_override}")
            result = core.tasks.run_command(text, confirmed=confirmed, stop_event=stop_event, data_override=data_override)
            logger.info(
                f"Tasks result: action={result.action}, requires_confirmation={result.requires_confirmation}, "
                f"requires_input={result.requires_input}"
            )
            if result.requires_input or result.requires_confirmation:
                core.active_context = {"task": "tasks", "text": text, "data": result.data}
                core.hud.set_pending_action(
                    command=text,
                    category="tasks",
                    title="Tasks",
                    preview=result.input_prompt or result.confirmation_prompt,
                    target="Tasks",
                )
                if not (stop_event and stop_event.is_set()):
                    core.speaker.speak(result.input_prompt or result.confirmation_prompt)
                return

            if not (stop_event and stop_event.is_set()):
                core.speaker.speak(core._naturalize(result.user_message))
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)
