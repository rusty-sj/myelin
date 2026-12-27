"""Inbox check: detailed action items from your Gmail, with privacy kept on your Mac.

Speed:
  - Each email is read by the local model once, ever (cached in data/mail_cache.json).
  - Gmail promotions skip the model (rules only).
  - One local-model call per new email, plus one name check for everything outgoing.
  - The app runs this in the background every 15 minutes, so answers are ready when asked.

Detail:
  - The local model extracts what the email asks, the action and the deadline (dates kept).
  - Sarvam turns that into concrete items: what to do, by when, why.
  - Real names, senders, subjects and Gmail links are added back on your Mac only.
"""
import json
import os
import re
import time
from datetime import datetime

from email.utils import parsedate_to_datetime

import gmail_hands
import myelin_core as core
import privacy_guard as guard

DATA = os.environ.get("MYELIN_DATA", os.path.join(os.path.dirname(__file__), "data"))
CACHE_PATH = os.path.join(DATA, "mail_cache.json")
RESULT_PATH = os.path.join(DATA, "inbox.json")
DEMO_INBOX = os.path.join(os.path.dirname(__file__), "examples", "demo", "inbox.json")
FRESH_SECONDS = 15 * 60

READ_SYSTEM = guard.LOCAL_SYSTEM.split("organization:")[0] + (
    "organization: the company or institution the email is from or about (keep it; it is not private).\n"
    "names: every individual PERSON's name in the email, exactly as written (not companies).\n"
    "summary: two sentences on what the email says and what it asks for. Keep organization names, "
    "dates, deadlines and times. NO personal names, money amounts, phone numbers, links or account numbers.\n"
    "action_needed: true if the reader must do something (reply, complete, submit, pay, attend, decide, sign up).\n"
    "action: what the reader should do, in plain words, or empty.\n"
    "deadline: the date or time it is due, exactly as written, or empty."
)

DECIDE = (
    "You are Myelin, a calm assistant. Now is {now}. You get anonymised email notes: organization, subject, "
    "when it was received (e.g. '2 days ago'), summary, action and deadline. Tell the person what needs them.\n"
    "Rules: 'today' or 'in 1 hour' inside an email means the day it was received, not now. "
    "Past events and passed deadlines are NOT action items. Newsletters and promotions are never action items. "
    "Be concrete: name the organization and what exactly to do. Never invent facts. "
    "Keep placeholders like [PERSON_1] exactly as written.\n"
    "Return ONLY JSON: {{\"needs_you\": [{{\"id\": n, \"title\": \"short headline\", \"what_to_do\": \"one clear step\", "
    "\"by_when\": \"deadline or 'today' or ''\", \"why\": \"one short reason\"}}], "
    "\"fyi\": [{{\"id\": n, \"line\": \"under 12 words\"}}], "
    "\"spoken\": \"2-3 short sentences for speaking aloud: how many need you and the most important one\"}}. "
    "Every email id must appear in needs_you or fyi."
)


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, data):
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=1)


def _sender(raw: str) -> str:
    m = re.match(r'\s*"?([^"<]+?)"?\s*<', raw or "")
    return (m.group(1) if m else raw or "").strip()


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _received(e: dict):
    try:
        return parsedate_to_datetime(e.get("date", "")).astimezone()
    except Exception:
        return None


def _age(e: dict) -> str:
    r = _received(e)
    if not r:
        return ""
    days = (datetime.now().astimezone().date() - r.date()).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"


def _expired(by_when: str, e: dict) -> bool:
    """True if the deadline has clearly passed (checked in code, not trusted to the model)."""
    text = (by_when or "").lower()
    today = datetime.now().date()
    if "today" in text or "tonight" in text:
        r = _received(e)
        return bool(r and r.date() < today)
    m = re.search(r"(\d{1,2})\s*([a-z]{3})|([a-z]{3})[a-z]*\s*(\d{1,2})", text)
    if not m:
        return False
    day, mon = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
    if mon not in MONTHS:
        return False
    try:
        due = today.replace(month=MONTHS[mon], day=int(day))
    except ValueError:
        return False
    if (due - today).days > 180:  # e.g. "Dec 30" read in January
        due = due.replace(year=due.year - 1)
    return due < today


def _tidy(text: str) -> str:
    return re.sub(r"\[?PERSON_\d+\]?", "someone", text)


def _read_locally(e: dict) -> dict:
    """One local-model read per email (or rules only for promotions)."""
    text = f"{e['subject']} {e['body'][:800]}"
    if "CATEGORY_PROMOTIONS" in e.get("labels", []) and not guard.SENSITIVE_RULE.search(text):
        return {"category": "promotion", "sensitive": False, "organization": _sender(e["from"]),
                "names": [], "summary": e["subject"], "action_needed": False, "action": "", "deadline": ""}
    raw = f"From: {e['from']}\nDate: {e.get('date', '')}\nSubject: {e['subject']}\n\n{e['body']}"
    try:
        info = json.loads(guard.local_model(READ_SYSTEM, raw))
    except Exception:
        info = {"category": "other", "sensitive": True, "reason": "couldn't read it safely"}
    category = str(info.get("category", "other")).lower()
    info["category"] = category
    info["sensitive"] = bool(info.get("sensitive")) or category in guard.PRIVATE_CATEGORIES \
        or bool(guard.SENSITIVE_RULE.search(text))
    return info


def prepare(emails: list, cache: dict, progress=lambda m: None):
    """Decide what may leave the Mac: (outgoing cleaned notes, private emails kept here, local lookup, vault)."""
    vault = guard.Vault()
    outgoing, private, by_id = [], [], {}
    for e in emails:
        info = cache[e.get("gmail_id", f"demo{e['id']}")]
        link = f"https://mail.google.com/mail/#all/{e['thread_id']}" if e.get("thread_id") else ""
        local = {"id": e["id"], "from": _sender(e["from"]), "subject": e["subject"], "link": link}
        by_id[e["id"]] = local
        if info.get("sensitive"):
            private.append({**local, "reason": info.get("reason", "private")})
            continue
        org = str(info.get("organization") or "")
        note = {"id": e["id"], "organization": org, "received": _age(e),
                "subject": e["subject"], "summary": info.get("summary", ""),
                "action": info.get("action", "") if info.get("action_needed") else "",
                "deadline": info.get("deadline", "")}
        for name in sorted(info.get("names") or [], key=lambda n: -len(str(n))):
            if not isinstance(name, str) or len(name) < 2 or name.lower() in org.lower() or "PERSON_" in name:
                continue
            ph = vault.hide("PERSON", name)
            # hide the full name, then each part on its own ("Lenny's newsletter")
            for part in [name] + [w for w in name.split() if len(w) >= 3]:
                for k in ("subject", "summary", "action"):
                    note[k] = re.sub(rf"\b{re.escape(part)}\b", ph, note[k])
        for k in ("subject", "summary", "action"):
            note[k] = guard.apply_rules(note[k], vault)
        outgoing.append(note)

    # One last name check across everything that will leave the Mac.
    if outgoing:
        progress("Double-checking for names before anything leaves your Mac…")
        texts = [f"{n['subject']} || {n['summary']} || {n['action']}" for n in outgoing]
        scrubbed = guard._scrub_names(["\n".join(texts)], "", vault)[0].split("\n")
        if len(scrubbed) == len(outgoing):
            for n, line in zip(outgoing, scrubbed):
                parts = line.split(" || ")
                if len(parts) == 3:
                    n["subject"], n["summary"], n["action"] = parts
    return outgoing, private, by_id, vault


def check(sarvam=None, progress=lambda msg: None) -> dict:
    """Run a full check. Returns the saved result."""
    real = gmail_hands.connected()
    progress("Fetching your recent email…")
    emails = gmail_hands.recent_emails() if real else json.load(open(DEMO_INBOX))
    cache = _read(CACHE_PATH, {})
    new = [e for e in emails if e.get("gmail_id", f"demo{e['id']}") not in cache]
    for i, e in enumerate(new, 1):
        progress(f"Reading new email {i} of {len(new)} privately on your Mac…")
        cache[e.get("gmail_id", f"demo{e['id']}")] = _read_locally(e)
    _write(CACHE_PATH, cache)
    import tasks
    tasks.evidence_from_email(new)  # e.g. "Thanks for applying" ticks the task off
    prev = latest()
    if not new and prev and time.time() - prev.get("checked_at", 0) < 60 * 60:
        return prev  # nothing new: no need to ask Sarvam again

    outgoing, private, by_id, vault = prepare(emails, cache, progress)
    progress("Asking Sarvam what needs you (cleaned notes only)…")
    sarvam = sarvam or core.client()
    now = datetime.now().strftime("%a %d %b %Y, %H:%M")
    out = core._extract_json(core._chat(sarvam, DECIDE.format(now=now), json.dumps(outgoing), 1500)) if outgoing else {}

    emails_by_id = {e["id"]: e for e in emails}
    needs, fyi = [], []
    for item in out.get("needs_you", []):
        src = by_id.get(item.get("id"), {})
        entry = {k: _tidy(vault.reveal(str(item.get(k, "")))) for k in ("title", "what_to_do", "by_when", "why")} \
            | {"from": src.get("from", ""), "subject": src.get("subject", ""), "link": src.get("link", "")}
        if _expired(entry["by_when"], emails_by_id.get(item.get("id"), {})):
            fyi.append({"line": f"(passed) {entry['title']}", "from": entry["from"], "link": entry["link"]})
        else:
            needs.append(entry)
    for item in out.get("fyi", []):
        src = by_id.get(item.get("id"), {})
        fyi.append({"line": _tidy(vault.reveal(str(item.get("line", "")))), "from": src.get("from", ""), "link": src.get("link", "")})
    spoken = (f"{len(needs)} email{'s' if len(needs) != 1 else ''} need{'s' if len(needs) == 1 else ''} you. The first: {needs[0]['title']}." if needs else "") if any(
        x["line"].startswith("(passed)") for x in fyi) else _tidy(vault.reveal(out.get("spoken", ""))) or (
        f"{len(needs)} emails need you." if needs else "Nothing in your inbox needs you right now.")

    result = {"checked_at": time.time(), "checked_label": datetime.now().strftime("%H:%M"),
              "real": real, "needs_you": needs, "fyi": fyi, "private": private, "spoken": spoken,
              "sent": len(outgoing), "kept": len(private), "new": len(new)}
    _write(RESULT_PATH, result)
    import home
    ids = {e["id"]: e.get("gmail_id", f"demo{e['id']}") for e in emails}
    home.log_privacy([ids[n["id"]] for n in outgoing], [ids[p["id"]] for p in private])
    home.log_handled("Checked your inbox", f"{len(needs)} need you, {len(fyi)} FYI, {len(private)} kept private")
    return result


def latest() -> dict:
    return _read(RESULT_PATH, {})


def is_fresh() -> bool:
    return time.time() - latest().get("checked_at", 0) < FRESH_SECONDS
