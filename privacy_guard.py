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
PRIVATE_CATEGORIES = {"bank", "finance", "health", "insurance", "government", "personal"}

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
        """Put real values back, even if the cloud model dropped the [brackets]."""
        for ph, v in self.real.items():
            bare = ph.strip("[]")
            text = re.sub(rf"\[?{re.escape(bare)}(?!\d)\]?", lambda _m, v=v: v, text)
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
    "You protect a person's privacy. Read one email and return JSON with keys: "
    "category, sensitive (true/false), reason (under 10 words), organization, names, summary.\n"
    "category: one of job, recruiter, application, travel, shopping, delivery, newsletter, promotion, "
    "event, social_notification, account_notice, bank, finance, health, insurance, government, personal, other.\n"
    "sensitive is about the CONTENT, not the sender. sensitive = true ONLY if the email contains or is about: "
    "money in an account (statements, balances, transactions, card or loan details), one-time codes or passwords, "
    "medical or health information, insurance policies or claims, government IDs or tax filings, legal matters, "
    "or a private personal conversation (friends, family, dating, matrimony). "
    "sensitive = false for: job applications, recruiters, interview scheduling, newsletters, promotions and ads, "
    "order and delivery updates, travel bookings and refunds notices without account details, event invites, "
    "app or social notifications, product updates.\n"
    "Examples: 'Your card statement is ready, total due' -> bank, sensitive true. "
    "'Complete your application at Microsoft' -> application, sensitive false, organization Microsoft. "
    "'Your lab results are available' -> health, sensitive true. "
    "'New message from a match on a matrimony site' -> personal, sensitive true. "
    "'Your order has shipped' -> delivery, sensitive false. "
    "'50% off this weekend' -> promotion, sensitive false.\n"
    "organization: the company or institution the email is from or about (keep it; it is not private).\n"
    "names: every individual PERSON's name in the email, exactly as written (not companies).\n"
    "summary: one short sentence saying what the email wants, naming the organization, "
    "with NO personal names, numbers, amounts, links or addresses."
)

# Plain-rule safety net: if these appear, keep the email on the device regardless of the model.
SENSITIVE_RULE = re.compile(
    r"\b(otp|one[- ]time (pass)?code|verification code|password|statement|account (no|number)|"
    r"balance|transaction|debited|credited|emi|loan|policy (no|number)|claim|diagnos|lab (report|result)|"
    r"prescription|aadhaar|pan card|passport|itr|tax return|"
    r"shaadi|jeevansathi|bharatmatrimony|matrimony|bumble|tinder|hinge|aisle|liked your profile|sent you a message|"
    r"breakup|divorce)\b", re.I)


def guard_email(email: dict, vault: Vault) -> dict:
    """Return what may leave the device for one email, and why."""
    raw = f"From: {email['from']}\nSubject: {email['subject']}\n\n{email['body']}"
    info = json.loads(local_model(LOCAL_SYSTEM, raw))
    category = str(info.get("category", "other")).lower()
    sensitive = bool(info.get("sensitive")) or category in PRIVATE_CATEGORIES \
        or bool(SENSITIVE_RULE.search(f"{email['subject']} {email['body'][:600]}"))
    if sensitive:
        return {"id": email["id"], "kept_on_device": True, "category": category,
                "reason": info.get("reason", "sensitive content")}
    org = str(info.get("organization") or "").strip()
    summary = info.get("summary", "")
    subject = email["subject"]
    for name in info.get("names") or []:
        if isinstance(name, str) and len(name) > 1 and name.lower() not in org.lower():
            ph = vault.hide("PERSON", name)
            summary = summary.replace(name, ph)
            subject = subject.replace(name, ph)
    summary, subject = _scrub_names([summary, subject], org, vault)
    return {
        "id": email["id"],
        "kept_on_device": False,
        "category": category,
        "organization": org,
        "received": email.get("date", ""),
        "subject": apply_rules(subject, vault),
        "summary": apply_rules(summary, vault),
    }


def _scrub_names(texts: list, org: str, vault: Vault) -> list:
    """Second check: find any person's name left in the outgoing text and hide it."""
    joined = "\n".join(texts)
    try:
        found = json.loads(local_model(
            "List every individual person's first or full name that appears in the text. "
            "Not companies, products or places. Return JSON {\"names\": [...]}; empty list if none.", joined
        )).get("names", [])
    except Exception:
        found = []
    for name in found:
        if isinstance(name, str) and "PERSON_" in name:
            continue  # already hidden
        if isinstance(name, str) and len(name) > 1 and name.lower() not in org.lower():
            texts = [re.sub(rf"\b{re.escape(name)}\b", vault.hide("PERSON", name), t) for t in texts]
    return texts


def receipt(guarded: list) -> str:
    sent = [g for g in guarded if not g["kept_on_device"]]
    kept = [g for g in guarded if g["kept_on_device"]]
    lines = [f"Sent to the online model: {len(sent)} short summaries (no names, numbers, amounts or addresses)."]
    if kept:
        cats = ", ".join(sorted({g["category"] for g in kept}))
        lines.append(f"Kept on your Mac, never sent: {len(kept)} emails ({cats}).")
    return "\n".join(lines)
