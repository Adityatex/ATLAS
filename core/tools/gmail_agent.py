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
    def __init__(self, credentials_path=None, token_path=None):
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._service = None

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

        return GmailResult(ok=False, user_message="Unknown Gmail action.")

    def _parse(self, text):
        lower = text.lower()

        if any(w in lower for w in ["check", "read", "inbox", "unread", "new mail", "any email"]):
            return {"action": "check"}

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
