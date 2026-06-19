import datetime
import os
import re
from pathlib import Path

from core.logger import logger


class CalendarResult:
    def __init__(self, ok=True, user_message="", action="", data=None, requires_confirmation=False, requires_input=False, input_prompt="", confirmation_prompt=""):
        self.ok = ok
        self.user_message = user_message
        self.action = action
        self.data = data or {}
        self.requires_confirmation = requires_confirmation
        self.requires_input = requires_input
        self.input_prompt = input_prompt
        self.confirmation_prompt = confirmation_prompt


class CalendarAgent:
    def __init__(self, credentials_path=None, token_path=None, llm_client=None):
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._service = None
        self._llm_client = llm_client

    @property
    def available(self):
        return self._get_service() is not None

    def run_command(self, text, confirmed=False, stop_event=None, data_override=None):
        text = text.strip()
        if not text:
            return CalendarResult(ok=False, user_message="No calendar command provided.")

        data = data_override or {}
        if not data:
            data = self._parse(text)

        if not data:
            return CalendarResult(ok=False, user_message="I couldn't understand the calendar request.")

        action = data.get("action", "list_events")

        if action == "list_events":
            return self._list_events(data, confirmed)
        if action == "create_event":
            return self._create_event(data, confirmed)
        if action == "freebusy":
            return self._find_free_slot(data, confirmed)
        if action == "delete_event":
            return self._delete_event(data, confirmed)
        if action == "update_event":
            return self._update_event(data, confirmed)
        if action == "set_reminder":
            return self._set_reminder(data, confirmed)

        return CalendarResult(ok=False, user_message="Unknown calendar action.")

    def _parse(self, text):
        lower = text.lower()

        if re.search(r"\b(?:what(?:'s| is)\s+on|what\s+do\s+i\s+have|show|list)\s+(?:my\s+)?calendar\s+(?:today|for\s+today)\b", lower):
            return {"action": "list_events", "period": "today"}
        if re.search(r"\b(?:what|any)\s+(?:meetings|events|appointments)\s+(?:do\s+i\s+have\s+)?today\b", lower):
            return {"action": "list_events", "period": "today"}

        if re.search(r"\b(?:what(?:'s| is)\s+on|what\s+do\s+i\s+have|show|list)\s+(?:my\s+)?calendar\s+(?:tomorrow|for\s+tomorrow)\b", lower):
            return {"action": "list_events", "period": "tomorrow"}
        if re.search(r"\b(?:what|any)\s+(?:meetings|events|appointments)\s+(?:do\s+i\s+have\s+)?tomorrow\b", lower):
            return {"action": "list_events", "period": "tomorrow"}

        if re.search(r"\b(?:what(?:'s| is)\s+on|what\s+do\s+i\s+have|show|list)\s+(?:my\s+)?(?:calendar|schedule)\s+(?:this\s+week|for\s+the\s+week)\b", lower):
            return {"action": "list_events", "period": "week"}

        m = re.search(r"(?:find|show|check)\s+(?:me\s+)?(?:a\s+|an?\s+)?free\s+(?:slot|time|hour|period|window)(?:\s+this\s+(afternoon|morning|evening|week|month))?(?:\s+for\s+(?:approximately\s+)?(?:\ba\b |\ban\b\s+)?(\d+)\s*(?:hour|minute|min|hr)s?)?", lower)
        if m:
            period = m.group(1) or "afternoon"
            raw_dur = m.group(2)
            if raw_dur:
                duration = int(raw_dur)
            elif "hour" in lower or "hr" in lower:
                duration = 60
            else:
                duration = 60
            return {"action": "freebusy", "period": period, "duration_minutes": duration}

        m = re.search(r"(?:cancel|delete|remove|kill)\s+(?:my\s+|the\s+)?(.+?)\s*(?:meeting|event|call|appointment|standup|sync|block)?\s*$", lower)
        if m:
            query = m.group(1).strip()
            return {"action": "delete_event", "query": query}

        m = re.search(r"(?:move|reschedule|push|shift|postpone)\s+(?:my\s+|the\s+)?(.+?)(?:\s+(?:meeting|event|call|appointment))?\s+(?:from\s+)?(\d+\s*(?:am|pm|o'clock|:))?\s*(?:to|until)\s+(\d+\s*(?:am|pm|o'clock|:))", lower)
        if m:
            result = {"action": "update_event", "query": m.group(1).strip()}
            if m.group(3):
                result["new_time"] = m.group(3).strip()
            if m.group(2):
                result["original_time"] = m.group(2).strip()
            return result

        m = re.search(r"(?:remind|alert|notify)\s+me\s+(\d+)\s*(?:minute|min|minutes)s?\s+before\s+(?:my\s+)?(?:next\s+)?(?:meeting|event|call|appointment)", lower)
        if m:
            return {"action": "set_reminder", "minutes_before": int(m.group(1))}

        if re.search(r"\b(?:schedule|create|set\s+up|book|plan|add|block)\b", lower) and re.search(r"\b(?:meeting|event|call|appointment|sync|standup|focus|reminder)\b", lower):
            return {"action": "create_event"}

        return None

    def _build_datetime(self, date_str=None, time_str=None):
        now = datetime.datetime.now().astimezone()
        result_date = now.date()

        if date_str:
            dl = date_str.lower().strip()
            if dl in ("today",):
                pass
            elif dl in ("tomorrow",):
                result_date = now.date() + datetime.timedelta(days=1)
            else:
                day_map = {
                    "monday": 0, "mon": 0,
                    "tuesday": 1, "tue": 1, "tues": 1,
                    "wednesday": 2, "wed": 2,
                    "thursday": 3, "thu": 3, "thurs": 3,
                    "friday": 4, "fri": 4,
                    "saturday": 5, "sat": 5,
                    "sunday": 6, "sun": 6,
                }
                if dl in day_map:
                    target_weekday = day_map[dl]
                    days_ahead = target_weekday - now.weekday()
                    if days_ahead <= 0:
                        days_ahead += 7
                    result_date = now.date() + datetime.timedelta(days=days_ahead)
                else:
                    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%B %d", "%b %d"):
                        try:
                            result_date = datetime.datetime.strptime(dl, fmt).date()
                            break
                        except ValueError:
                            continue

        hour, minute = 9, 0
        if time_str:
            ts = time_str.lower().strip()
            m = re.match(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", ts)
            if m:
                hour = int(m.group(1))
                minute = int(m.group(2)) if m.group(2) else 0
                ampm = m.group(3)
                if ampm == "pm" and hour < 12:
                    hour += 12
                if ampm == "am" and hour == 12:
                    hour = 0

        return datetime.datetime.combine(result_date, datetime.time(hour, minute, tzinfo=now.tzinfo))

    def _format_event_times(self, start_str, end_str=None):
        try:
            start = datetime.datetime.fromisoformat(start_str.replace("Z", "+00:00"))
            start_t = start.strftime("%I:%M %p").lstrip("0")
            date_t = start.strftime("%A, %B %d")
            if end_str:
                end = datetime.datetime.fromisoformat(end_str.replace("Z", "+00:00"))
                end_t = end.strftime("%I:%M %p").lstrip("0")
                return f"{date_t}, {start_t} to {end_t}"
            return f"{date_t} at {start_t}"
        except Exception:
            return start_str

    def _list_events(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return CalendarResult(ok=False, user_message="Google Calendar is not configured.")

        now = datetime.datetime.now().astimezone()
        period = data.get("period", "today")

        if period == "today":
            time_min = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            time_max = now.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
            label = "today"
        elif period == "tomorrow":
            tomorrow = now + datetime.timedelta(days=1)
            time_min = tomorrow.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            time_max = tomorrow.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
            label = "tomorrow"
        elif period == "week":
            days_until_sunday = 6 - now.weekday()
            end_of_week = now + datetime.timedelta(days=days_until_sunday)
            time_min = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            time_max = end_of_week.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
            label = "this week"
        elif period == "morning":
            time_min = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            time_max = now.replace(hour=11, minute=59, second=59, microsecond=999999).isoformat()
            label = "this morning"
        elif period == "afternoon":
            time_min = now.replace(hour=12, minute=0, second=0, microsecond=0).isoformat()
            time_max = now.replace(hour=17, minute=59, second=59, microsecond=999999).isoformat()
            label = "this afternoon"
        elif period == "evening":
            time_min = now.replace(hour=18, minute=0, second=0, microsecond=0).isoformat()
            time_max = now.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
            label = "this evening"
        else:
            time_min = data.get("timeMin", now.isoformat())
            time_max = data.get("timeMax", now.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat())
            label = period

        try:
            events_result = service.events().list(
                calendarId="primary",
                timeMin=time_min,
                timeMax=time_max,
                singleEvents=True,
                orderBy="startTime",
            ).execute()
            events = events_result.get("items", [])

            if not events:
                return CalendarResult(
                    ok=True,
                    user_message=f"You have no events scheduled {label}.",
                    action="list_events",
                    data={"events": [], "period": period},
                )

            tts_parts = [f"You have {len(events)} event{'s' if len(events) > 1 else ''} {label}."]
            for ev in events:
                summary = ev.get("summary", "(No title)")
                start = ev.get("start", {}).get("dateTime", ev.get("start", {}).get("date", ""))
                end = ev.get("end", {}).get("dateTime", ev.get("end", {}).get("date", ""))
                time_str = self._format_event_times(start, end) if start else ""
                tts_parts.append(f"{summary}, {time_str}" if time_str else summary)

            return CalendarResult(
                ok=True,
                user_message=". ".join(tts_parts),
                action="list_events",
                data={"events": events, "period": period, "count": len(events)},
            )

        except Exception as e:
            logger.error(f"Calendar list_events failed: {e}")
            return CalendarResult(ok=False, user_message="I couldn't retrieve your calendar events.")

    def _create_event(self, data, confirmed=False):
        summary = data.get("summary", "")
        date_str = data.get("date", "")
        time_str = data.get("time", "")
        duration = data.get("duration_minutes")
        if duration is None:
            duration = 30
        else:
            try:
                duration = int(duration)
            except (ValueError, TypeError):
                duration = 30

        attendees_raw = data.get("attendees")
        if not isinstance(attendees_raw, list):
            attendees_raw = []
        recurrence = data.get("recurrence", None)

        if not summary:
            return CalendarResult(
                ok=True,
                user_message="What should I name the event?",
                action="create_event",
                data=data,
                requires_input=True,
                input_prompt="What should I name the event?",
            )

        if not date_str and not time_str:
            dt = data.get("datetime", "")
            if dt:
                try:
                    dt_obj = datetime.datetime.fromisoformat(dt.replace("Z", "+00:00"))
                    date_str = dt_obj.strftime("%Y-%m-%d")
                    time_str = dt_obj.strftime("%I:%M %p").lstrip("0")
                except ValueError:
                    pass

        if not date_str:
            return CalendarResult(
                ok=True,
                user_message="When should the event be?",
                action="create_event",
                data=data,
                requires_input=True,
                input_prompt="When should the event be? (e.g., Friday or 2026-06-05)",
            )

        if not time_str:
            return CalendarResult(
                ok=True,
                user_message="What time should the event start?",
                action="create_event",
                data=data,
                requires_input=True,
                input_prompt="What time should the event start? (e.g., 3 PM)",
            )

        try:
            start_dt = self._build_datetime(date_str, time_str)
            end_dt = start_dt + datetime.timedelta(minutes=duration)
        except Exception as e:
            return CalendarResult(
                ok=False,
                user_message="I couldn't parse the date and time you provided.",
                action="create_event",
                data=data,
            )

        if not confirmed:
            attendee_text = f" with {', '.join(attendees_raw)}" if attendees_raw else ""
            recurrence_text = " (recurring)" if recurrence else ""
            confirm_msg = (
                f"Schedule '{summary}'{attendee_text} on "
                f"{start_dt.strftime('%A, %B %d at %I:%M %p').lstrip('0')} "
                f"for {duration} minutes{recurrence_text}?"
            )
            return CalendarResult(
                ok=True,
                user_message=confirm_msg,
                action="create_event",
                data={
                    **data,
                    "summary": summary,
                    "date": date_str,
                    "time": time_str,
                    "duration_minutes": duration,
                    "attendees": attendees_raw,
                    "recurrence": recurrence,
                },
                requires_confirmation=True,
                confirmation_prompt=confirm_msg,
            )

        service = self._get_service()
        if not service:
            return CalendarResult(
                ok=False,
                user_message="Google Calendar is not configured.",
                action="create_event",
                data=data,
            )

        event_body = {
            "summary": summary,
            "start": {
                "dateTime": start_dt.isoformat(),
            },
            "end": {
                "dateTime": end_dt.isoformat(),
            },
        }

        valid_attendees = [{"email": a.strip()} for a in attendees_raw if "@" in a]
        if valid_attendees:
            event_body["attendees"] = valid_attendees

        invalid_attendees = [a.strip() for a in attendees_raw if "@" not in a]
        if invalid_attendees:
            event_body["description"] = f"Intended attendees: {', '.join(invalid_attendees)}"

        if recurrence:
            event_body["recurrence"] = recurrence

        try:
            created = service.events().insert(
                calendarId="primary",
                body=event_body,
                sendUpdates="all",
            ).execute()
            logger.info(f"Event created: {created.get('htmlLink', '')}")
            return CalendarResult(
                ok=True,
                user_message=(
                    f"Created '{summary}' on "
                    f"{start_dt.strftime('%A, %B %d at %I:%M %p').lstrip('0')} "
                    f"for {duration} minutes."
                ),
                action="create_event",
                data={"event_id": created.get("id", ""), "link": created.get("htmlLink", "")},
            )
        except Exception as e:
            logger.error(f"Calendar create_event failed: {e}")
            return CalendarResult(ok=False, user_message="Failed to create the event.")

    def _find_free_slot(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return CalendarResult(ok=False, user_message="Google Calendar is not configured.")

        now = datetime.datetime.now().astimezone()
        duration = data.get("duration_minutes", 60)
        period = data.get("period", "afternoon")

        if period == "morning":
            time_min = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            time_max = now.replace(hour=11, minute=59, second=59, microsecond=999999).isoformat()
        elif period == "afternoon":
            time_min = now.replace(hour=12, minute=0, second=0, microsecond=0).isoformat()
            time_max = now.replace(hour=17, minute=59, second=59, microsecond=999999).isoformat()
        elif period == "evening":
            time_min = now.replace(hour=18, minute=0, second=0, microsecond=0).isoformat()
            time_max = now.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
        elif period == "today":
            time_min = now.isoformat()
            time_max = now.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
        elif period == "tomorrow":
            tomorrow = now + datetime.timedelta(days=1)
            time_min = tomorrow.replace(hour=6, minute=0, second=0, microsecond=0).isoformat()
            time_max = tomorrow.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
        else:
            time_min = data.get("timeMin", now.isoformat())
            time_max = data.get("timeMax", now.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat())

        try:
            body = {
                "timeMin": time_min,
                "timeMax": time_max,
                "items": [{"id": "primary"}],
            }
            fb = service.freebusy().query(body=body).execute()
            busy_slots = fb.get("calendars", {}).get("primary", {}).get("busy", [])

            t_min = datetime.datetime.fromisoformat(time_min)
            t_max = datetime.datetime.fromisoformat(time_max)

            gaps = []
            cursor = t_min
            for busy in sorted(busy_slots, key=lambda b: b.get("start", "")):
                busy_start = datetime.datetime.fromisoformat(busy["start"].replace("Z", "+00:00"))
                busy_end = datetime.datetime.fromisoformat(busy["end"].replace("Z", "+00:00"))

                if busy_start > cursor:
                    gap_minutes = (busy_start - cursor).total_seconds() / 60
                    if gap_minutes >= duration:
                        gaps.append((cursor, busy_start))
                if busy_end > cursor:
                    cursor = busy_end

            if cursor < t_max:
                gap_minutes = (t_max - cursor).total_seconds() / 60
                if gap_minutes >= duration:
                    gaps.append((cursor, t_max))

            if not gaps:
                return CalendarResult(
                    ok=True,
                    user_message=f"I couldn't find a free {duration}-minute slot in that period.",
                    action="freebusy",
                    data={"free": False},
                )

            best_start, best_end = gaps[0]
            start_str = best_start.strftime("%I:%M %p").lstrip("0")
            end_str = best_end.strftime("%I:%M %p").lstrip("0")
            return CalendarResult(
                ok=True,
                user_message=f"You have a free {duration}-minute slot from {start_str} to {end_str}.",
                action="freebusy",
                data={
                    "free": True,
                    "start": best_start.isoformat(),
                    "end": best_end.isoformat(),
                    "duration_minutes": duration,
                },
            )

        except Exception as e:
            logger.error(f"Calendar freebusy query failed: {e}")
            return CalendarResult(ok=False, user_message="I couldn't check your availability.")

    def _delete_event(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return CalendarResult(ok=False, user_message="Google Calendar is not configured.")

        query = data.get("query", "")
        if not query:
            return CalendarResult(
                ok=True,
                user_message="Which event should I cancel?",
                action="delete_event",
                data=data,
                requires_input=True,
                input_prompt="Which event should I cancel?",
            )

        try:
            now = datetime.datetime.now().astimezone().isoformat()
            events_result = service.events().list(
                calendarId="primary",
                timeMin=now,
                maxResults=20,
                q=query,
                singleEvents=True,
                orderBy="startTime",
            ).execute()
            events = events_result.get("items", [])

            if not events:
                return CalendarResult(
                    ok=True,
                    user_message=f"I couldn't find any upcoming events matching '{query}'.",
                    action="delete_event",
                    data=data,
                )

            if len(events) == 1:
                ev = events[0]
                summary = ev.get("summary", "(No title)")
                start = ev.get("start", {}).get("dateTime", "")
                time_str = self._format_event_times(start) if start else ""

                if not confirmed:
                    confirm_msg = f"Cancel '{summary}' scheduled {time_str}?"
                    return CalendarResult(
                        ok=True,
                        user_message=confirm_msg,
                        action="delete_event",
                        data={**data, "event_id": ev["id"]},
                        requires_confirmation=True,
                        confirmation_prompt=confirm_msg,
                    )

                service.events().delete(calendarId="primary", eventId=ev["id"]).execute()
                return CalendarResult(
                    ok=True,
                    user_message=f"Cancelled '{summary}'.",
                    action="delete_event",
                    data={"event_id": ev["id"]},
                )

            lines = [f"I found {len(events)} matching events. Which one?"]
            for i, ev in enumerate(events[:5], 1):
                summary = ev.get("summary", "(No title)")
                start = ev.get("start", {}).get("dateTime", "")
                time_str = self._format_event_times(start) if start else ""
                lines.append(f"{i}. {summary}, {time_str}")
            return CalendarResult(
                ok=True,
                user_message=". ".join(lines),
                action="delete_event",
                data={
                    **data,
                    "events": [{"id": e["id"], "summary": e.get("summary", "")} for e in events[:5]],
                },
                requires_input=True,
                input_prompt="Which one should I cancel?",
            )

        except Exception as e:
            logger.error(f"Calendar delete_event failed: {e}")
            return CalendarResult(ok=False, user_message="Failed to cancel the event.")

    def _update_event(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return CalendarResult(ok=False, user_message="Google Calendar is not configured.")

        query = data.get("query", "")
        new_time_str = data.get("new_time", "")
        new_date_str = data.get("new_date", "")

        if not query or not new_time_str:
            return CalendarResult(
                ok=True,
                user_message="Which event would you like to reschedule and to what time?",
                action="update_event",
                data=data,
                requires_input=True,
                input_prompt="Which event would you like to reschedule and to what time?",
            )

        try:
            now = datetime.datetime.now().astimezone().isoformat()
            events_result = service.events().list(
                calendarId="primary",
                timeMin=now,
                maxResults=10,
                q=query,
                singleEvents=True,
                orderBy="startTime",
            ).execute()
            events = events_result.get("items", [])

            if not events:
                return CalendarResult(
                    ok=True,
                    user_message=f"I couldn't find an upcoming event matching '{query}'.",
                    action="update_event",
                    data=data,
                )

            target = events[0]
            old_start = target.get("start", {}).get("dateTime", "")
            old_end = target.get("end", {}).get("dateTime", "")
            summary = target.get("summary", "(No title)")

            try:
                old_start_dt = datetime.datetime.fromisoformat(old_start.replace("Z", "+00:00"))
                old_end_dt = datetime.datetime.fromisoformat(old_end.replace("Z", "+00:00"))
                duration = (old_end_dt - old_start_dt).total_seconds() / 60
            except Exception:
                duration = 60

            new_start_dt = self._build_datetime(new_date_str or "today", new_time_str)
            new_end_dt = new_start_dt + datetime.timedelta(minutes=duration)

            if not confirmed:
                old_time_str = self._format_event_times(old_start, old_end)
                new_time_str_fmt = new_start_dt.strftime("%A, %B %d at %I:%M %p").lstrip("0")
                confirm_msg = f"Move '{summary}' from {old_time_str} to {new_time_str_fmt}?"
                return CalendarResult(
                    ok=True,
                    user_message=confirm_msg,
                    action="update_event",
                    data={
                        **data,
                        "event_id": target["id"],
                        "new_start": new_start_dt.isoformat(),
                        "new_end": new_end_dt.isoformat(),
                    },
                    requires_confirmation=True,
                    confirmation_prompt=confirm_msg,
                )

            event_body = {
                "start": {
                    "dateTime": new_start_dt.isoformat(),
                },
                "end": {
                    "dateTime": new_end_dt.isoformat(),
                },
            }

            service.events().patch(
                calendarId="primary",
                eventId=data["event_id"],
                body=event_body,
                sendUpdates="all",
            ).execute()

            return CalendarResult(
                ok=True,
                user_message=(
                    f"Moved '{summary}' to "
                    f"{new_start_dt.strftime('%A, %B %d at %I:%M %p').lstrip('0')}."
                ),
                action="update_event",
                data={"event_id": target["id"]},
            )

        except Exception as e:
            logger.error(f"Calendar update_event failed: {e}")
            return CalendarResult(ok=False, user_message="Failed to reschedule the event.")

    def _set_reminder(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return CalendarResult(ok=False, user_message="Google Calendar is not configured.")

        minutes_before = data.get("minutes_before", 15)

        try:
            now = datetime.datetime.now().astimezone().isoformat()
            events_result = service.events().list(
                calendarId="primary",
                timeMin=now,
                maxResults=10,
                singleEvents=True,
                orderBy="startTime",
            ).execute()
            events = events_result.get("items", [])

            if not events:
                return CalendarResult(
                    ok=True,
                    user_message="You have no upcoming events to add a reminder to.",
                    action="set_reminder",
                    data={},
                )

            target = events[0]
            summary = target.get("summary", "(No title)")

            if not confirmed:
                start = target.get("start", {}).get("dateTime", "")
                time_str = self._format_event_times(start) if start else ""
                confirm_msg = f"Set a {minutes_before}-minute reminder for '{summary}' {time_str}?"
                return CalendarResult(
                    ok=True,
                    user_message=confirm_msg,
                    action="set_reminder",
                    data={**data, "event_id": target["id"], "summary": summary},
                    requires_confirmation=True,
                    confirmation_prompt=confirm_msg,
                )

            body = {
                "reminders": {
                    "useDefault": False,
                    "overrides": [
                        {"method": "popup", "minutes": minutes_before},
                    ],
                }
            }

            service.events().patch(
                calendarId="primary",
                eventId=data["event_id"],
                body=body,
            ).execute()

            return CalendarResult(
                ok=True,
                user_message=f"Set a {minutes_before}-minute reminder for '{summary}'.",
                action="set_reminder",
                data={"event_id": data["event_id"]},
            )

        except Exception as e:
            logger.error(f"Calendar set_reminder failed: {e}")
            return CalendarResult(ok=False, user_message="Failed to set the reminder.")

    def _get_service(self):
        if self._service is not None:
            return self._service
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            creds = None
            token_path = Path(self._token_path) if self._token_path else Path("data/calendar_token.json")
            creds_path = Path(self._credentials_path) if self._credentials_path else Path("data/credentials.json")
            scopes = ["https://www.googleapis.com/auth/calendar"]

            if token_path.exists():
                creds = Credentials.from_authorized_user_file(str(token_path), scopes)
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    try:
                        creds.refresh(Request())
                    except Exception as e:
                        logger.warning(f"Calendar token refresh failed ({e}), re-authenticating...")
                        if token_path.exists():
                            token_path.unlink()
                        if creds_path.exists():
                            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), scopes)
                            creds = flow.run_local_server(port=0)
                        else:
                            logger.warning("Calendar credentials not found")
                            return None
                elif creds_path.exists():
                    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), scopes)
                    creds = flow.run_local_server(port=0)
                else:
                    logger.warning("Calendar credentials not found")
                    return None
                token_path.parent.mkdir(parents=True, exist_ok=True)
                with open(token_path, "w") as f:
                    f.write(creds.to_json())

            self._service = build("calendar", "v3", credentials=creds)
            return self._service
        except Exception as e:
            logger.error(f"Calendar auth error: {e}")
            return None
