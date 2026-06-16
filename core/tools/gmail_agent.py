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
    def __init__(self, credentials_path=None, token_path=None, llm_client=None, summarize_client=None):
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._service = None
        self._llm_client = llm_client
        self._summarize_client = summarize_client or llm_client

    @property
    def available(self):
        return self._get_service() is not None

    def run_command(self, text, confirmed=False, stop_event=None, data_override=None, persona="butler"):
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
            return self._check_inbox(data, confirmed, persona)

        if action == "send":
            if hasattr(self, "core") and self.core:
                from core.composition_sessions import SessionManager
                session_mgr = SessionManager()
                active = session_mgr.get_active_session()
                if not active:
                    # Resolve recipient address
                    recipient_raw = data.get("to") or data.get("recipient") or ""
                    if not recipient_raw:
                        m = re.search(r"(?:to|email|mail)\s+([a-zA-Z0-9_\-\.]+)", text, re.IGNORECASE)
                        recipient_raw = m.group(1) if m else "recipient"
                    
                    recipient_email = self.core.resolve_recipient_email(recipient_raw)
                    primary_email = self.get_primary_email()
                    user_name = self.core.config.get("system", {}).get("user_name", "Aditya")
                    
                    from core.email_composer import EmailComposer
                    composer = EmailComposer(self.core.brain)
                    
                    context_info = text
                    details = text
                    if data.get("body"):
                        details += f" (Message body provided: {data['body']})"
                    
                    subject, body = composer.compose(
                        recipient_name=recipient_raw,
                        user_name=user_name,
                        context_info=context_info,
                        details=details
                    )
                    
                    session = session_mgr.create_session(
                        recipient=recipient_email,
                        sender=primary_email,
                        subject=subject,
                        body=body,
                        context_info=text,
                        details=details
                    )
                    
                    return GmailResult(
                        ok=True,
                        user_message="I've generated a draft. You can preview and edit it on the screen.",
                        action="send",
                        data=session.to_dict(),
                        requires_input=False,
                        input_prompt=""
                    )
            return self._prepare_send(data, confirmed)

        if action == "search":
            query = data.get("query", "")
            return self._search_emails(query, confirmed)

        if action == "get_message":
            return self._get_message(data, confirmed, persona)

        if action == "reply":
            return self._reply(data, confirmed)

        if action == "batch_modify":
            return self._batch_modify(data, confirmed)

        if action == "urgent":
            return self._urgent(data, confirmed, persona)

        return GmailResult(ok=False, user_message="Unknown Gmail action.")

    def _parse(self, text):
        lower = text.lower()

        # urgent / triage
        if re.search(r"\b(?:urgent|anything urgent|what'?s? urgent|triage|priority)\b", lower):
            return {"action": "urgent"}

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
        if any(w in lower for w in ["check", "read", "inbox", "unread", "new mail", "any email", "new emails", "latest emails"]):
            unread_only = "unread" in lower
            return {"action": "check", "unread_only": unread_only}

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

    def _check_inbox(self, data, confirmed=False, persona="butler"):
        service = self._get_service()
        if not service:
            return GmailResult(
                ok=False,
                user_message="Gmail is not configured. Set up Google API credentials first.",
            )

        unread_only = data.get("unread_only", False)
        q = "category:primary is:unread" if unread_only else "category:primary"

        try:
            results = service.users().messages().list(userId="me", maxResults=15, q=q, labelIds=["INBOX"]).execute()
            messages = results.get("messages", [])
            if not messages:
                msg = "You have no unread emails." if unread_only else "Your inbox is empty."
                return GmailResult(
                    ok=True,
                    user_message=msg,
                    action="check",
                )

            raw_emails = []
            seen_threads = set()
            for msg in messages:
                if msg.get("threadId") in seen_threads:
                    continue
                seen_threads.add(msg.get("threadId"))
                if len(raw_emails) >= 5:
                    break
                msg_data = service.users().messages().get(userId="me", id=msg["id"], format="full").execute()
                headers = {h["name"]: h["value"] for h in msg_data.get("payload", {}).get("headers", [])}
                sender = headers.get("From", "Unknown")
                subject = headers.get("Subject", "(no subject)")
                body = self._extract_body(msg_data.get("payload", {}))
                raw_emails.append({"from": sender, "subject": subject, "body": body})

            raw_emails.reverse()

            if self._summarize_client and self._summarize_client.available:
                email_text = "\n\n---\n\n".join(f"From: {e['from']}\nSubject: {e['subject']}\nBody:\n{e['body'][:300]}" for e in raw_emails)
                addr = "Sir" if persona != "friend" else "dude"
                prompt = (
                    f"You are ATLAS, a {persona} assistant. Address the user as '{addr}'. "
                    "Provide a brief spoken summary of the emails provided. "
                    "CRITICAL RULE: Summarize duplicate or highly related emails together into a single 1-line summary. "
                    "For other unique emails, provide exactly ONE concise line/sentence each. "
                    "Example: 'First, you have three emails from X about Y. Next, an email from Z about W.'"
                )
                user_msg = email_text
                summary = self._summarize_client.generate(prompt, user_msg)
                return GmailResult(
                    ok=True,
                    user_message=summary,
                    action="check",
                    data={"count": len(messages)}
                )

            # fallback
            previews = []
            for e in raw_emails:
                previews.append(f"From {e['from']} regarding {e['subject']}")
            preview_text = ". ".join(previews)
            return GmailResult(
                ok=True,
                user_message=f"I found {len(messages)} emails. {preview_text}",
                action="check",
                data={"count": len(messages)},
            )

        except Exception as e:
            logger.error(f"Gmail check failed: {e}")
            return GmailResult(ok=False, user_message="I couldn't access your Gmail.")

    def _prepare_send(self, data, confirmed=False):
        to = data.get("to", "")
        if to:
            # Auto-sanitize email from speech-to-text
            to = to.replace(" ", "")
            if "@" not in to:
                to += "@gmail.com"
            data["to"] = to
            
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
            results = service.users().messages().list(userId="me", maxResults=5, q=query, labelIds=["INBOX", "CATEGORY_PERSONAL"]).execute()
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
        if not payload:
            return ""

        import base64
        import re

        def extract_parts(parts):
            text_body = ""
            html_body = ""
            for part in parts:
                mime_type = part.get("mimeType", "")
                data = part.get("body", {}).get("data", "")
                if mime_type == "text/plain" and data:
                    text_body += base64.urlsafe_b64decode(data).decode('utf-8', errors='replace')
                elif mime_type == "text/html" and data:
                    html_body += base64.urlsafe_b64decode(data).decode('utf-8', errors='replace')
                elif part.get("parts"):
                    tb, hb = extract_parts(part.get("parts"))
                    text_body += tb
                    html_body += hb
            return text_body, html_body

        mime_type = payload.get("mimeType", "")
        data = payload.get("body", {}).get("data", "")
        
        text_body, html_body = "", ""
        if mime_type == "text/plain" and data:
            text_body = base64.urlsafe_b64decode(data).decode('utf-8', errors='replace')
        elif mime_type == "text/html" and data:
            html_body = base64.urlsafe_b64decode(data).decode('utf-8', errors='replace')
        elif payload.get("parts"):
            text_body, html_body = extract_parts(payload.get("parts"))

        if text_body.strip():
            return text_body.strip()
        
        if html_body.strip():
            # Strip HTML tags
            clean_text = re.sub(r'<style.*?>.*?</style>', ' ', html_body, flags=re.DOTALL|re.IGNORECASE)
            clean_text = re.sub(r'<script.*?>.*?</script>', ' ', clean_text, flags=re.DOTALL|re.IGNORECASE)
            clean_text = re.sub(r'<[^>]+>', ' ', clean_text)
            # Unescape basic entities
            clean_text = clean_text.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
            clean_text = re.sub(r'\s+', ' ', clean_text).strip()
            return clean_text

        return ""

    def _get_message(self, data, confirmed=False, persona="butler"):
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
            
            if self._summarize_client and self._summarize_client.available:
                email_text = f"From: {sender}\nSubject: {subject}\nBody:\n{body}"
                addr = "Sir" if persona != "friend" else "dude"
                prompt = (
                    f"You are ATLAS, a {persona} assistant. Address the user as '{addr}'. "
                    "Provide a comprehensive spoken summary of this email. "
                    "Do NOT limit yourself to 2 sentences. Ensure you capture all important context, details, and action items. "
                    "Make it sound natural and easy to listen to."
                )
                read_out = self._summarize_client.generate(prompt, email_text)
                user_msg = read_out
            else:
                body = body[:1500]
                user_msg = f"Email from {sender}. Subject: {subject}. {body}" if body else f"Email from {sender}. Subject: {subject}."

            return GmailResult(
                ok=True,
                user_message=user_msg,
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

    def _urgent(self, data, confirmed=False, persona="butler"):
        service = self._get_service()
        if not service:
            return GmailResult(ok=False, user_message="Gmail is not configured.")

        try:
            results = service.users().messages().list(userId="me", maxResults=15, q="is:unread", labelIds=["INBOX", "CATEGORY_PERSONAL"]).execute()
            messages = results.get("messages", [])
            if not messages:
                return GmailResult(ok=True, user_message="You have no unread emails. Nothing urgent.")

            raw_emails = []
            for msg in messages:
                msg_data = service.users().messages().get(userId="me", id=msg["id"], format="full").execute()
                headers = {h["name"]: h["value"] for h in msg_data.get("payload", {}).get("headers", [])}
                body = self._extract_body(msg_data.get("payload", {}))
                raw_emails.append({
                    "from": headers.get("From", "Unknown"),
                    "subject": headers.get("Subject", "(no subject)"),
                    "body": body,
                })

            if self._summarize_client and self._summarize_client.available:
                email_text = "\n\n---\n\n".join(f"From: {e['from']}\nSubject: {e['subject']}\nBody:\n{e['body'][:300]}" for e in raw_emails)
                addr = "Sir" if persona != "friend" else "dude"
                prompt = (
                    f"You are ATLAS, a {persona} assistant. Address the user as '{addr}'. "
                    "Triage these emails. Your goal is to briefly report ONLY urgent or time-sensitive items. "
                    "Group related urgent items concisely. "
                    "Maximum 2 sentences per urgent topic. If absolutely nothing is urgent, just reply: 'Nothing urgent.'"
                )
                result = self._summarize_client.generate(prompt, email_text)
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
                    try:
                        creds.refresh(Request())
                    except Exception as e:
                        logger.warning(f"Token refresh failed ({e}), re-authenticating...")
                        if token_path.exists():
                            token_path.unlink()
                        if creds_path.exists():
                            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), ["https://www.googleapis.com/auth/gmail.modify"])
                            creds = flow.run_local_server(port=0)
                        else:
                            logger.warning("Gmail credentials not found")
                            return None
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

    def get_primary_email(self):
        service = self._get_service()
        if not service:
            return "me@gmail.com"
        try:
            profile = service.users().getProfile(userId="me").execute()
            return profile.get("emailAddress", "me@gmail.com")
        except Exception as e:
            logger.error(f"Failed to get Gmail profile: {e}")
            return "me@gmail.com"

    def send_email_from_session(self, session):
        service = self._get_service()
        if not service:
            return False, "Gmail API is not configured."
        try:
            message = MIMEText(session.body)
            message["to"] = session.recipient
            message["subject"] = session.subject
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
            body = {"raw": raw}
            if session.thread_id:
                body["threadId"] = session.thread_id
            service.users().messages().send(userId="me", body=body).execute()
            logger.info(f"Email sent via session: To: {session.recipient}, Subject: {session.subject}")
            return True, f"Email sent to {session.recipient}."
        except Exception as e:
            logger.error(f"Failed to send email from session: {e}")
            return False, str(e)

    def save_draft_from_session(self, session):
        service = self._get_service()
        if not service:
            return False, "Gmail API is not configured."
        try:
            message = MIMEText(session.body)
            message["to"] = session.recipient
            message["subject"] = session.subject
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
            body = {"message": {"raw": raw}}
            if session.thread_id:
                body["message"]["threadId"] = session.thread_id
            service.users().drafts().create(userId="me", body=body).execute()
            logger.info(f"Draft saved via session: To: {session.recipient}, Subject: {session.subject}")
            return True, "Draft saved."
        except Exception as e:
            logger.error(f"Failed to save draft from session: {e}")
            return False, str(e)
