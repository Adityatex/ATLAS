import os
from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

def test_gmail():
    print("--- Gmail Token ---")
    token_path = Path("data/token.json")
    if not token_path.exists():
        print("data/token.json does not exist")
        return False
    try:
        creds = Credentials.from_authorized_user_file(str(token_path), ["https://www.googleapis.com/auth/gmail.modify"])
        print(f"Token loaded. Expired: {creds.expired}. Valid: {creds.valid}")
        if not creds.valid and creds.refresh_token:
            print("Refreshing Gmail token...")
            creds.refresh(Request())
            print("Refresh succeeded!")
        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        print(f"Gmail profile accessed successfully: {profile.get('emailAddress')}")
        return True
    except Exception as e:
        print(f"Gmail test failed: {e}")
        return False

def test_calendar():
    print("\n--- Calendar Token ---")
    token_path = Path("data/calendar_token.json")
    if not token_path.exists():
        print("data/calendar_token.json does not exist")
        return False
    try:
        creds = Credentials.from_authorized_user_file(str(token_path), ["https://www.googleapis.com/auth/calendar"])
        print(f"Token loaded. Expired: {creds.expired}. Valid: {creds.valid}")
        if not creds.valid and creds.refresh_token:
            print("Refreshing Calendar token...")
            creds.refresh(Request())
            print("Refresh succeeded!")
        service = build("calendar", "v3", credentials=creds)
        res = service.calendarList().list(maxResults=1).execute()
        print(f"Calendar accessed successfully: {len(res.get('items', []))} items found")
        return True
    except Exception as e:
        print(f"Calendar test failed: {e}")
        return False

def test_tasks():
    print("\n--- Tasks Token ---")
    token_path = Path("data/tasks_token.json")
    if not token_path.exists():
        print("data/tasks_token.json does not exist")
        return False
    try:
        creds = Credentials.from_authorized_user_file(str(token_path), ["https://www.googleapis.com/auth/tasks"])
        print(f"Token loaded. Expired: {creds.expired}. Valid: {creds.valid}")
        if not creds.valid and creds.refresh_token:
            print("Refreshing Tasks token...")
            creds.refresh(Request())
            print("Refresh succeeded!")
        service = build("tasks", "v1", credentials=creds)
        res = service.tasklists().list(maxResults=1).execute()
        print(f"Tasks accessed successfully: {len(res.get('items', []))} items found")
        return True
    except Exception as e:
        print(f"Tasks test failed: {e}")
        return False

if __name__ == "__main__":
    test_gmail()
    test_calendar()
    test_tasks()
