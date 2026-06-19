import datetime
import re
from pathlib import Path

from core.logger import logger


class TasksResult:
    def __init__(self, ok=True, user_message="", action="", data=None, requires_confirmation=False, requires_input=False, input_prompt="", confirmation_prompt=""):
        self.ok = ok
        self.user_message = user_message
        self.action = action
        self.data = data or {}
        self.requires_confirmation = requires_confirmation
        self.requires_input = requires_input
        self.input_prompt = input_prompt
        self.confirmation_prompt = confirmation_prompt


class TasksAgent:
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
            return TasksResult(ok=False, user_message="No tasks command provided.")

        if data_override:
            data = dict(data_override)
            action = data.get("action")
            if action == "create_task":
                if not data.get("title"):
                    data["title"] = text
                elif "target_list" in data and not data["target_list"]:
                    data["target_list"] = text
                elif "due_iso" in data and not data["due_iso"]:
                    data["due"] = text
                elif not data.get("due"):
                    data["due"] = text
            elif action in ("complete_task", "delete_task", "move_task"):
                if data.get("tasks"):
                    data["selection"] = text
                elif not data.get("title"):
                    data["title"] = text
                elif action == "move_task" and not data.get("target_list"):
                    data["target_list"] = text
        else:
            data = self._parse(text)

        if not data:
            return TasksResult(ok=False, user_message="I couldn't understand the tasks request.")

        action = data.get("action", "list_tasks")

        if action == "list_tasks":
            return self._list_tasks(data, confirmed)
        if action == "create_task":
            return self._create_task(data, confirmed)
        if action == "complete_task":
            return self._complete_task(data, confirmed)
        if action == "delete_task":
            return self._delete_task(data, confirmed)
        if action == "move_task":
            return self._move_task(data, confirmed)

        return TasksResult(ok=False, user_message="Unknown tasks action.")

    def _parse(self, text):
        lower = text.lower()

        m = re.search(r"(?:add|create|make|put)\s+(?:a\s+|an?\s+)?task\s+(?:called\s+|named\s+|titled\s+)?['\"]?(.+?)['\"]?(?:\s+(?:due|by|for)\s+(.+?))?(?:\s+to\s+(?:my\s+)?tasks)?$", text, re.IGNORECASE)
        if m:
            title = m.group(1).strip()
            due_str = m.group(2).strip() if m.group(2) else ""
            result = {"action": "create_task", "title": title}
            if due_str:
                result["due"] = due_str
            return result

        m = re.search(r"(?:add|create|make|put)\s+(.+?)\s+to\s+(?:my\s+)?tasks(?:\s+(?:due|by|for)\s+(.+?))?$", text, re.IGNORECASE)
        if m:
            title = m.group(1).strip()
            due_str = m.group(2).strip() if m.group(2) else ""
            result = {"action": "create_task", "title": title}
            if due_str:
                result["due"] = due_str
            return result

        if re.search(r"\b(?:what\s+do\s+i\s+have\s+on\s+my\s+plate|what\s+are\s+my\s+tasks|list\s+(?:my\s+)?tasks|show\s+(?:my\s+)?tasks|my\s+tasks)\b", lower):
            return {"action": "list_tasks", "filter": "today"}

        if re.search(r"\b(?:show|list|get)\s+(?:me\s+)?(?:my\s+)?completed\s+tasks(?:\s+(?:from|for)\s+(?:today|yesterday))?\b", lower):
            return {"action": "list_tasks", "filter": "completed_today"}

        m = re.search(r"(?:mark|set|complete|check\s+off)\s+(.+?)\s+(?:as\s+)?(?:done|completed|finished|checked|off)", text, re.IGNORECASE)
        if m:
            return {"action": "complete_task", "title": m.group(1).strip()}

        m = re.search(r"(?:delete|remove|kill|erase)\s+(?:the\s+|that\s+)?(.+?)\s*(?:task)?\s*$", text, re.IGNORECASE)
        if m:
            title = m.group(1).strip()
            if title.lower() in ("task", "tasks"):
                return None
            return {"action": "delete_task", "title": title}

        m = re.search(r"(?:move|transfer)\s+['\"]?(.+?)['\"]?\s+(?:task\s+)?to\s+(?:my\s+)?['\"]?(.+?)['\"]?\s*(?:task)?\s*list\s*$", text, re.IGNORECASE)
        if m:
            return {"action": "move_task", "title": m.group(1).strip(), "target_list": m.group(2).strip()}

        return None

    def _build_due_datetime(self, due_str):
        now = datetime.datetime.now(datetime.timezone.utc)
        dl = due_str.lower().strip()

        if dl in ("today",):
            return now.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
        if dl in ("tomorrow",):
            tomorrow = now + datetime.timedelta(days=1)
            return tomorrow.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()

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
            due_date = now.date() + datetime.timedelta(days=days_ahead)
            return datetime.datetime.combine(due_date, datetime.time(23, 59, 59, tzinfo=datetime.timezone.utc)).isoformat()

        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%B %d", "%b %d"):
            try:
                dt = datetime.datetime.strptime(dl, fmt)
                return dt.replace(hour=23, minute=59, second=59, tzinfo=datetime.timezone.utc).isoformat()
            except ValueError:
                continue

        if self._llm_client and self._llm_client.available:
            try:
                system_prompt = "You are an expert date and time parser. Convert the user's natural language datetime into a strict ISO-8601 string (e.g. 2026-06-08T19:00:00Z). Output ONLY the ISO-8601 string, with no other text. If it is completely invalid or cannot be parsed, output INVALID."
                user_message = f"Current UTC time is: {now.isoformat()}. Parse this: '{due_str}'"
                resp = self._llm_client.generate(system_prompt, user_message).strip()
                if resp and resp != "INVALID":
                    try:
                        datetime.datetime.fromisoformat(resp.replace("Z", "+00:00"))
                        return resp
                    except ValueError:
                        pass
            except Exception as e:
                logger.error(f"LLM date parsing failed: {e}")

        return None

    def _resolve_selection(self, data):
        if "selection" in data and "tasks" in data:
            sel = str(data.pop("selection")).strip()
            tasks_list = data.pop("tasks")
            chosen = None

            try:
                idx = int(sel)
                if 1 <= idx <= len(tasks_list):
                    chosen = tasks_list[idx - 1]
            except ValueError:
                pass

            if not chosen:
                sel_lower = sel.lower()
                for t in tasks_list:
                    if sel_lower in t.get("title", "").lower():
                        chosen = t
                        break

            if not chosen and self._llm_client and self._llm_client.available:
                try:
                    system_prompt = "You are a task selector. The user was asked to pick one of the following tasks. Based on their response, reply with ONLY the integer index (1, 2, etc.) of the task they meant. If it is ambiguous or none match, reply with INVALID."
                    options_text = []
                    for i, t in enumerate(tasks_list, 1):
                        title = t.get("title", "")
                        due = self._format_due(t.get("due", ""))
                        due_info = f" (due: {due})" if due else ""
                        options_text.append(f"{i}. {title}{due_info}")
                    
                    user_msg = "Tasks:\n" + "\n".join(options_text) + f"\n\nUser response: '{sel}'"
                    resp = self._llm_client.generate(system_prompt, user_msg).strip()
                    import re
                    match = re.search(r'\b(\d+)\b', resp)
                    if match:
                        idx = int(match.group(1))
                        if 1 <= idx <= len(tasks_list):
                            chosen = tasks_list[idx - 1]
                except Exception as e:
                    logger.error(f"LLM selection failed: {e}")

            if chosen:
                data["title"] = chosen.get("title", "")
                data["task_id"] = chosen["id"]
                data["tasklist_id"] = chosen.get("tasklist_id")
                return True, []
            else:
                return False, tasks_list
        return True, []

    def _format_due(self, due_iso):
        if not due_iso:
            return ""
        try:
            dt = datetime.datetime.fromisoformat(due_iso.replace("Z", "+00:00"))
            return dt.strftime("%A, %B %d").lstrip("0")
        except Exception:
            return due_iso

    def _search_task_by_title(self, service, tasklist_id, title, max_results=20):
        if tasklist_id:
            tasklist_ids = [tasklist_id]
        else:
            try:
                results = service.tasklists().list().execute()
                tasklist_ids = [tl["id"] for tl in results.get("items", [])]
            except Exception as e:
                logger.error(f"Tasklist list failed: {e}")
                return []

        lower_title = title.lower().strip()
        candidates = []
        fuzzy_candidates = []

        for tl_id in tasklist_ids:
            try:
                tasks_result = service.tasks().list(tasklist=tl_id, maxResults=max_results, showHidden=True).execute()
                items = tasks_result.get("items", [])
            except Exception as e:
                logger.error(f"Tasks list failed during search: {e}")
                continue

            for t in items:
                t["tasklist_id"] = tl_id
                t_title = t.get("title", "")
                if lower_title == t_title.lower().strip():
                    candidates.append(t)
                elif lower_title in t_title.lower() or t_title.lower() in lower_title:
                    fuzzy_candidates.append(t)

        if not candidates:
            candidates = fuzzy_candidates

        return candidates

    def _find_tasklist(self, service, name):
        try:
            results = service.tasklists().list().execute()
            items = results.get("items", [])
        except Exception as e:
            logger.error(f"Tasklist list failed: {e}")
            return None

        lower_name = name.lower().strip()
        for tl in items:
            if tl.get("title", "").lower().strip() == lower_name:
                return tl

        for tl in items:
            if lower_name in tl.get("title", "").lower() or tl.get("title", "").lower() in lower_name:
                return tl

        return None

    def _list_tasks(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return TasksResult(ok=False, user_message="Google Tasks is not configured.")

        now = datetime.datetime.now(datetime.timezone.utc)
        task_filter = data.get("filter", "today")

        tasklist_id = "@default"

        params = {"tasklist": tasklist_id, "maxResults": 100, "showHidden": True}

        if task_filter == "completed_today":
            day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            day_end = now.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
            params["completedMin"] = day_start
            params["completedMax"] = day_end
            params["showCompleted"] = True
            params["showHidden"] = True
            label = "completed today"
        else:
            params["dueMin"] = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            params["dueMax"] = now.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
            label = "due today"

        try:
            tasks_result = service.tasks().list(**params).execute()
            items = tasks_result.get("items", [])
        except Exception as e:
            logger.error(f"Tasks list failed: {e}")
            return TasksResult(ok=False, user_message="I couldn't retrieve your tasks.")

        if task_filter == "completed_today":
            completed_items = [t for t in items if t.get("status") == "completed"]
            if not completed_items:
                return TasksResult(
                    ok=True,
                    user_message="You have no completed tasks from today.",
                    action="list_tasks",
                    data={"tasks": [], "filter": task_filter},
                )
            title_parts = [f"You completed {len(completed_items)} task{'s' if len(completed_items) > 1 else ''} today."]
            for t in completed_items:
                title = t.get("title", "(Untitled)")
                title_parts.append(title)

            return TasksResult(
                ok=True,
                user_message=". ".join(title_parts),
                action="list_tasks",
                data={"tasks": completed_items, "filter": task_filter, "count": len(completed_items)},
            )

        incomplete = [t for t in items if t.get("status") != "completed"]
        if not incomplete:
            return TasksResult(
                ok=True,
                user_message=f"You have no tasks {label}. A clear plate, Sir.",
                action="list_tasks",
                data={"tasks": [], "filter": task_filter},
            )

        tts_parts = [f"You have {len(incomplete)} task{'s' if len(incomplete) > 1 else ''} {label}."]
        for t in incomplete:
            title = t.get("title", "(Untitled)")
            due = t.get("due", "")
            due_str = self._format_due(due)
            if due_str:
                tts_parts.append(f"{title}, {due_str}")
            else:
                tts_parts.append(title)

        return TasksResult(
            ok=True,
            user_message=". ".join(tts_parts),
            action="list_tasks",
            data={"tasks": incomplete, "filter": task_filter, "count": len(incomplete)},
        )

    def _create_task(self, data, confirmed=False):
        title = data.get("title", "")
        due_str = data.get("due", "")
        target_list = data.get("target_list", "")

        if not title:
            return TasksResult(
                ok=True,
                user_message="What should the task be called?",
                action="create_task",
                data=data,
                requires_input=True,
                input_prompt="What should the task be called?",
            )

        due_iso = None
        if due_str:
            due_iso = self._build_due_datetime(due_str)
            if not due_iso:
                return TasksResult(
                    ok=True,
                    user_message=f"I couldn't understand the due date '{due_str}'. Please try again.",
                    action="create_task",
                    data=data,
                    requires_input=True,
                    input_prompt="What is the due date? (e.g., Friday, tomorrow, 2026-06-10)",
                )

        service = self._get_service()
        if not service:
            return TasksResult(ok=False, user_message="Google Tasks is not configured.")

        tasklist_id = None
        tasklist_name = ""
        if target_list:
            target_tl = self._find_tasklist(service, target_list)
            if not target_tl:
                return TasksResult(
                    ok=True,
                    user_message=f"I couldn't find a task list named '{target_list}'. Which list should I add it to?",
                    action="create_task",
                    data={**data, "target_list": ""},
                    requires_input=True,
                    input_prompt="Which list should I add it to?",
                )
            tasklist_id = target_tl["id"]
            tasklist_name = target_tl["title"]

        if not confirmed:
            due_text = f" due {self._format_due(due_iso)}" if due_iso else ""
            list_text = f" in '{tasklist_name}'" if tasklist_name else ""
            confirm_msg = f"Create task '{title}'{list_text}{due_text}?"
            return TasksResult(
                ok=True,
                user_message=confirm_msg,
                action="create_task",
                data={**data, "due_iso": due_iso, "target_list": tasklist_name if tasklist_name else ""},
                requires_confirmation=True,
                confirmation_prompt=confirm_msg,
            )

        if not tasklist_id:
            tasklist_id = "@default"
            tasklist_name = "default list"

        body = {"title": title, "notes": "", "status": "needsAction"}
        if due_iso:
            body["due"] = due_iso

        try:
            created = service.tasks().insert(tasklist=tasklist_id, body=body).execute()
            due_text = f" due {self._format_due(due_iso)}" if due_iso else ""
            list_text = f" in '{tasklist_name}'" if target_list else ""
            logger.info(f"Task created: {created.get('id', '')}")
            return TasksResult(
                ok=True,
                user_message=f"Task '{title}' created{list_text}{due_text}.",
                action="create_task",
                data={"task_id": created.get("id", ""), "title": title},
            )
        except Exception as e:
            logger.error(f"Tasks create failed: {e}")
            return TasksResult(ok=False, user_message="Failed to create the task.")

    def _complete_task(self, data, confirmed=False):
        title = data.get("title", "")

        if not title:
            return TasksResult(
                ok=True,
                user_message="Which task should I mark as done?",
                action="complete_task",
                data=data,
                requires_input=True,
                input_prompt="Which task should I mark as done?",
            )

        service = self._get_service()
        if not service:
            return TasksResult(ok=False, user_message="Google Tasks is not configured.")



        target_list = data.get("target_list", "")
        tasklist_id = None
        if target_list:
            target_tl = self._find_tasklist(service, target_list)
            if target_tl:
                tasklist_id = target_tl["id"]
            else:
                return TasksResult(ok=True, user_message=f"I couldn't find a task list named '{target_list}'.", action="complete_task", data=data)

        resolved, prev_tasks = self._resolve_selection(data)
        if not resolved:
            return TasksResult(ok=True, user_message="I couldn't understand which one you meant. Which one?", action="complete_task", data={**data, "tasks": prev_tasks}, requires_input=True, input_prompt="Which one should I mark as done?")

        if data.get("task_id"):
            tl_id = data.get("tasklist_id") or tasklist_id or "@default"
            try:
                task = service.tasks().get(tasklist=tl_id, task=data["task_id"]).execute()
                task["tasklist_id"] = tl_id
                candidates = [task]
            except Exception:
                candidates = []
        else:
            candidates = self._search_task_by_title(service, tasklist_id, data.get("title", ""))
            due_str = data.get("due", "")
            if due_str:
                due_iso = self._build_due_datetime(due_str)
                if due_iso:
                    expected_date = due_iso[:10]
                    filtered = [t for t in candidates if t.get("due", "").startswith(expected_date)]
                    if filtered:
                        candidates = filtered

        if not candidates:
            return TasksResult(
                ok=True,
                user_message=f"I couldn't find a task matching '{title}'.",
                action="complete_task",
                data=data,
            )

        if len(candidates) == 1:
            task = candidates[0]
            task_title = task.get("title", "(Untitled)")

            if not confirmed:
                confirm_msg = f"Mark '{task_title}' as completed?"
                return TasksResult(
                    ok=True,
                    user_message=confirm_msg,
                    action="complete_task",
                    data={**data, "task_id": task["id"]},
                    requires_confirmation=True,
                    confirmation_prompt=confirm_msg,
                )

            tl_id = task.get("tasklist_id") or tasklist_id or "@default"
            task["status"] = "completed"
            task["completed"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            service.tasks().update(tasklist=tl_id, task=task["id"], body=task).execute()
            return TasksResult(
                ok=True,
                user_message=f"'{task_title}' marked as done.",
                action="complete_task",
                data={"task_id": task["id"], "tasklist_id": tl_id},
            )

        lines = [f"I found {len(candidates)} matching tasks. Which one?"]
        for i, t in enumerate(candidates[:5], 1):
            lines.append(f"{i}. {t.get('title', '(Untitled)')}")
        return TasksResult(
            ok=True,
            user_message=". ".join(lines),
            action="complete_task",
            data={
                **data,
                "tasks": [{"id": t["id"], "title": t.get("title", ""), "tasklist_id": t.get("tasklist_id"), "due": t.get("due", "")} for t in candidates[:5]],
            },
            requires_input=True,
            input_prompt="Which one should I mark as done?",
        )

    def _delete_task(self, data, confirmed=False):
        title = data.get("title", "")

        if not title:
            return TasksResult(
                ok=True,
                user_message="Which task should I delete?",
                action="delete_task",
                data=data,
                requires_input=True,
                input_prompt="Which task should I delete?",
            )

        service = self._get_service()
        if not service:
            return TasksResult(ok=False, user_message="Google Tasks is not configured.")



        target_list = data.get("target_list", "")
        tasklist_id = None
        if target_list:
            target_tl = self._find_tasklist(service, target_list)
            if target_tl:
                tasklist_id = target_tl["id"]
            else:
                return TasksResult(ok=True, user_message=f"I couldn't find a task list named '{target_list}'.", action="delete_task", data=data)

        resolved, prev_tasks = self._resolve_selection(data)
        if not resolved:
            return TasksResult(ok=True, user_message="I couldn't understand which one you meant. Which one?", action="delete_task", data={**data, "tasks": prev_tasks}, requires_input=True, input_prompt="Which one should I delete?")

        if data.get("task_id"):
            tl_id = data.get("tasklist_id") or tasklist_id or "@default"
            try:
                task = service.tasks().get(tasklist=tl_id, task=data["task_id"]).execute()
                task["tasklist_id"] = tl_id
                candidates = [task]
            except Exception:
                candidates = []
        else:
            candidates = self._search_task_by_title(service, tasklist_id, data.get("title", ""))
            due_str = data.get("due", "")
            if due_str:
                due_iso = self._build_due_datetime(due_str)
                if due_iso:
                    expected_date = due_iso[:10]
                    filtered = [t for t in candidates if t.get("due", "").startswith(expected_date)]
                    if filtered:
                        candidates = filtered

        if not candidates:
            return TasksResult(
                ok=True,
                user_message=f"I couldn't find a task matching '{title}'.",
                action="delete_task",
                data=data,
            )

        if len(candidates) == 1:
            task = candidates[0]
            task_title = task.get("title", "(Untitled)")

            if not confirmed:
                confirm_msg = f"Delete '{task_title}'?"
                return TasksResult(
                    ok=True,
                    user_message=confirm_msg,
                    action="delete_task",
                    data={**data, "task_id": task["id"]},
                    requires_confirmation=True,
                    confirmation_prompt=confirm_msg,
                )

            tl_id = task.get("tasklist_id") or tasklist_id or "@default"
            service.tasks().delete(tasklist=tl_id, task=task["id"]).execute()
            return TasksResult(
                ok=True,
                user_message=f"'{task_title}' deleted.",
                action="delete_task",
                data={"task_id": task["id"], "tasklist_id": tl_id},
            )

        lines = [f"I found {len(candidates)} matching tasks. Which one?"]
        for i, t in enumerate(candidates[:5], 1):
            lines.append(f"{i}. {t.get('title', '(Untitled)')}")
        return TasksResult(
            ok=True,
            user_message=". ".join(lines),
            action="delete_task",
            data={
                **data,
                "tasks": [{"id": t["id"], "title": t.get("title", ""), "tasklist_id": t.get("tasklist_id"), "due": t.get("due", "")} for t in candidates[:5]],
            },
            requires_input=True,
            input_prompt="Which one should I delete?",
        )

    def _move_task(self, data, confirmed=False):
        title = data.get("title", "")
        target_list = data.get("target_list", "")

        if not title:
            return TasksResult(
                ok=True,
                user_message="Which task should I move?",
                action="move_task",
                data=data,
                requires_input=True,
                input_prompt="Which task should I move?",
            )

        if not target_list:
            return TasksResult(
                ok=True,
                user_message="Which task list should I move it to?",
                action="move_task",
                data=data,
                requires_input=True,
                input_prompt="Which task list should I move it to?",
            )

        service = self._get_service()
        if not service:
            return TasksResult(ok=False, user_message="Google Tasks is not configured.")

        source_list = data.get("source_list", "")
        tasklist_id = None
        if source_list:
            source_tl = self._find_tasklist(service, source_list)
            if source_tl:
                tasklist_id = source_tl["id"]
            else:
                return TasksResult(ok=True, user_message=f"I couldn't find a task list named '{source_list}'.", action="move_task", data=data)

        target_tl = self._find_tasklist(service, target_list)
        if not target_tl:
            return TasksResult(
                ok=True,
                user_message=f"I couldn't find a task list named '{target_list}'.",
                action="move_task",
                data=data,
            )

        resolved, prev_tasks = self._resolve_selection(data)
        if not resolved:
            return TasksResult(ok=True, user_message="I couldn't understand which one you meant. Which one?", action="move_task", data={**data, "tasks": prev_tasks}, requires_input=True, input_prompt="Which one should I move?")

        if data.get("task_id"):
            tl_id = data.get("tasklist_id") or tasklist_id or "@default"
            try:
                task = service.tasks().get(tasklist=tl_id, task=data["task_id"]).execute()
                task["tasklist_id"] = tl_id
                candidates = [task]
            except Exception:
                candidates = []
        else:
            candidates = self._search_task_by_title(service, tasklist_id, data.get("title", ""))
            due_str = data.get("due", "")
            if due_str:
                due_iso = self._build_due_datetime(due_str)
                if due_iso:
                    expected_date = due_iso[:10]
                    filtered = [t for t in candidates if t.get("due", "").startswith(expected_date)]
                    if filtered:
                        candidates = filtered

        if not candidates:
            return TasksResult(
                ok=True,
                user_message=f"I couldn't find a task matching '{title}' in your default list.",
                action="move_task",
                data=data,
            )

        if len(candidates) == 1:
            task = candidates[0]
            task_title = task.get("title", "(Untitled)")

            if not confirmed:
                confirm_msg = f"Move '{task_title}' to '{target_tl['title']}'?"
                return TasksResult(
                    ok=True,
                    user_message=confirm_msg,
                    action="move_task",
                    data={**data, "task_id": task["id"], "target_tasklist_id": target_tl["id"], "target_tasklist_name": target_tl["title"]},
                    requires_confirmation=True,
                    confirmation_prompt=confirm_msg,
                )

            tl_id = task.get("tasklist_id") or tasklist_id or "@default"
            
            # Google Tasks API move endpoint is for reordering within the same list. 
            # To move between lists, we insert in new list and delete from old.
            if tl_id != target_tl["id"]:
                try:
                    new_task = {k: v for k, v in task.items() if k not in ["id", "etag", "selfLink", "position", "updated", "tasklist_id"]}
                    created = service.tasks().insert(tasklist=target_tl["id"], body=new_task).execute()
                    service.tasks().delete(tasklist=tl_id, task=task["id"]).execute()
                    task["id"] = created["id"]
                except Exception as e:
                    logger.error(f"Failed to move task across lists: {e}")
                    return TasksResult(ok=False, user_message="Failed to move the task.")

            return TasksResult(
                ok=True,
                user_message=f"'{task_title}' moved to '{target_tl['title']}'.",
                action="move_task",
                data={"task_id": task["id"], "target_tasklist_id": target_tl["id"]},
            )

        lines = [f"I found {len(candidates)} matching tasks. Which one?"]
        for i, t in enumerate(candidates[:5], 1):
            lines.append(f"{i}. {t.get('title', '(Untitled)')}")
        return TasksResult(
            ok=True,
            user_message=". ".join(lines),
            action="move_task",
            data={
                **data,
                "tasks": [{"id": t["id"], "title": t.get("title", ""), "tasklist_id": t.get("tasklist_id"), "due": t.get("due", "")} for t in candidates[:5]],
            },
            requires_input=True,
            input_prompt="Which one should I move?",
        )

    def _get_service(self):
        if self._service is not None:
            return self._service
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            creds = None
            token_path = Path(self._token_path) if self._token_path else Path("data/tasks_token.json")
            creds_path = Path(self._credentials_path) if self._credentials_path else Path("data/credentials.json")
            scopes = ["https://www.googleapis.com/auth/tasks"]

            if token_path.exists():
                creds = Credentials.from_authorized_user_file(str(token_path), scopes)
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    try:
                        creds.refresh(Request())
                    except Exception as e:
                        logger.warning(f"Tasks token refresh failed ({e}), re-authenticating...")
                        if token_path.exists():
                            token_path.unlink()
                        if creds_path.exists():
                            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), scopes)
                            creds = flow.run_local_server(port=0)
                        else:
                            logger.warning("Tasks credentials not found")
                            return None
                elif creds_path.exists():
                    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), scopes)
                    creds = flow.run_local_server(port=0)
                else:
                    logger.warning("Tasks credentials not found")
                    return None
                token_path.parent.mkdir(parents=True, exist_ok=True)
                with open(token_path, "w") as f:
                    f.write(creds.to_json())

            self._service = build("tasks", "v1", credentials=creds)
            return self._service
        except Exception as e:
            logger.error(f"Tasks auth error: {e}")
            return None
