"""Gmail 'hands': Myelin's own code reads your inbox, read-only, on your Mac.

Neither Sarvam nor the local model connects to Gmail. This file does, using
Google's official library. Your keys live in ~/.myelin (outside the repo):
  ~/.myelin/gmail_client.json   identifies Myelin to Google (you download it once)
  ~/.myelin/gmail_token.json    your permission, created when you click Allow

First run:  python gmail_hands.py   (opens a Google page; you click Allow)
"""
import base64
import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]  # read only: cannot send or delete
HOME = os.path.expanduser("~/.myelin")
CLIENT = os.path.join(HOME, "gmail_client.json")
TOKEN = os.path.join(HOME, "gmail_token.json")


def connected() -> bool:
    if os.environ.get("MYELIN_DEMO"):
        return False  # demo mode never touches a real inbox
    return os.path.exists(TOKEN)


def _creds(interactive: bool = False) -> Credentials:
    creds = Credentials.from_authorized_user_file(TOKEN, SCOPES) if os.path.exists(TOKEN) else None
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError("Gmail not connected yet. Run: python gmail_hands.py")
        flow = InstalledAppFlow.from_client_secrets_file(CLIENT, SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True)
    os.makedirs(HOME, exist_ok=True)
    with open(TOKEN, "w") as f:
        f.write(creds.to_json())
    os.chmod(TOKEN, 0o600)
    return creds


def _plain_body(payload: dict) -> str:
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", "ignore")
    for part in payload.get("parts", []) or []:
        text = _plain_body(part)
        if text:
            return text
    return ""


def recent_emails(query: str = "in:inbox newer_than:3d", limit: int = 25) -> list:
    """Return [{id, from, subject, body}] for recent inbox mail. Read-only."""
    svc = build("gmail", "v1", credentials=_creds(), cache_discovery=False)
    ids = svc.users().messages().list(userId="me", q=query, maxResults=limit).execute().get("messages", [])
    out = []
    for i, m in enumerate(ids, 1):
        msg = svc.users().messages().get(userId="me", id=m["id"], format="full").execute()
        headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
        body = _plain_body(msg["payload"]) or msg.get("snippet", "")
        out.append({"id": i, "gmail_id": m["id"], "thread_id": msg.get("threadId", ""),
                    "labels": msg.get("labelIds", []), "from": headers.get("from", ""),
                    "subject": headers.get("subject", ""), "date": headers.get("date", ""), "body": body[:2500]})
    return out


if __name__ == "__main__":
    if not os.path.exists(CLIENT):
        raise SystemExit(f"First save the file you downloaded from Google as {CLIENT}")
    _creds(interactive=True)
    print(f"Connected (read-only). Found {len(recent_emails(limit=5))} recent emails.")
