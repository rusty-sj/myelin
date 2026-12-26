"""Data behind the home screen: what needs you, what was handled, what's waiting,
and a running privacy tally. Everything here reads and writes files in data/.
"""
import glob
import json
import os
from datetime import date

import myelin_core as core
import privacy_guard as guard

DATA = core.DATA_DIR
DONE_PATH = os.path.join(DATA, "done.json")
PRIVACY_PATH = os.path.join(DATA, "privacy_log.json")
HANDLED_PATH = os.path.join(DATA, "handled.json")
DEMO_INBOX = os.path.join(os.path.dirname(__file__), "examples", "inbox.json")


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(path, obj):
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=1)


def log_privacy(sent, kept) -> None:
    """Count each email once per day (lists of ids), however many times the inbox is re-checked."""
    today = date.today().isoformat()
    log = _read(PRIVACY_PATH, {})
    day = log.get(today, {"sent": 0, "kept": 0})
    if isinstance(sent, list):
        day["sent_ids"] = sorted(set(day.get("sent_ids", [])) | set(sent))
        day["kept_ids"] = sorted(set(day.get("kept_ids", [])) | set(kept))
        day["sent"], day["kept"] = len(day["sent_ids"]), len(day["kept_ids"])
    else:
        day["sent"] += sent
        day["kept"] += kept
    log[today] = day
    _write(PRIVACY_PATH, log)


def log_handled(text: str, detail: str = "", link: str = "") -> None:
    from datetime import datetime
    items = _read(HANDLED_PATH, [])
    items.append({"text": text, "detail": detail, "link": link, "on": date.today().isoformat(),
                  "at": datetime.now().strftime("%-I:%M %p")})
    _write(HANDLED_PATH, items[-50:])


def mark_undone(n: int) -> None:
    _write(DONE_PATH, sorted(set(_read(DONE_PATH, [])) - {int(n)}))


def mark_done(n: int) -> None:
    done = set(_read(DONE_PATH, []))
    done.add(int(n))
    _write(DONE_PATH, sorted(done))


def home() -> dict:
    triage = _read(os.path.join(DATA, "triage.json"), [])
    done = set(_read(DONE_PATH, []))
    open_items = [t for t in triage if t["n"] not in done]
    needs = [t for t in open_items if t["pile"] == "needs_you"]
    waiting = [t for t in open_items if t["pile"] == "waiting"]
    handled, seen = [], set()
    for h in reversed(_read(HANDLED_PATH, [])):  # newest first, one line per kind of task
        if h["text"] not in seen:
            seen.add(h["text"]); handled.append(h)
    handled = [h for h in handled if h.get("on") == date.today().isoformat()][:6]
    work = sorted(glob.glob(os.path.join(DATA, "work", "*.md")))

    privacy = _read(PRIVACY_PATH, {}).get(date.today().isoformat(), {"sent": 0, "kept": 0})
    card = core.load_card()
    return {
        "today": date.today().strftime("%a, %d %b"),
        "needs_you": [{"n": t["n"], "text": t["text"], "why": t.get("why", "")} for t in needs],
        "waiting": [{"n": t["n"], "text": t["text"]} for t in waiting],
        "handled": handled[:8],
        "privacy": privacy,
        "parked": card.get("parked", ""),
        "has_triage": bool(triage),
        "inbox": __import__("inbox").latest(),
    }


def check_inbox(sarvam, path: str = DEMO_INBOX, progress=lambda msg: None) -> dict:
    """Privacy-guarded inbox check. Uses your real Gmail once connected, else the demo inbox."""
    import gmail_hands
    real = gmail_hands.connected()
    progress("Fetching your recent email…")
    emails = gmail_hands.recent_emails() if real else json.load(open(path))
    vault = guard.Vault()
    guarded = []
    for i, e in enumerate(emails, 1):
        progress(f"Reading email {i} of {len(emails)} privately on your Mac…")
        guarded.append(guard.guard_email(e, vault))
    progress("Asking Sarvam what needs you (cleaned summaries only)…")
    to_send = [{k: g.get(k, "") for k in ("id", "category", "organization", "received", "subject", "summary")} for g in guarded if not g["kept_on_device"]]
    from datetime import datetime
    decide = (
        f"Now is {datetime.now().strftime('%a %d %b %Y, %H:%M')}. "
        "You are Myelin. Given short, anonymised email summaries with when each was received, decide which need the human today. "
        "Events or deadlines that have already passed are NOT urgent. Reminders to finish something still open can be. "
        "Return ONLY JSON: {\"urgent\": [{\"id\": n, \"say\": one short spoken sentence that names the organization}], \"can_wait\": [ids]}. "
        "Keep placeholders like [PERSON_1] exactly as written."
    )
    out = core._extract_json(core._chat(sarvam, decide, json.dumps(to_send), 500))
    urgent = [vault.reveal(u.get("say", "")) for u in out.get("urgent", [])]
    kept = sum(1 for g in guarded if g["kept_on_device"])
    log_privacy(len(to_send), kept)
    reply = (" ".join(urgent) if urgent else "Nothing urgent in your inbox.") + \
        f" {len(out.get('can_wait', []))} can wait. {kept} private emails stayed on your Mac."
    log_handled("Checked your inbox" + ("" if real else " (demo)"), f"{len(urgent)} urgent, {kept} kept private")
    return {"reply": reply, "sent": len(to_send), "kept": kept}
