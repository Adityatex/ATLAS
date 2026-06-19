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

            elif tool_name in ("youtube_search",):
                TaskDispatcher.process_youtube_search(core, original_text, stop_event=stop_event)

            elif tool_name in ("youtube_search_select",):
                TaskDispatcher.process_youtube_search_select(core, original_text, stop_event=stop_event)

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

            elif tool_name.startswith(("desktop_control", "media_", "volume_control", "whatsapp_")):
                if tool_name.startswith("whatsapp_"):
                    data_override = data_override or {}
                    data_override["app"] = "whatsapp"
                    data_override["action"] = tool_name.replace("whatsapp_", "")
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
                    TaskDispatcher._restore_browseros(core)
                    
                    if result.data.get("query"):
                        core.browser_service.open_youtube(result.data.get("query"))
                    elif result.data.get("url"):
                        core.browser_service.navigate(result.data.get("url"))

                # Step 2: User chose Summary - Check current page first, then navigate if needed
                elif result.action == "provide_summary":
                    if not core.browser_service.is_running: core.browser_service.start()
                    TaskDispatcher._restore_browseros(core)
                    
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
                core.start_youtube_playback()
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
    def process_whatsapp_browser_send(core, original_text, message, send_immediately=False, stop_event=None):
        try:
            logger.info(f"WhatsApp browser-mode send started: message='{message}', send_immediately={send_immediately}")
            wa = core.whatsapp
            from modules.whatsapp.state import WAState
            
            # Step 1: Check manual typing flag or composition box text
            if getattr(wa, "_user_typed_manually", False):
                logger.info("User typed manually before ATLAS started typing")
                wa._user_typed_manually = False
                core.speaker.speak("You started typing. I'll let you handle this.")
                wa.context.state = WAState.BROWSER_VISIBLE
                wa.context.pending_message = None
                if wa.hud:
                    wa.hud.clear_pending_action()
                return

            try:
                has_text = wa._sync(wa.bridge.get_active_chat_has_text(), timeout=5.0)
            except Exception:
                has_text = False

            if has_text:
                logger.info("Composition box is non-empty before typing")
                core.speaker.speak("You started typing. I'll let you handle this.")
                wa.context.state = WAState.BROWSER_VISIBLE
                wa.context.pending_message = None
                if wa.hud:
                    wa.hud.clear_pending_action()
                return

            wa._user_typed_manually = False

            # Retrieve active chat details
            active = wa._orchestrator._get_current_chat()
            chat_id = active.get("id") if active else None
            contact_name = active.get("name") if active else None

            chat_id = chat_id or wa.context.active_chat_id
            contact_name = contact_name or wa.context.active_chat_name or "Unknown"

            if not chat_id:
                core.speaker.speak("No active chat detected in WhatsApp browser.")
                return

            # Perform the browser typing
            if not wa.browser_type_message(message):
                core.speaker.speak("I couldn't find the message box in WhatsApp browser.")
                if wa.hud:
                    wa.hud.clear_pending_action()
                return

            # Check manually typed flag again
            if getattr(wa, "_user_typed_manually", False):
                logger.info("User typed manually immediately after/during ATLAS typing")
                wa._user_typed_manually = False
                core.speaker.speak("You started typing. I'll let you handle this.")
                try:
                    wa.browser_type_message("")
                except Exception:
                    pass
                wa.context.state = WAState.BROWSER_VISIBLE
                wa.context.pending_message = None
                if wa.hud:
                    wa.hud.clear_pending_action()
                return

            if send_immediately:
                wa.browser_press_key("Enter")
                wa.context.state = WAState.IDLE
                wa.context.pending_message = None
                if wa.hud:
                    wa.hud.clear_pending_action()
                    wa.hud.add_event("whatsapp", "Sent.")
                wa._update_hud_state()
                if wa.speaker:
                    wa.speaker.speak("Sent.")
                logger.info("WhatsApp browser-mode message sent immediately.")
            else:
                wa.context.state = WAState.MESSAGE_PREPARED
                wa.context.active_chat_id = chat_id
                wa.context.active_chat_name = contact_name
                wa.context.pending_message = {
                    "text": message,
                    "chat_id": chat_id,
                    "contact_name": contact_name,
                    "mode": "browser",
                }
                
                # Start timeout timer
                wa.start_draft_timeout_timer()

                # Update core active context for voice confirmations
                core.active_context = {
                    "task": "whatsapp_browser_send",
                    "text": original_text,
                    "data": {"message": message, "chat_id": chat_id, "contact_name": contact_name}
                }

                # Update HUD pending action
                if wa.hud:
                    wa.hud.set_pending_action(
                        command=original_text,
                        category="whatsapp",
                        title="WhatsApp",
                        preview=f"Message ready for {contact_name}.",
                        target=contact_name
                    )
                wa._update_hud_state()
                
                # Speak confirmation
                if wa.speaker:
                    wa.speaker.speak(f"Message ready for {contact_name}.")

        except Exception as e:
            logger.error(f"WhatsApp browser send error: {e}")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_search_latest(core, channel, stop_event=None):
        try:
            logger.info(f"YouTube search_latest started: channel={channel}")
            if not core.browser_service.is_running:
                core.browser_service.start()

            TaskDispatcher._restore_browseros(core)

            channel_clean = channel.strip()
            core.browser_service.navigate_to_channel_videos(channel_clean)
            time.sleep(1.0)

            # Get videos immediately (since standard sorting on YouTube is Latest by default)
            videos = core.browser_service.get_visible_videos()
            if not videos:
                logger.info("No videos visible initially. Attempting sort...")
                core.browser_service.sort_by_date_added()
                time.sleep(3.0)
                videos = core.browser_service.get_visible_videos()

            logger.info(f"Found {len(videos)} visible videos")

            best = None
            if videos:
                best = videos[0]
            else:
                logger.info("Browser route returned 0 videos. Triggering API Fallback...")
                api_video = TaskDispatcher.youtube_api_fallback(channel)
                if api_video:
                    logger.info(f"API Fallback succeeded: found '{api_video['title']}'")
                    # Hand the URL back to BrowserOS to navigate directly
                    core.browser_service.navigate(api_video["url"])
                    best = api_video
                else:
                    core.speaker.speak(f"I couldn't find any videos from {channel}.")
                    core.wake_engine.resume()
                    return
            title = best.get("title", "Untitled")
            relative_time = best.get("relativeTime", "recently")
            video_url = best.get("url", "")
            thumbnail = best.get("thumbnail", "")

            tts_message = f"{channel}'s latest video is '{title}', uploaded {relative_time}. Play it?"
            core.active_context = {
                "task": "youtube_hot_mic",
                "text": f"Play the latest video from {channel}",
                "data": {"url": video_url, "title": title, "channel": channel, "thumbnail": thumbnail, "relative_time": relative_time},
            }

            core.hud.set_pending_action(
                command=f"Play latest video from {channel}",
                category="youtube",
                title="YouTube",
                preview=f"{title} ({relative_time})",
                target="YouTube",
            )

            core.hud.set_browser(status="results", target="YouTube", result=f"Showing: {title}", pip=False)

            if not (stop_event and stop_event.is_set()):
                core.speaker.speak(core._naturalize(tts_message))

            core._start_hot_mic_listening()

        except Exception as e:
            logger.error(f"YouTube search_latest error: {e}")
            core.speaker.speak("I ran into an error finding the latest video.")
            core.wake_engine.resume()

    @staticmethod
    def process_youtube_search(core, query, stop_event=None):
        try:
            # If query looks like a full sentence (LLM path), extract search term
            import re as _re
            _search_match = _re.search(r"(?:search|find)\s+(?:on\s+|in\s+)?youtube\s+(?:for\s+)?(.+?)\s*$", query, _re.IGNORECASE)
            if _search_match:
                query = _search_match.group(1).strip()

            logger.info(f"YouTube search started: query={query}")
            if not core.browser_service.is_running:
                core.browser_service.start()

            TaskDispatcher._restore_browseros(core)

            search_query = query.strip()
            core.browser_service.open_youtube(search_query)
            time.sleep(2.5)

            # Scrape visible videos from search results
            videos = core.browser_service.get_visible_videos()
            logger.info(f"Found {len(videos)} videos for search query '{search_query}'")

            if not videos:
                core.speaker.speak(f"I couldn't find any results for {search_query} on YouTube.")
                core.wake_engine.resume()
                return

            # Build speech output with numbered results
            result_lines = []
            for i, v in enumerate(videos[:5], 1):
                title = v.get("title", "Untitled")
                relative_time = v.get("relativeTime", "")
                result_lines.append(f"{i}. {title} ({relative_time})")

            tts_message = f"Here are the top results for {search_query}. " + ". ".join(
                f"{i}: {v.get('title', 'Untitled')}" for i, v in enumerate(videos[:5], 1)
            ) + ". Which one would you like to watch?"

            core.active_context = {
                "task": "youtube_search_hot_mic",
                "text": f"Search YouTube for {search_query}",
                "data": {
                    "query": search_query,
                    "results": videos[:5],
                },
            }

            core.hud.set_pending_action(
                command=f"Search YouTube for {search_query}",
                category="youtube",
                title="YouTube Search",
                preview=f"Found {len(videos[:5])} results",
                target="YouTube",
            )

            core.hud.set_browser(status="results", target="YouTube", result=f"Search: {search_query}", pip=False)

            if not (stop_event and stop_event.is_set()):
                core.speaker.speak(core._naturalize(tts_message))

            core._start_hot_mic_listening()

        except Exception as e:
            logger.error(f"YouTube search error: {e}")
            core.speaker.speak("I ran into an error searching YouTube.")
            core.wake_engine.resume()

    @staticmethod
    def process_youtube_search_select(core, user_text, stop_event=None):
        try:
            logger.info(f"YouTube search select: text={user_text}")
            ctx = core.active_context
            if not ctx or ctx.get("task") != "youtube_search_hot_mic":
                logger.warning("No active youtube_search_hot_mic context for selection")
                core.speaker.speak("Sorry, I don't have any search results to pick from.")
                core.wake_engine.resume()
                return

            results = ctx.get("data", {}).get("results", [])
            if not results:
                core.speaker.speak("No results were found to select from.")
                core.wake_engine.resume()
                return

            selected_video = None
            text_lower = user_text.lower().strip()

            # 1. Try numbered selection
            num_match = re.search(r"(?i)(?:number\s*)?(\d+)(?:st|nd|rd|th)?\s*$", text_lower)
            if num_match:
                idx = int(num_match.group(1)) - 1
                if 0 <= idx < len(results):
                    selected_video = results[idx]
                    logger.info(f"User selected result #{idx + 1}: {selected_video.get('title')}")

            # 2. Try ordinal word (first, second, third, etc.)
            if not selected_video:
                ordinals = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4,
                            "1st": 0, "2nd": 1, "3rd": 2, "4th": 3, "5th": 4}
                for word, idx in ordinals.items():
                    if word in text_lower and idx < len(results):
                        selected_video = results[idx]
                        logger.info(f"User selected ordinal '{word}' -> result #{idx + 1}: {selected_video.get('title')}")
                        break

            # 3. Try title-based matching (substring match)
            if not selected_video:
                for v in results:
                    title = v.get("title", "").lower()
                    # Check if user text is contained in title or title is contained in user text
                    if title and (text_lower in title or any(word in title for word in text_lower.split() if len(word) > 3)):
                        selected_video = v
                        logger.info(f"User selected by title match: {v.get('title')}")
                        break

            if not selected_video:
                core.active_context = ctx  # Restore context for re-prompt
                core.speaker.speak(f"Sorry, I didn't catch which one. Please say the number or name. " + ". ".join(
                    f"{i}: {v.get('title', 'Untitled')}" for i, v in enumerate(results, 1)
                ))
                core._start_hot_mic_listening()
                return

            # Navigate to the selected video and play it
            video_url = selected_video.get("url", "")
            if not video_url:
                core.speaker.speak("Sorry, I couldn't find the URL for that video.")
                core.wake_engine.resume()
                return

            # Clear the selection context
            core.active_context = None
            core.hud.clear_pending_action()

            # Play the selected video
            TaskDispatcher.process_youtube_play_pip(core, video_url, stop_event)

        except Exception as e:
            logger.error(f"YouTube search select error: {e}")
            core.speaker.speak("I ran into an error playing that video.")
            core.wake_engine.resume()

    @staticmethod
    def _extract_video_id(url):
        m = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([a-zA-Z0-9_-]{11})", url)
        return m.group(1) if m else ""

    @staticmethod
    def _find_browseros_windows(core):
        import ctypes
        from ctypes import wintypes
        from pathlib import Path
        user32 = ctypes.windll.user32

        chrome_pids = set()

        try:
            if core.browseros_mcp._proc and core.browseros_mcp._proc.pid:
                chrome_pids.add(core.browseros_mcp._proc.pid)
        except Exception:
            pass

        try:
            import psutil
            browseros_exe = ""
            try:
                browseros_exe = core.config.get("browseros", {}).get("executable_path", "")
            except Exception:
                pass
            exe_names = set()
            if browseros_exe:
                exe_names.add(Path(browseros_exe).name.lower())
            exe_names.update(["chrome.exe", "chromium.exe", "msedge.exe", "browseros.exe", "electron.exe"])
            for proc in psutil.process_iter(["pid", "name"]):
                pname = (proc.info["name"] or "").lower()
                for en in exe_names:
                    if pname == en or pname.replace(".exe", "") == en.replace(".exe", ""):
                        chrome_pids.add(proc.info["pid"])
                        break
        except Exception:
            pass

        matches = []
        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def enum_callback(hwnd, lParam):
            if not user32.IsWindowVisible(hwnd):
                return True
                
            length = user32.GetWindowTextLengthW(hwnd) + 1
            if length <= 1:
                return True
                
            buf = ctypes.create_unicode_buffer(length)
            user32.GetWindowTextW(hwnd, buf, length)
            wt = buf.value.lower()
            
            if not wt:
                return True
                
            w_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(w_pid))
            
            title_keywords = ["browseros", "browser os"]
            is_browseros_title = any(kw in wt for kw in title_keywords)
            is_youtube = "youtube" in wt
            
            if is_browseros_title or (is_youtube and w_pid.value in chrome_pids):
                matches.append(hwnd)
                
            return True

        callback = EnumWindowsProc(enum_callback)
        user32.EnumWindows(callback, 0)
        
        if not matches:
            def enum_fallback(hwnd, lParam):
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd) + 1
                if length > 1:
                    buf = ctypes.create_unicode_buffer(length)
                    user32.GetWindowTextW(hwnd, buf, length)
                    wt2 = buf.value.lower()
                    if "youtube" in wt2 or "browseros" in wt2:
                        matches.append(hwnd)
                return True
            callback2 = EnumWindowsProc(enum_fallback)
            user32.EnumWindows(callback2, 0)

        return list(set(matches))

    @staticmethod
    def _minimize_browseros(core):
        if core.browser_service.minimize_browser_os():
            return True
        import ctypes
        try:
            hwnds = TaskDispatcher._find_browseros_windows(core)
            if hwnds:
                for hwnd in hwnds:
                    ctypes.windll.user32.ShowWindow(hwnd, 6)
                return True
        except Exception as e:
            from core.logger import logger
            logger.error(f"Minimize exception: {e}")
            
        from core.logger import logger
        logger.warning("Could not minimize BrowserOS window")
        return False

    @staticmethod
    def _restore_browseros(core):
        if hasattr(core.browser_service, "restore_browser_os") and core.browser_service.restore_browser_os():
            return True
        import ctypes
        try:
            hwnds = TaskDispatcher._find_browseros_windows(core)
            if hwnds:
                user32 = ctypes.windll.user32
                for hwnd in hwnds:
                    # ALT key hack to bypass Windows foreground lock and prevent taskbar flashing
                    user32.keybd_event(0x12, 0, 0, 0) # ALT down
                    user32.keybd_event(0x12, 0, 2, 0) # ALT up
                    
                    user32.ShowWindow(hwnd, 9)
                    user32.SetForegroundWindow(hwnd)
                return True
        except Exception as e:
            from core.logger import logger
            logger.error(f"Restore exception: {e}")
            
        from core.logger import logger
        logger.warning("Could not restore BrowserOS window")
        return False

    @staticmethod
    def _build_playback_url(video_url):
        video_id = TaskDispatcher._extract_video_id(video_url)
        if video_id:
            return f"https://www.youtube.com/watch?v={video_id}&autoplay=1"
        return video_url

    @staticmethod
    def process_youtube_play_pip(core, video_url, stop_event=None):
        try:
            logger.info(f"YouTube play_pip started: url={video_url}")
            core.start_youtube_playback()
            if not core.browser_service.is_running:
                core.browser_service.start()

            # Focus window instantly so the user can visibly see YouTube loading
            TaskDispatcher._restore_browseros(core)
            time.sleep(0.6)

            play_url = TaskDispatcher._build_playback_url(video_url)
            core.browser_service.navigate(play_url)
            
            # Give YouTube a moment to clear the old DOM and load the new page
            time.sleep(2.0)
            
            # enter_pip will internally wait for the <video> element to appear
            core.browser_service.enter_pip()
            
            # Ensure the video starts playing now that the element definitely exists
            core.browser_service.play_youtube_video()
            
            # Allow the audio buffer and AV sync to fully stabilize before we minimize the window and trigger Chromium background throttling
            time.sleep(1.5)

            TaskDispatcher._minimize_browseros(core)

            core.hud.set_browser(status="executing", target="YouTube", result="Playing in PiP", pip=True)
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
            core.stop_youtube_playback()
            core.hud.clear_pending_action()
            if not (stop_event and stop_event.is_set()):
                core.speaker.speak("Alright.")
        finally:
            TaskDispatcher.finalize_task_flow(core, stop_event)

    @staticmethod
    def process_youtube_pause(core, stop_event=None):
        try:
            logger.info("YouTube pause started")
            core.stop_youtube_playback()
            core.browser_service.pause_youtube_video()
            time.sleep(0.3)
            core.browser_service.exit_pip()

            TaskDispatcher._restore_browseros(core)

            core.hud.set_browser(status="paused", target="YouTube", result="Paused", pip=False)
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
            core.start_youtube_playback()
            
            TaskDispatcher._restore_browseros(core)
            time.sleep(0.6)
            
            core.browser_service.enter_pip()
            
            core.browser_service.play_youtube_video()
            
            # Allow the audio buffer and AV sync to fully stabilize before we minimize the window and trigger Chromium background throttling
            time.sleep(1.5)

            TaskDispatcher._minimize_browseros(core)

            core.hud.set_browser(status="executing", target="YouTube", result="Playing in PiP", pip=True)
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
            time.sleep(1.5)
            core.browser_service.play_youtube_video()
            core.hud.set_browser(status="executing", target="YouTube", result="Next video", pip=True)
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
            time.sleep(1.5)
            core.browser_service.play_youtube_video()
            core.hud.set_browser(status="executing", target="YouTube", result="Previous video", pip=True)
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

    @staticmethod
    def youtube_api_fallback(channel_name):
        # Primary Fallback: Public RSS Feed (No API keys or auth required, immune to 401s)
        try:
            import requests
            import xml.etree.ElementTree as ET
            
            handle = channel_name.strip()
            if not handle.startswith('@'):
                handle_for_url = '@' + handle.replace(" ", "")
            else:
                handle_for_url = handle
                
            logger.info(f"API Fallback (RSS): Resolving channel ID for {handle_for_url}...")
            
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
            
            channel_id = None
            try:
                r = requests.get(f"https://www.youtube.com/{handle_for_url}", headers=headers, timeout=5)
                if r.status_code == 200:
                    html = r.text
                    match = re.search(r'<meta[^>]*itemprop="channelId"[^>]*content="([^"]+)"', html)
                    if match:
                        channel_id = match.group(1)
                    if not channel_id:
                        match_canon = re.search(r'<link[^>]*rel="canonical"[^>]*href="https://www.youtube.com/channel/([^"]+)"', html)
                        if match_canon:
                            channel_id = match_canon.group(1)
                    if not channel_id:
                        match_uc = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"', html)
                        if match_uc:
                            channel_id = match_uc.group(1)
            except Exception as e:
                logger.warning(f"API Fallback (RSS): Handle page fetch failed: {e}")
                
            # Fallback to search results parsing if direct handle page failed
            if not channel_id:
                logger.info("API Fallback (RSS): Direct handle page failed. Searching channel via YouTube search...")
                try:
                    search_q = urllib.parse.quote_plus(channel_name)
                    r_search = requests.get(f"https://www.youtube.com/results?search_query={search_q}", headers=headers, timeout=5)
                    if r_search.status_code == 200:
                        match_uc = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"', r_search.text)
                        if match_uc:
                            channel_id = match_uc.group(1)
                except Exception as e:
                    logger.warning(f"API Fallback (RSS): YouTube search failed: {e}")
                    
            if channel_id:
                logger.info(f"API Fallback (RSS): Resolved channel ID '{channel_id}'. Fetching RSS feed...")
                feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
                r_feed = requests.get(feed_url, timeout=5)
                if r_feed.status_code == 200:
                    root = ET.fromstring(r_feed.text)
                    ns = {
                        'atom': 'http://www.w3.org/2005/Atom',
                        'yt': 'http://www.youtube.com/xml/schemas/2015',
                        'media': 'http://search.yahoo.com/mrss/'
                    }
                    
                    for entry in root.findall('atom:entry', ns):
                        video_id = entry.find('yt:videoId', ns).text
                        link_el = entry.find('atom:link', ns)
                        video_url = link_el.attrib['href'] if link_el is not None else f"https://www.youtube.com/watch?v={video_id}"
                        
                        # Disqualify Shorts (they typically have /shorts/ in url)
                        if "/shorts/" in video_url:
                            continue
                            
                        title = entry.find('atom:title', ns).text
                        published = entry.find('atom:published', ns).text
                        
                        media_group = entry.find('media:group', ns)
                        thumbnail = ""
                        if media_group is not None:
                            thumb_el = media_group.find('media:thumbnail', ns)
                            if thumb_el is not None:
                                thumbnail = thumb_el.attrib['url']
                                
                        relative_time = TaskDispatcher._format_published_at(published)
                        
                        logger.info(f"API Fallback (RSS) succeeded: found '{title}'")
                        return {
                            "title": title,
                            "url": video_url,
                            "thumbnail": thumbnail,
                            "relativeTime": relative_time
                        }
            else:
                logger.warning("API Fallback (RSS): Could not resolve channel ID.")
                
        except Exception as e:
            logger.error(f"API Fallback (RSS) failed: {e}")
            
        # Secondary Backup: Standard Google YouTube Data API v3
        logger.info("Falling back to YouTube Data API v3 (primary fallback failed)...")
        api_key = os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            logger.warning("No GOOGLE_API_KEY found in environment. API fallback disabled.")
            return None
        
        try:
            import requests
            search_url = "https://www.googleapis.com/youtube/v3/search"
            
            # Step 1: Search for the channel to get channelId
            params = {
                "part": "snippet",
                "q": channel_name,
                "type": "channel",
                "maxResults": 1,
                "key": api_key
            }
            r = requests.get(search_url, params=params, timeout=10)
            r.raise_for_status()
            res = r.json()
            items = res.get("items", [])
            
            channel_id = None
            if items:
                channel_id = items[0]["id"]["channelId"]
                logger.info(f"API Fallback: Found channelId '{channel_id}' for '{channel_name}'")
            else:
                logger.info(f"API Fallback: No channel items found for '{channel_name}', searching videos directly")
                params = {
                    "part": "snippet",
                    "q": channel_name,
                    "type": "video",
                    "order": "date",
                    "maxResults": 5,
                    "key": api_key
                }
                r = requests.get(search_url, params=params, timeout=10)
                r.raise_for_status()
                res = r.json()
                items = res.get("items", [])
            
            # Step 2: Fetch latest videos from channelId
            if channel_id:
                params = {
                    "part": "snippet",
                    "channelId": channel_id,
                    "order": "date",
                    "type": "video",
                    "maxResults": 5,
                    "key": api_key
                }
                r = requests.get(search_url, params=params, timeout=10)
                r.raise_for_status()
                res = r.json()
                items = res.get("items", [])
            
            if not items:
                logger.warning("API Fallback: No videos found.")
                return None
            
            # Step 3: Filter out Shorts by checking their duration via videos.list
            video_ids = [item["id"]["videoId"] for item in items if "videoId" in item.get("id", {})]
            if not video_ids:
                return None
                
            videos_url = "https://www.googleapis.com/youtube/v3/videos"
            params = {
                "part": "contentDetails,snippet",
                "id": ",".join(video_ids),
                "key": api_key
            }
            r = requests.get(videos_url, params=params, timeout=10)
            r.raise_for_status()
            details = r.json().get("items", [])
            
            # Parse duration and select true latest non-Short video
            for video in details:
                duration_str = video["contentDetails"]["duration"]
                duration_sec = TaskDispatcher._parse_iso8601_duration(duration_str)
                if duration_sec < 60:
                    logger.info(f"API Fallback: Disqualifying Short '{video['snippet']['title']}' (duration: {duration_sec}s)")
                    continue
                
                title = video["snippet"]["title"]
                video_url = f"https://www.youtube.com/watch?v={video['id']}"
                thumbnail = video["snippet"].get("thumbnails", {}).get("high", {}).get("url", "")
                relative_time = TaskDispatcher._format_published_at(video["snippet"]["publishedAt"])
                
                return {
                    "title": title,
                    "url": video_url,
                    "thumbnail": thumbnail,
                    "relativeTime": relative_time
                }
                
        except Exception as e:
            logger.error(f"API Fallback failed with error: {e}")
            
        return None

    @staticmethod
    def _parse_iso8601_duration(duration_str):
        import re
        pattern = re.compile(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?')
        match = pattern.match(duration_str)
        if not match:
            return 0
        hours = int(match.group(1) or 0)
        minutes = int(match.group(2) or 0)
        seconds = int(match.group(3) or 0)
        return hours * 3600 + minutes * 60 + seconds

    @staticmethod
    def _format_published_at(published_at_str):
        try:
            from datetime import datetime, timezone
            # Support both ISO formats (Z and timezone offsets like +00:00)
            date_str = published_at_str.replace("Z", "+00:00")
            dt = datetime.fromisoformat(date_str)
            now = datetime.now(timezone.utc)
            diff = now - dt
            
            if diff.days > 365:
                years = diff.days // 365
                return f"{years} year{'s' if years > 1 else ''} ago"
            if diff.days > 30:
                months = diff.days // 30
                return f"{months} month{'s' if months > 1 else ''} ago"
            if diff.days > 7:
                weeks = diff.days // 7
                return f"{weeks} week{'s' if weeks > 1 else ''} ago"
            if diff.days > 0:
                return f"{diff.days} day{'s' if diff.days > 1 else ''} ago"
            
            hours = diff.seconds // 3600
            if hours > 0:
                return f"{hours} hour{'s' if hours > 1 else ''} ago"
            
            minutes = diff.seconds // 60
            if minutes > 0:
                return f"{minutes} minute{'s' if minutes > 1 else ''} ago"
            
            return "just now"
        except Exception:
            return "recently"
