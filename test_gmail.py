import pickle
import os
from googleapiclient.discovery import build

creds_path = 'data/gmail_token.pickle'
if os.path.exists(creds_path):
    with open(creds_path, 'rb') as token:
        creds = pickle.load(token)
    service = build('gmail', 'v1', credentials=creds)
    
    print("Testing labelIds=['INBOX', 'CATEGORY_PERSONAL'] (Current ATLAS behavior)")
    results = service.users().messages().list(userId='me', maxResults=5, q='', labelIds=['INBOX', 'CATEGORY_PERSONAL']).execute()
    for msg in results.get('messages', []):
        msg_data = service.users().messages().get(userId='me', id=msg['id'], format='metadata', metadataHeaders=['From', 'Subject', 'Date']).execute()
        headers = {h['name']: h['value'] for h in msg_data['payload']['headers']}
        print(f"Msg: {msg['id']} | Date: {headers.get('Date')} | From: {headers.get('From')} | Subj: {headers.get('Subject')}")

    print("\nTesting labelIds=['INBOX'] ONLY")
    results = service.users().messages().list(userId='me', maxResults=5, q='', labelIds=['INBOX']).execute()
    for msg in results.get('messages', []):
        msg_data = service.users().messages().get(userId='me', id=msg['id'], format='metadata', metadataHeaders=['From', 'Subject', 'Date']).execute()
        headers = {h['name']: h['value'] for h in msg_data['payload']['headers']}
        print(f"Msg: {msg['id']} | Date: {headers.get('Date')} | From: {headers.get('From')} | Subj: {headers.get('Subject')}")
