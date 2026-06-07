import os
import uuid
import time
from core.logger import logger

class EmailCompositionSession:
    def __init__(self, recipient, sender, subject, body, context_info="", details="", thread_id=None):
        self.session_id = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
        self.recipient = recipient
        self.sender = sender
        self.subject = subject
        self.body = body
        self.status = "pending_user_action"
        self.last_modified_by = "auto"
        self.context_info = context_info
        self.details = details
        self.thread_id = thread_id
        self.created_at = time.time()
        self.regenerate_count = 0
        self.original_body = body

    def to_dict(self):
        return {
            "session_id": self.session_id,
            "recipient": self.recipient,
            "sender": self.sender,
            "subject": self.subject,
            "body": self.body,
            "status": self.status,
            "last_modified_by": self.last_modified_by,
            "context_info": self.context_info,
            "details": self.details,
            "thread_id": self.thread_id,
            "regenerate_count": self.regenerate_count
        }

class SessionManager:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(SessionManager, cls).__new__(cls, *args, **kwargs)
            cls._instance._active_session = None
        return cls._instance

    def create_session(self, recipient, sender, subject, body, context_info="", details="", thread_id=None):
        self._active_session = EmailCompositionSession(
            recipient=recipient,
            sender=sender,
            subject=subject,
            body=body,
            context_info=context_info,
            details=details,
            thread_id=thread_id
        )
        logger.info(f"Created active email composition session {self._active_session.session_id}")
        return self._active_session

    def get_active_session(self):
        return self._active_session

    def update_field(self, field, value, modified_by="ui"):
        if not self._active_session:
            return False
        if field == "recipient":
            self._active_session.recipient = value
        elif field == "sender":
            self._active_session.sender = value
        elif field == "subject":
            self._active_session.subject = value
        elif field == "body":
            self._active_session.body = value
        else:
            return False
        self._active_session.last_modified_by = modified_by
        logger.info(f"Updated session field {field} to {value} by {modified_by}")
        return True

    def destroy_session(self):
        if self._active_session:
            logger.info(f"Destroying email composition session {self._active_session.session_id}")
            self._active_session = None
