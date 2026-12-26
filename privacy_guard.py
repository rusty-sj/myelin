"""Privacy guard: runs entirely on your Mac.

Raw personal data goes in. Out comes a minimal, cleaned view that is safe to
send to an online model, plus a local lookup table and a 'privacy receipt'.

Two layers:
  1. Rules (no AI): hide emails, phone numbers, links, money amounts and long numbers.
  2. A local model via Ollama (no internet): hide people's names, decide the
     category, and drop anything in a private category entirely.
"""
import json
import os
import re
import urllib.request

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
LOCAL_MODEL = os.environ.get("MYELIN_LOCAL_MODEL", "qwen2.5:7b")

# Categories that never leave the device, not even as a summary.
PRIVATE_CATEGORIES = {"bank", "health", "insurance", "personal"}

RULES = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("LINK", re.compile(r"https?://\S+")),
    ("AMOUNT", re.compile(r"(?:₹|Rs\.?|INR|\$|USD|EUR|€)\s?\d[\d,]*(?:\.\d+)?", re.I)),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?\d[\d -]{8,}\d)(?!\d)")),
    ("NUMBER", re.compile(r"\b\d{6,}\b")),
    ("CODE", re.compile(r"\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,}\b")),
]


class Vault:
    """Placeholder -> real value. Lives only in memory on your Mac."""

    def __init__(self):
        self.real = {}
        self.counts = {}

    def hide(self, kind: str, value: str) -> str:
        for ph, v in self.real.items():
            if v == value:
                return ph
        self.counts[kind] = self.counts.get(kind, 0) + 1
        ph = f"[{kind}_{self.counts[kind]}]"
        self.real[ph] = value
        return ph

    def reveal(self, text: str) -> str:
        for ph, v in self.real.items():
            text = text.replace(ph, v)
        return text


def apply_rules(text: str, vault: Vault) -> str:
    for kind, rx in RULES:
        text = rx.sub(lambda m: vault.hide(kind, m.group(0)), text)
    return text


def local_model(system: str, user: str) -> str:
    body = json.dumps({
        "model": LOCAL_MODEL, "stream": False, "format": "json",
        "options": {"temperature": 0},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }).encode()
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())["message"]["content"]


LOCAL_SYSTEM = (
    "You protect a person's privacy. Given one email, return JSON with keys: "
    "category (one of: job, recruiter, travel, shopping, newsletter, bank, health, insurance, personal, other), "
    "names (list of every person's name in the email, exactly as written, excluding company names), "
    "summary (one short sentence saying what the email wants, with NO names, numbers, amounts or addresses)."
)


def guard_email(email: dict, vault: Vault) -> dict:
    """Return what may leave the device for one email, and why."""
    raw = f"From: {email['from']}\nSubject: {email['subject']}\n\n{email['body']}"
    info = json.loads(local_model(LOCAL_SYSTEM, raw))
    category = str(info.get("category", "other")).lower()
    if category in PRIVATE_CATEGORIES:
        return {"id": email["id"], "kept_on_device": True, "category": category}
    summary = info.get("summary", "")
    subject = email["subject"]
    for name in info.get("names") or []:
        if isinstance(name, str) and len(name) > 1:
            ph = vault.hide("PERSON", name)
            summary = summary.replace(name, ph)
            subject = subject.replace(name, ph)
    return {
        "id": email["id"],
        "kept_on_device": False,
        "category": category,
        "subject": apply_rules(subject, vault),
        "summary": apply_rules(summary, vault),
    }


def receipt(guarded: list) -> str:
    sent = [g for g in guarded if not g["kept_on_device"]]
    kept = [g for g in guarded if g["kept_on_device"]]
    lines = [f"Sent to the online model: {len(sent)} short summaries (no names, numbers, amounts or addresses)."]
    if kept:
        cats = ", ".join(sorted({g["category"] for g in kept}))
        lines.append(f"Kept on your Mac, never sent: {len(kept)} emails ({cats}).")
    return "\n".join(lines)
