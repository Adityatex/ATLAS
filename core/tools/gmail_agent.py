import base64
import os
import re
from email.mime.text import MIMEText
from pathlib import Path

from core.logger import logger


class GmailResult:
    def __init__(self, ok=True, user_message="", action="", data=None, requires_confirmation=False, requires_input=False, input_prompt="", confirmation_prompt=""):
        self.ok = ok
        self.user_message = user_message
        self.action = action
        self.data = data or {}
        self.requires_confirmation = requires_confirmation
        self.requires_input = requires_input
        self.input_prompt = input_prompt
        self.confirmation_prompt = confirmation_prompt


class GmailAgent:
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
            return GmailResult(ok=False, user_message="No command provided.")

        data = data_override or {}
        if not data:
            data = self._parse(text)

        if not data:
            return GmailResult(ok=False, user_message="I couldn't understand the Gmail request.")

        action = data.get("action", "check")

        if action == "check":
            return self._check_inbox(confirmed)

        if action == "send":
            return self._prepare_send(data, confirmed)

        if action == "search":
            query = data.get("query", "")
            return self._search_emails(query, confirmed)

        if action == "get_message":
            return self._get_message(data, confirmed)

        if action == "reply":
            return self._reply(data, confirmed)

        if action == "summarize":
            return self._summarize(data, confirmed)

        if action == "batch_modify":
            return self._batch_modify(data, confirmed)

        if action == "urgent":
            return self._urgent(data, confirmed)

        return GmailResult(ok=False, user_message="Unknown Gmail action.")

    def _parse(self, text):
        lower = text.lower()

        # urgent / triage
        if re.search(r"\b(?:urgent|anything urgent|what'?s? urgent|triage|priority)\b", lower):
            return {"action": "urgent"}

        # summarize unread
        if re.search(r"\bsummarize\s+(?:my\s+)?(?:unread\s+)?emails?\b", lower):
            return {"action": "summarize"}

        # reply
        m = re.search(r"reply\s+to\s+(?:that|this|the|an?\s+)email\s*(?:saying\s+(.+?))?$", text, re.IGNORECASE)
        if m:
            result = {"action": "reply"}
            if m.group(1):
                result["body"] = m.group(1).strip()
            return result
        m = re.search(r"reply\s+to\s+(.+?)\s*(?:saying\s+(.+?))?$", text, re.IGNORECASE)
        if m:
            result = {"action": "reply"}
            if m.group(1):
                result["to"] = m.group(1).strip()
            if m.group(2):
                result["body"] = m.group(2).strip()
            return result

        # read / get message from a specific person
        m = re.search(r"read\s+(?:me\s+)?(?:the\s+)?(?:latest|most\s+recent)?\s*email\s+from\s+(.+?)$", text, re.IGNORECASE)
        if m:
            return {"action": "get_message", "from": m.group(1).strip()}

        # batch modify: archive, trash, mark read
        m = re.search(r"(?:archive|trash|delete)\s+(?:all\s+)?(.+?)$", text, re.IGNORECASE)
        if m:
            query = m.group(1).strip()
            batch_action = "archive" if "archive" in lower else "trash"
            return {"action": "batch_modify", "query": query, "batch_action": batch_action}
        m = re.search(r"mark\s+(?:as\s+)?(un)?read\s*(.+?)?$", text, re.IGNORECASE)
        if m:
            is_unread = m.group(1) is not None
            query = m.group(2).strip() if m.group(2) else ""
            return {"action": "batch_modify", "query": query, "batch_action": "mark_unread" if is_unread else "mark_read"}

        # check inbox / unread count
        if any(w in lower for w in ["check", "read", "inbox", "unread", "new mail", "any email"]):
            return {"action": "check"}

        # send email
        m = re.search(r"(?:send|compose|write)\s+(?:an?\s+)?(?:email|mail)\s+(?:to\s+)?(.+?)(?:\s+(?:about|regarding|subject|saying|with subject)\s+(.+?))?(?:\s+(?:saying|body|content|message)\s+(.+?))?$", text, re.IGNORECASE | re.DOTALL)
        if m:
            result = {"action": "send"}
            if m.group(1):
                result["to"] = m.group(1).strip()
            if m.group(2):
                result["subject"] = m.group(2).strip()
            if m.group(3):
                result["body"] = m.group(3).strip()
            return result

        # search
        m = re.search(r"(?:search|find|look for)\s+(?:emails?\s+)?(?:about|regarding|with|for)\s+(.+?)$", text, re.IGNORECASE)
        if m:
            return {"action": "search", "query": m.group(1).strip()}

        return None

    def _check_inbox(self, confirmed=False):
        service = self._get_service()
        if not service:
            return GmailResult(
                ok=False,
                user_message="Gmail is not configured. Set up Google API credentials first.",
            )

        try:
            results = service.users().messages().list(userId="me", maxResults=5, q="is:unread").execute()
            messages = results.get("messages", [])
            if not messages:
                return GmailResult(
                    ok=True,
                    user_message="You have no unread emails.",
                    action="check",
                )

            unread_count = len(messages)
            previews = []
            for msg in messages[:3]:
                msg_data = service.users().messages().get(userId="me", id=msg["id"], format="metadata", metadataHeaders=["From", "Subject"]).execute()
                headers = {h["name"]: h["value"] for h in msg_data.get("payload", {}).get("headers", [])}
                sender = headers.get("From", "Unknown")
                subject = headers.get("Subject", "(no subject)")
                previews.append(f"From: {sender}, Subject: {subject}")

            preview_text = ". ".join(previews)
            return GmailResult(
                ok=True,
                user_message=f"You have {unread_count} unread emails. {preview_text}",
                action="check",
                data={"unread_count": unread_count, "previews": previews},
            )

        except Exception as e:
            logger.error(f"Gmail check failed: {e}")
            return GmailResult(ok=False, user_message="I couldn't access your Gmail.")

    def _prepare_send(self, data, confirmed=False):
        to = data.get("to", "")
        subject = data.get("subject", "")
        body = data.get("body", "")

        if not to:
            return GmailResult(
                ok=True,
                user_message="Who should I send it to?",
                action="send",
                data=data,
                requires_input=True,
                input_prompt="Who should I send the email to?",
            )

        if not subject:
            return GmailResult(
                ok=True,
                user_message="What should the subject be?",
                action="send",
                data=data,
                requires_input=True,
                input_prompt="What should the subject be?",
            )

        if not body:
            return GmailResult(
                ok=True,
                user_message="What should the email say?",
                action="send",
                data=data,
                requires_input=True,
                input_prompt="What should the email body contain?",
            )

        if not confirmed:
            confirm_msg = f"Send email to {to} with subject '{subject}'?"
            return GmailResult(
                ok=True,
                user_message=confirm_msg,
                action="send",
                data=data,
                requires_confirmation=True,
                confirmation_prompt=confirm_msg,
            )

        service = self._get_service()
        if not service:
            return GmailResult(
                ok=False,
                user_message="Gmail is not configured. Set up Google API credentials first.",
                action="send",
                data=data,
            )

        try:
            message = MIMEText(body)
            message["to"] = to
            message["subject"] = subject
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
            service.users().messages().send(userId="me", body={"raw": raw}).execute()
            logger.info(f"Email sent to {to}")
            return GmailResult(
                ok=True,
                user_message=f"Email sent to {to}.",
                action="send",
                data=data,
            )
        except Exception as e:
            logger.error(f"Gmail send failed: {e}")
            return GmailResult(ok=False, user_message="Failed to send email.")

    def _search_emails(self, query, confirmed=False):
        service = self._get_service()
        if not service:
            return GmailResult(ok=False, user_message="Gmail is not configured.")

        try:
            results = service.users().messages().list(userId="me", maxResults=5, q=query).execute()
            messages = results.get("messages", [])
            if not messages:
                return GmailResult(ok=True, user_message=f"No emails found for '{query}'.")

            previews = []
            for msg in messages[:3]:
                msg_data = service.users().messages().get(userId="me", id=msg["id"], format="metadata", metadataHeaders=["From", "Subject"]).execute()
                headers = {h["name"]: h["value"] for h in msg_data.get("payload", {}).get("headers", [])}
                previews.append(f"{headers.get('From', 'Unknown')}: {headers.get('Subject', '(no subject)')}")

            return GmailResult(
                ok=True,
                user_message=f"Found {len(messages)} emails for '{query}': " + ". ".join(previews),
            )
        except Exception as e:
            logger.error(f"Gmail search failed: {e}")
            return GmailResult(ok=False, user_message="Failed to search emails.")

    @staticmethod
    def _extract_body(payload):
        body = ""
        if not payload:
            return body
        mime_type = payload.get("mimeType", "")
        if mime_type == "text/plain" and payload.get("body", {}).get("data"):
            data = payload["body"]["data"]
            body = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
        elif payload.get("parts"):
            for part in payload["parts"]:
                body += GmailAgent._extract_body(part)
                if body.strip():
                    break
        return body.strip()

    def _get_message(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return GmailResult(ok=False, user_message="Gmail is not configured.")

        from_addr = data.get("from", "")
        if not from_addr:
            return GmailResult(
                ok=True,
                user_message="Who should I read the email from?",
                action="get_message",
                data=data,
                requires_input=True,
                input_prompt="Who should I read the email from?",
            )

        try:
            results = service.users().messages().list(userId="me", maxResults=1, q=f"from:{from_addr}").execute()
            messages = results.get("messages", [])
            if not messages:
                return GmailResult(ok=True, user_message=f"No emails found from {from_addr}.")

            msg_id = messages[0]["id"]
            msg_data = service.users().messages().get(userId="me", id=msg_id, format="full").execute()

            headers = {h["name"]: h["value"] for h in msg_data.get("payload", {}).get("headers", [])}
            sender = headers.get("From", "Unknown")
            subject = headers.get("Subject", "(no subject)")
            date = headers.get("Date", "")
            thread_id = msg_data.get("threadId", "")

            body = self._extract_body(msg_data.get("payload", {}))
            body = body[:1500]

            return GmailResult(
                ok=True,
                user_message=f"Email from {sender}. Subject: {subject}. {body}" if body else f"Email from {sender}. Subject: {subject}.",
                action="get_message",
                data={"from": from_addr, "sender": sender, "subject": subject, "body": body, "thread_id": thread_id, "msg_id": msg_id},
            )

        except Exception as e:
            logger.error(f"Gmail get_message failed: {e}")
            return GmailResult(ok=False, user_message="I couldn't read that email.")

    def _reply(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return GmailResult(ok=False, user_message="Gmail is not configured.")

        thread_id = data.get("thread_id", "")
        body = data.get("body", "")
        to = data.get("to", "")

        if not body:
            return GmailResult(
                ok=True,
                user_message="What should I say in the reply?",
                action="reply",
                data=data,
                requires_input=True,
                input_prompt="What should the reply say?",
            )

        if not confirmed:
            confirm_msg = f"Reply saying '{body[:80]}{'...' if len(body) > 80 else ''}'?"
            return GmailResult(
                ok=True,
                user_message=confirm_msg,
                action="reply",
                data=data,
                requires_confirmation=True,
                confirmation_prompt=confirm_msg,
            )

        try:
            if thread_id:
                original = service.users().messages().get(userId="me", id=thread_id, format="metadata", metadataHeaders=["From", "Subject"]).execute()
                orig_headers = {h["name"]: h["value"] for h in original.get("payload", {}).get("headers", [])}
                orig_subject = orig_headers.get("Subject", "")
                if not to:
                    to = orig_headers.get("From", "")
            elif not to:
                return GmailResult(ok=False, user_message="I don't know which email to reply to.")

            message = MIMEText(body)
            message["to"] = to
            message["subject"] = f"Re: {orig_subject}" if thread_id else "Re:"

            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
            send_body = {"raw": raw}
            if thread_id:
                send_body["threadId"] = thread_id

            service.users().messages().send(userId="me", body=send_body).execute()
            logger.info(f"Reply sent to {to}")
            return GmailResult(
                ok=True,
                user_message=f"Reply sent.",
                action="reply",
                data=data,
            )

        except Exception as e:
            logger.error(f"Gmail reply failed: {e}")
            return GmailResult(ok=False, user_message="Failed to send reply.")

    def _summarize(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return GmailResult(ok=False, user_message="Gmail is not configured.")

        try:
            results = service.users().messages().list(userId="me", maxResults=10, q="is:unread").execute()
            messages = results.get("messages", [])
            if not messages:
                return GmailResult(ok=True, user_message="You have no unread emails to summarize.")

            raw_emails = []
            for msg in messages:
                msg_data = service.users().messages().get(userId="me", id=msg["id"], format="metadata", metadataHeaders=["From", "Subject"]).execute()
                headers = {h["name"]: h["value"] for h in msg_data.get("payload", {}).get("headers", [])}
                raw_emails.append({
                    "from": headers.get("From", "Unknown"),
                    "subject": headers.get("Subject", "(no subject)"),
                })

            if self._llm_client and self._llm_client.available:
                email_text = "\n".join(f"- From: {e['from']}, Subject: {e['subject']}" for e in raw_emails)
                summary = self._llm_client.generate(
                    "You are a helpful assistant that summarizes emails concisely for voice output. "
                    "Give a brief 2-3 line summary of the key emails. Focus on who sent what.",
                    f"Summarize these unread emails:\n{email_text}"
                )
                return GmailResult(
                    ok=True,
                    user_message=summary,
                    action="summarize",
                    data={"emails": raw_emails, "count": len(messages)},
                )

            preview_text = ". ".join(f"From {e['from']}: {e['subject']}" for e in raw_emails)
            return GmailResult(
                ok=True,
                user_message=f"You have {len(messages)} unread emails. {preview_text}",
                action="summarize",
                data={"emails": raw_emails, "count": len(messages)},
            )

        except Exception as e:
            logger.error(f"Gmail summarize failed: {e}")
            return GmailResult(ok=False, user_message="I couldn't summarize your emails.")

    def _batch_modify(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return GmailResult(ok=False, user_message="Gmail is not configured.")

        query = data.get("query", "")
        batch_action = data.get("batch_action", "archive")

        if not query and batch_action in ("archive", "trash"):
            return GmailResult(
                ok=True,
                user_message="Which emails should I archive?",
                action="batch_modify",
                data=data,
                requires_input=True,
                input_prompt="Which emails should I modify?",
            )

        if not confirmed:
            action_label = {"archive": "archive", "trash": "delete", "mark_read": "mark as read", "mark_unread": "mark as unread"}
            label = action_label.get(batch_action, batch_action)
            confirm_msg = f"{label.capitalize()} emails matching '{query}'?" if query else f"{label.capitalize()} these emails?"
            return GmailResult(
                ok=True,
                user_message=confirm_msg,
                action="batch_modify",
                data=data,
                requires_confirmation=True,
                confirmation_prompt=confirm_msg,
            )

        try:
            results = service.users().messages().list(userId="me", maxResults=50, q=query).execute()
            msg_ids = [m["id"] for m in results.get("messages", [])]
            if not msg_ids:
                return GmailResult(ok=True, user_message=f"No emails found matching '{query}'.")

            if batch_action == "archive":
                service.users().messages().batchModify(userId="me", body={"ids": msg_ids, "removeLabelIds": ["INBOX"]}).execute()
            elif batch_action == "trash":
                for mid in msg_ids:
                    service.users().messages().trash(userId="me", id=mid).execute()
            elif batch_action == "mark_read":
                service.users().messages().batchModify(userId="me", body={"ids": msg_ids, "removeLabelIds": ["UNREAD"]}).execute()
            elif batch_action == "mark_unread":
                service.users().messages().batchModify(userId="me", body={"ids": msg_ids, "addLabelIds": ["UNREAD"]}).execute()

            action_label = {"archive": "archived", "trash": "deleted", "mark_read": "marked as read", "mark_unread": "marked as unread"}
            label = action_label.get(batch_action, batch_action)
            logger.info(f"Batch {batch_action}: {len(msg_ids)} emails affected")
            return GmailResult(
                ok=True,
                user_message=f"{len(msg_ids)} emails {label}.",
                action="batch_modify",
                data={"count": len(msg_ids), "action": batch_action},
            )

        except Exception as e:
            logger.error(f"Gmail batch_modify failed: {e}")
            return GmailResult(ok=False, user_message="Failed to modify emails.")

    def _urgent(self, data, confirmed=False):
        service = self._get_service()
        if not service:
            return GmailResult(ok=False, user_message="Gmail is not configured.")

        try:
            results = service.users().messages().list(userId="me", maxResults=15, q="is:unread").execute()
            messages = results.get("messages", [])
            if not messages:
                return GmailResult(ok=True, user_message="You have no unread emails. Nothing urgent.")

            raw_emails = []
            for msg in messages:
                msg_data = service.users().messages().get(userId="me", id=msg["id"], format="metadata", metadataHeaders=["From", "Subject"]).execute()
                headers = {h["name"]: h["value"] for h in msg_data.get("payload", {}).get("headers", [])}
                raw_emails.append({
                    "from": headers.get("From", "Unknown"),
                    "subject": headers.get("Subject", "(no subject)"),
                })

            if self._llm_client and self._llm_client.available:
                email_text = "\n".join(f"From: {e['from']}, Subject: {e['subject']}" for e in raw_emails)
                result = self._llm_client.generate(
                    "You are an email triage assistant. Review these unread emails and identify which ones are urgent or time-sensitive. "
                    "Consider keywords like 'deadline', 'urgent', 'ASAP', 'meeting', 'review', 'action required', 'today', 'tomorrow'. "
                    "Output a brief voice-friendly summary of only the urgent items, or say 'Nothing urgent.' if none are urgent.",
                    f"Unread emails:\n{email_text}"
                )
                return GmailResult(
                    ok=True,
                    user_message=result,
                    action="urgent",
                    data={"emails": raw_emails, "count": len(messages)},
                )

            preview_text = ". ".join(f"From {e['from']}: {e['subject']}" for e in raw_emails)
            return GmailResult(
                ok=True,
                user_message=f"You have {len(messages)} unread emails. I couldn't check urgency. {preview_text}",
                action="urgent",
                data={"emails": raw_emails, "count": len(messages)},
            )

        except Exception as e:
            logger.error(f"Gmail urgent check failed: {e}")
            return GmailResult(ok=False, user_message="I couldn't check for urgent emails.")

    def _get_service(self):
        if self._service is not None:
            return self._service
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            creds = None
            token_path = Path(self._token_path) if self._token_path else Path("data/token.json")
            creds_path = Path(self._credentials_path) if self._credentials_path else Path("data/credentials.json")

            if token_path.exists():
                creds = Credentials.from_authorized_user_file(str(token_path), ["https://www.googleapis.com/auth/gmail.modify"])
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                elif creds_path.exists():
                    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), ["https://www.googleapis.com/auth/gmail.modify"])
                    creds = flow.run_local_server(port=0)
                else:
                    logger.warning("Gmail credentials not found")
                    return None
                token_path.parent.mkdir(parents=True, exist_ok=True)
                with open(token_path, "w") as f:
                    f.write(creds.to_json())

            self._service = build("gmail", "v1", credentials=creds)
            return self._service
        except Exception as e:
            logger.error(f"Gmail auth error: {e}")
            return None
