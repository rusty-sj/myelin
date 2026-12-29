"""Next up: one merged, ranked task list that Myelin walks you through.

Sources: your sorted master list (data/triage.json) + action items from your inbox.
Myelin merges duplicates, ranks by deadline then priority, offers one task at a time,
splits it into steps, does its own steps (drafts), and checks tasks off when it sees
proof in your email or when you say so.

Privacy: tasks that look private (money, health, tax, dating...) are never sent to
Sarvam. They are ranked and planned on this Mac only.
"""
import difflib
import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta

import myelin_core as core
import privacy_guard as guard

DATA = os.environ.get("MYELIN_DATA", os.path.join(os.path.dirname(__file__), "data"))
TASKS_PATH = os.path.join(DATA, "tasks.json")
WORK_DIR = os.path.join(DATA, "work")

_GOALS_DEFAULT = ("Goals, in order: 1) land a Staff-level job, fellowship or program, ideally abroad with visa "
         "sponsorship; 2) finish the Sarvam hackathon project (Myelin) by 29 Dec; 3) keep money and admin in order; "
         "4) make room for learning, reading, music, running and socialising.")
PRIVATE_RX = re.compile(r"\b(matrimon\w*|dating|match(es)?|therap\w*|doctor|health|insurance|tax|itr|pan|bank|"
                        r"loan|salary|epf|ppf|fd|demat|roth|401k|refund|chargeback|rent|medical)\b", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_RX = re.compile(r"\b(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|"
                     r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*(\d{1,2})\b", re.I)
DONE_PROOF = re.compile(r"(thank(s| you) for (applying|your application|submitting)|application (received|submitted)|"
                        r"we('ve| have) received your|submission (received|confirmed)|successfully submitted|"
                        r"your registration is confirmed)", re.I)


# ---------- storage ----------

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


def load() -> dict:
    return _read(TASKS_PATH, {"tasks": {}, "current": None, "built_at": ""})


def save(state: dict) -> None:
    _write(TASKS_PATH, state)


# ---------- helpers ----------

def _goals() -> str:
    try:
        text = open(os.path.join(DATA, "profile.md")).read()
        return text.split("## Myelin")[0][:800]
    except OSError:
        return _GOALS_DEFAULT


def _id(source: str, text: str) -> str:
    return hashlib.sha1(f"{source}:{text[:120]}".encode()).hexdigest()[:10]


DEADLINE_WORDS = re.compile(r"\b(by|due|closes?|closing|deadline|before|until|submit|apply|ends?)\b[^.;]{0,25}$", re.I)


def due_date(text: str, received: str = "", need_word: bool = False) -> str:
    """The deadline in the text, as YYYY-MM-DD, or ''. With need_word, a date only counts
    when a word like 'by', 'closes' or 'deadline' comes just before it (not '(21 Dec)' notes)."""
    t = (text or "").lower()
    today = date.today()
    if re.search(r"\b(today|tonight)\b", t):
        return received or today.isoformat()
    m = None
    for cand in DATE_RX.finditer(t):
        if not need_word or DEADLINE_WORDS.search(t[:cand.start()]):
            m = cand
            break
    if not m:
        return ""
    day, mon = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
    try:
        d = today.replace(month=MONTHS[mon[:3].lower()], day=int(day))
    except (ValueError, KeyError):
        return ""
    if (today - d).days > 180:
        d = d.replace(year=d.year + 1)
    elif (d - today).days > 180:
        d = d.replace(year=d.year - 1)
    return d.isoformat()


def _when(iso: str) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso)
    days = (d - date.today()).days
    if days < 0:
        return "overdue"
    return "today" if days == 0 else "tomorrow" if days == 1 else d.strftime("%a %d %b")


def _private(text: str) -> bool:
    """A task is private if it's about money, health, relationships or ID numbers (not just mentioning a passport)."""
    return bool(PRIVATE_RX.search(text) or re.search(r"\b\d{6,}\b|\b(otp|password|account (no|number))\b", text, re.I))


def _clean(text: str) -> str:
    return guard.apply_rules(text, guard.Vault())


def _title(text: str) -> str:
    first = re.split(r"(?<=[.!?])\s|\. Status:|\. Next:", text, maxsplit=1)[0]
    return first.strip(" .★")[:90]


# ---------- build the merged list ----------

STOP = {"sarvam", "application", "applications", "complete", "submit", "about", "their", "there", "which",
        "email", "tasks", "related", "hackathon", "update", "updates", "staff", "engineer", "fellowship"}


def _same_thing(a: dict, b: dict) -> bool:
    """Local sanity check before merging: the two tasks must share a distinctive word."""
    wa = set(re.findall(r"[a-z0-9]{4,}", f"{a['title']} {a['detail']}".lower())) - STOP
    wb = set(re.findall(r"[a-z0-9]{4,}", f"{b['title']} {b['detail']}".lower())) - STOP
    return len(wa & wb) >= 3


def rebuild(sarvam=None) -> dict:
    """Merge master list + inbox into one ranked list. Keeps your statuses."""
    import inbox
    state = load()
    old = state["tasks"]
    fresh = {}
    triage = _read(os.path.join(DATA, "triage.json"), [])
    old_done = set(_read(os.path.join(DATA, "done.json"), []))
    for t in triage:
        if t["pile"] not in ("needs_you", "can_do"):
            continue
        tid = _id("list", t["text"])
        fresh[tid] = {"id": tid, "source": "your list", "title": _title(t["text"]), "detail": t["text"],
                      "why": t.get("why", ""), "due": due_date(t["text"], need_word=True), "link": "",
                      "myelin_can_help": t["pile"] == "can_do", "private": _private(t["text"]),
                      "status": "done" if t["n"] in old_done else "open"}
    for n in inbox.latest().get("needs_you", []):
        if n.get("subject", "").startswith("Compass:"):  # your own daily digest repeats the list
            continue
        tid = _id("mail", n["title"] + n.get("subject", ""))
        text = f"{n['title']}. {n['what_to_do']}"
        fresh[tid] = {"id": tid, "source": f"email from {n.get('from', '')}", "title": n["title"],
                      "detail": f"{n['what_to_do']} ({n.get('why', '')})", "why": n.get("why", ""),
                      "due": due_date(n.get("by_when", "")), "link": n.get("link", ""),
                      "myelin_can_help": False, "private": _private(text), "status": "open"}
    for tid, t in fresh.items():  # keep what you or Myelin already decided
        if tid in old:
            for k in ("status", "snooze_until", "steps", "priority", "merged_into", "done_note", "done_at"):
                if k in old[tid]:
                    t[k] = old[tid][k]
    for tid, t in old.items():  # keep finished tasks as history, and anything you told Myelin yourself
        if tid not in fresh and (t.get("status") == "done" or t.get("source") == "you said"):
            fresh[tid] = t

    # One Sarvam call: merge duplicates and set priority (private tasks never sent).
    shareable = [t for t in fresh.values() if t["status"] == "open" and not t["private"] and "priority" not in t]
    if shareable:
        sarvam = sarvam or core.client()
        system = (_goals() + " You get the person's open tasks. Find tasks that are the same thing (duplicates), "
                  "and give each task a priority: 1 = directly moves goal 1 or 2 or has a near deadline, "
                  "2 = useful, 3 = can wait. Return ONLY JSON: {\"duplicates\": [[id, id, ...]], \"priority\": {id: 1|2|3}}.")
        items = [{"id": t["id"], "task": _clean(t["detail"])[:220], "due": t["due"]} for t in shareable]
        out = {}
        for i in range(0, len(items), 25):  # in batches, so long lists don't get cut off
            try:
                part = core._extract_json(core._chat(sarvam, system, json.dumps(items[i:i + 25]), 1500))
            except Exception as e:
                print("ranking batch failed:", e, flush=True)
                continue
            out.setdefault("priority", {}).update(part.get("priority") or {})
            out.setdefault("duplicates", []).extend(part.get("duplicates") or [])
        for tid, p in (out.get("priority") or {}).items():
            if tid in fresh:
                fresh[tid]["priority"] = int(p) if str(p) in "123" else 2
        for group in out.get("duplicates") or []:
            group = [g for g in group if g in fresh]
            if len(group) < 2:
                continue
            keep = sorted(group, key=lambda g: (not fresh[g]["link"], fresh[g]["due"] or "9999"))[0]
            for g in group:
                if g != keep and _same_thing(fresh[g], fresh[keep]):
                    fresh[g]["merged_into"] = keep
                    fresh[keep]["due"] = min(filter(None, [fresh[keep]["due"], fresh[g]["due"]]), default="")
                    fresh[keep]["link"] = fresh[keep]["link"] or fresh[g]["link"]
                    fresh[keep].setdefault("also", []).append(fresh[g]["source"])
    # Private tasks are merged on this Mac only, by shared words.
    priv = [t for t in fresh.values() if t["private"] and t["status"] == "open" and not t.get("merged_into")]
    for i, a in enumerate(priv):
        for b in priv[i + 1:]:
            if not a.get("merged_into") and not b.get("merged_into") and _same_thing(a, b):
                b["merged_into"] = a["id"]
                a["due"] = min(filter(None, [a["due"], b["due"]]), default="")
    state["tasks"] = fresh
    state["built_at"] = datetime.now().isoformat(timespec="minutes")
    save(state)
    return state


def ranked(state: dict) -> list:
    now = datetime.now().isoformat(timespec="minutes")
    open_tasks = [t for t in state["tasks"].values()
                  if t["status"] == "open" and not t.get("merged_into")
                  and (t.get("snooze_until") or "") <= now]

    week = (date.today() + timedelta(days=7)).isoformat()
    month = (date.today() + timedelta(days=30)).isoformat()

    def key(t):  # deadlines this week first, then this month, then the rest by priority
        due = t["due"] or "9999-12-31"
        if t.get("decision") and due > week:
            return (0, due, t.get("priority", 2))  # groundwork done: just a quick decision left
        if due <= week:
            return (0, due, t.get("priority", 2))
        if due <= month:
            return (1, t.get("priority", 2), due)
        return (2, t.get("priority", 2), due)
    return sorted(open_tasks, key=key)


# ---------- the guided loop ----------

def _steps(sarvam, t: dict) -> list:
    import research
    can_search = research.available() and not t["private"]
    system = ("Split this task into 2-5 concrete steps to finish it. Use AT MOST 2 'myelin' steps "
              "(e.g. one research step, then one step that writes the result up); don't repeat work. For each step say who does it: "
              "'myelin' ONLY for writing text (a draft answer, a message, notes or a checklist) from what is already known"
              + (", or for web research (looking up public facts, deadlines, requirements, people, companies); "
                 "start research steps with the word 'Research'. " if can_search else ". ") +
              "Myelin cannot record audio or video, take screenshots, log in, fill forms, upload or submit. "
              "'you' for anything needing a login, a website, a submit, a call, a payment, a decision or "
              "personal facts. Never invent facts. Return ONLY JSON: {\"steps\": [{\"text\": \"...\", \"who\": \"you|myelin\"}]}.")
    user = f"About the person:\n{_profile(t['detail'])}\n\nTask: {t['detail']}\nDue: {t['due'] or 'none'}"
    try:
        if t["private"]:
            out = json.loads(guard.local_model(system, user))  # private: planned on this Mac only
        else:
            out = core._extract_json(core._chat(sarvam, system, _clean(user), 700))
        steps = [{"text": s["text"], "who": s.get("who", "you"), "done": False}
                 for s in out.get("steps", []) if s.get("text")]
    except Exception:
        steps = []
    return steps or [{"text": "Do it, then say 'done'", "who": "you", "done": False}]


def _profile(task_text: str = "") -> str:
    """Only the part of your profile that fits the task: career facts for job tasks, Myelin facts for product tasks."""
    try:
        text = open(os.path.join(DATA, "profile.md")).read()
    except OSError:
        return ""
    head, _, myelin = text.partition("## Myelin")
    product = re.search(r"myelin|hackathon|sarvam|product|design|logo|screen|checkpoint", task_text, re.I)
    job = re.search(r"job|role|apply|application|fellowship|resume|cv|interview|company|recruit|visa|abroad", task_text, re.I)
    parts = []
    if job or not product:
        parts.append(head)
    if product:
        parts.append("## Myelin" + myelin)
    return "\n".join(parts)


URL_RX = re.compile(r"\b(?:https?://)?((?:[a-z0-9-]+\.)+(?:com|so|ai|io|org|dev|app|co|net|eu)/[^\s)\]]+)", re.I)


def _known_pages(text: str) -> str:
    """Read pages the task names directly (forms, repos) before searching the web."""
    import research
    blocks = []
    for i, u in enumerate(dict.fromkeys(m.group(1).rstrip(".,;") for m in URL_RX.finditer(text))):
        page = research.read_page("https://" + u, 5000)
        if page:
            blocks.append(f"[0.{i + 1}] https://{u}\n{page}")
    return "\n\n".join(blocks[:3])


def _check_links(text: str, allowed: str) -> str:
    """Remove any cited link that wasn't actually in the sources (no made-up sources)."""
    def fix(m):
        url = m.group(0).rstrip(".,;)")
        core_url = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
        return m.group(0) if core_url and core_url in allowed else "(unverified source removed)"
    return re.sub(r"https?://[^\s)\]]+", fix, text)


def _do_myelin_steps(sarvam, t: dict, progress=lambda m: None) -> None:
    os.makedirs(WORK_DIR, exist_ok=True)
    for i, s in enumerate(t["steps"]):
        if s["who"] != "myelin" or s["done"]:
            continue
        progress(f"Myelin is working on: {s['text']}")
        system = ("Do this step for the person. Use the facts given (about the person, the task, earlier steps and sources) "
                  "and fill in as much as you can from them, finished and ready to use. Only where a fact is truly not given, "
                  "leave a clear [fill in: ...] gap. Never invent facts. Be concise and practical. Plain text or simple markdown. "
                  "Use the person's background only where the task needs it (their name, city, dates). Never mention their job, "
                  "goals, workload or feelings in a message to someone else: write what a sensible adult would actually send. "
                  "Stay on the task's exact places and people: drop facts about other regions, festivals or customs. "
                  "No preamble like 'Here is the completed task'. A message to a landlord, company or official is short and factual: "
                  "state the point and the ask, with no personal circumstances. "
                  f"Today is {date.today():%d %b %Y}: any event the person mentions is the next one after today, never a past year.")
        import research
        sources = ""
        if not t["private"] and research.available() and re.match(r"\s*(research|look up|find|check|search)", s["text"], re.I):
            progress(f"Searching the web: {s['text'][:60]}…")
            try:
                qs = core._extract_json(core._chat(
                    sarvam, "Write 1 to 5 short web search queries (under 10 words each), ONE PER separate thing "
                            "to look up (e.g. one per conference or company), including the year if relevant. "
                            "Disambiguate names using the person's field (software engineering, AI, data): e.g. "
                            "'Current London' is Confluent's data streaming conference, so search 'Confluent Current London 2027 call for papers'. "
                            f"Today is {date.today():%d %b %Y}. An event, festival or deadline the person mentions is the NEXT one after today "
                            f"(e.g. a mid-January festival is in {date.today().year + (1 if date.today().month >= 2 else 0)}). "
                            f"Return ONLY JSON: {{\"queries\": [\"...\"]}}.",
                    _clean(f"Context: {_profile(t['detail'] + ' ' + s['text'])[:900]}\nTask: {t['detail']}. Step: {s['text']}"), 200)).get("queries", [])[:5 if t.get("asked") else 3]
                blocks = []
                for qi, q in enumerate(qs):
                    progress(f"Searching the web: {q}")
                    blocks.append(f"### Results for: {q}\n" + research.gather(q).replace("\n[", f"\n[{qi + 1}."))
                known = _known_pages(f"{t['detail']} {s['text']} {_profile(t['detail'] + ' ' + s['text'])}")
                if known:
                    blocks.insert(0, "### Pages you named (read directly)\n" + known)
                sources = "\n\n".join(blocks)
                system += (" Use ONLY the numbered web sources given. After every fact put its source link. "
                           "Mark a fact (confirmed) if two different sites agree, otherwise (one source). "
                           f"Today is {date.today():%d %b %Y}. Schedules, prices and dates from past years are NOT current: say they need re-checking. "
                           "If a booking window or deadline has already passed, say so plainly and give the option still open. "
                           "Skip any source about a different place or route than the task names. "
                           "End with 'Not confirmed:' listing what you could not verify. Prefer official sites and the newest dates. "
                           "Be specific and concrete: name real products, what each actually shows on screen, and give "
                           "clear recommendations with reasons. No generic advice or buzzwords.")
            except Exception as e:
                sources = f"(web search failed: {e})"
        notes = "; ".join(t.get("notes", []))
        earlier = ""
        for prev in t["steps"][:i]:
            if prev.get("output"):
                try:
                    earlier += open(os.path.join(WORK_DIR, prev["output"])).read()[:4000] + "\n"
                except OSError:
                    pass
        user = f"About the person:\n{_profile(t['detail'] + ' ' + s['text'])}\n\nTask: {t['detail']}\nTheir notes: {notes or 'none'}\nStep: {s['text']}"
        try:
            text = guard.local_model("Return JSON {\"text\": \"...\"}. " + system, user) if t["private"] \
                else core._chat(sarvam, system, _clean(user)
                                + (f"\n\nWhat Myelin already found in earlier steps (keep its links):\n{earlier}" if earlier else "")
                                + (f"\n\nWeb sources:\n{sources}" if sources else ""), 1800)
            if t["private"]:
                text = json.loads(text).get("text", "")
        except Exception as e:  # retry: with fewer web results if Sarvam's content filter objected
            text = ""
            for trimmed in (sources[:len(sources) // 3], ""):
                try:
                    text = core._chat(sarvam, system, _clean(user) + (f"\n\nWeb sources:\n{trimmed}" if trimmed else
                                      "\n\n(Web results could not be used for this step.)"), 1800) \
                        if not t["private"] else json.loads(guard.local_model("Return JSON {\"text\": \"...\"}. " + system, user)).get("text", "")
                    break
                except Exception:
                    continue
            if not text:
                print("step failed:", str(e)[-200:], flush=True)
                text = "(Myelin couldn't finish this step. It will try again later.)"

        if not t["private"]:
            text = _check_links(text, sources + earlier + _profile(t["detail"]))
        path = os.path.join(WORK_DIR, f"{t['id']}_{i + 1}.md")
        with open(path, "w") as f:
            f.write(f"# {t['title']}\n\n## {s['text']}\n\n{text}\n")
        s.update(done=True, output=os.path.basename(path))


def _decision(sarvam, t: dict) -> str:
    """One line: the small decision or action left for the person, after Myelin's groundwork."""
    done = ""
    for x in t.get("steps", []):
        if x.get("output"):
            try:
                done += open(os.path.join(WORK_DIR, x["output"])).read()[:2500] + "\n"
            except OSError:
                pass
    yours = "; ".join(x["text"] for x in t.get("steps", []) if x["who"] == "you")
    system = ("Myelin did the groundwork for a task the person kept putting off. In ONE sentence under 25 words, "
              "say the small decision or action now left for them, concrete and specific (names, options, dates "
              "from the groundwork). Only use dates that appear in the task or groundwork; never invent a date. "
              "Keep each fact's meaning exactly (e.g. the time slots open is not an appointment time). "
              "Talk to the person as 'you', never by name. Start with a verb. Don't include phone numbers or email addresses: name the place or person instead. Return JSON {\"decision\": \"...\"}.")
    user = f"Task: {t['detail']}\nGroundwork:\n{done or 'none'}\nTheir remaining steps: {yours}"
    try:
        if t["private"]:
            d = json.loads(guard.local_model(system, user)).get("decision", "")
        else:
            d = core._extract_json(core._chat(sarvam, system, _clean(user), 200)).get("decision", "")
    except Exception:
        return ""
    known = f"{t['detail']} {done}".lower()
    for m in list(DATE_RX.finditer(d)):  # a date Myelin can't back up is removed, never shown
        if m.group(0).lower() not in known:
            d = re.sub(r"\s*\b(by|before|on|until)?\s*" + re.escape(m.group(0)) + r"(st|nd|rd|th)?(,? \d{4})?", "", d)
    # hidden contact details never reach the screen as [EMAIL_1] / [PHONE_3]
    d = re.sub(r"\s*\b(?:e-?mail|call|phone|ring|text|whatsapp)?\s*\[(?:EMAIL|PHONE|URL|LINK)_\d+\]", "", d, flags=re.I)
    d = re.sub(r"(?:\s+(?:or|and))+\s+(?=to\b|\.|,|$)", " ", d)
    return re.sub(r"\s{2,}", " ", d).strip()


def groundwork(sarvam, tid: str, progress=lambda m: None) -> None:
    """Do everything Myelin can for one task, then name the decision left for you."""
    state = load()
    t = state["tasks"].get(tid)
    if not t or t["status"] != "open":
        return
    progress(f"Working on: {t['title']}")
    if not t.get("steps"):
        t["steps"] = _steps(sarvam, t)
        save(state)
    _do_myelin_steps(sarvam, t, progress)
    t["decision"] = _decision(sarvam, t)
    t["groundwork_done"] = True
    save(state)
    import home
    made = sum(1 for x in t["steps"] if x.get("output"))
    first = next((x["output"] for x in reversed(t["steps"]) if x.get("output")), "")
    home.log_handled(f"Groundwork done: {t['title']}", t["decision"] or f"{made} drafts ready",
                     f"/api/work/{first}" if first else "")


def next_up(state: dict) -> dict:
    order = ranked(state)
    cur = state["tasks"].get(state.get("current") or "")
    if not cur or cur["status"] != "open":
        cur = order[0] if order else None
    after = [t for t in order if not cur or t["id"] != cur["id"]][:2]
    return {"task": cur, "after": [{"title": t["title"], "due": _when(t["due"])} for t in after],
            "all": [{"title": t["title"], "due": _when(t["due"]), "source": t["source"]} for t in order],
            "open_count": len(order), "due_label": _when(cur["due"]) if cur else "",
            "coming_back": [{"title": t["title"], "at": datetime.fromisoformat(t["snooze_until"]).strftime("%-I:%M %p")}
                            for t in state["tasks"].values()
                            if t["status"] == "open" and "T" in (t.get("snooze_until") or "")
                            and t["snooze_until"] > datetime.now().isoformat(timespec="minutes")],
            "done_today": sum(1 for t in state["tasks"].values()
                              if t["status"] == "done" and (t.get("done_at") or "").startswith(date.today().isoformat()))}


def propose_line(n: dict) -> str:
    t = n["task"]
    if not t:
        return "Nothing is waiting on you. Go read, run or play music."
    due = f", due {n['due_label']}" if n["due_label"] else ""
    why = f" {t['why'].rstrip('.')}." if t.get("why") else ""
    return f"Next up: {t['title']}{due}.{why} Want to take it now?"


def accept(sarvam, progress=lambda m: None) -> str:
    state = load()
    n = next_up(state)
    t = n["task"]
    if not t:
        return propose_line(n)
    state["current"] = t["id"]
    if not t.get("steps"):
        progress("Planning the steps…")
        t["steps"] = _steps(sarvam, t)
    _do_myelin_steps(sarvam, t, progress)
    save(state)
    mine = [s for s in t["steps"] if s["who"] == "myelin"]
    yours = [s for s in t["steps"] if s["who"] == "you" and not s["done"]]
    said = f"I've done {len(mine)} step{'s' if len(mine) != 1 else ''} and left the draft below. " if mine else ""
    return said + (f"Your first step: {yours[0]['text'].rstrip('.')}. Tell me when it's done." if yours else "Say 'done' when it's finished.")


def _parse_when(said: str) -> datetime:
    """'in 2 hours', 'in 30 minutes', 'at 10 pm', 'at 9:30' -> a time today; default: 2 hours from now."""
    now = datetime.now()
    m = re.search(r"in (\d+|an|a|half an) (hours?|minutes?|mins?)", said, re.I)
    if m:
        n = {"an": 1, "a": 1, "half an": 0.5}.get(m.group(1).lower(), None) or float(m.group(1))
        return now + (timedelta(hours=n) if m.group(2).lower().startswith("hour") else timedelta(minutes=n))
    m = re.search(r"at (\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", said, re.I)
    if m:
        h, mins = int(m.group(1)), int(m.group(2) or 0)
        ampm = (m.group(3) or "").lower()
        if ampm.startswith("p") and h < 12:
            h += 12
        elif not ampm and h < 8:
            h += 12  # "at 9" in the evening is more likely than 9 AM
        return now.replace(hour=h % 24, minute=mins, second=0, microsecond=0)
    return now + timedelta(hours=2)


def later_today(said: str = "") -> str:
    """Put the current task aside for a while today, and bring it back before its deadline."""
    state = load()
    n = next_up(state)
    t = n["task"]
    if not t:
        return "Nothing is waiting. What would you like to work on?"
    when = _parse_when(said)
    if t["due"] == date.today().isoformat():
        latest = datetime.now().replace(hour=22, minute=30, second=0, microsecond=0)
        when = min(when, latest)  # leave time before a midnight deadline
    state["tasks"][t["id"]]["snooze_until"] = when.isoformat(timespec="minutes")
    state["current"] = None
    save(state)
    return (f"Sure. I'll bring back {t['title']} at {when.strftime('%-I:%M %p')}. "
            "What would you like to work on?")


def later() -> str:
    state = load()
    n = next_up(state)
    if n["task"]:
        state["tasks"][n["task"]["id"]]["snooze_until"] = (date.today() + timedelta(days=1)).isoformat()
        state["current"] = None
        save(state)
    return "Okay, I'll bring it back tomorrow. " + propose_line(next_up(load()))


def step_done() -> str:
    """You finished a step: tick it, or finish the task if it was the last one."""
    state = load()
    t = next_up(state)["task"]
    if not t:
        return propose_line(next_up(state))
    pending = [s for s in t.get("steps", []) if not s["done"]]
    if len(pending) > 1:
        pending[0]["done"] = True
        save(state)
        return f"Ticked. Next step: {pending[1]['text'].rstrip('.')}."
    return finish(t["id"], "you said done")


def finish(tid: str, note: str) -> str:
    state = load()
    t = state["tasks"].get(tid)
    if not t:
        return "I couldn't find that task."
    t.update(status="done", done_note=note, done_at=datetime.now().isoformat(timespec="minutes"))
    for s in t.get("steps", []):
        s["done"] = True
    state["current"] = None
    save(state)
    import home
    home.log_handled(f"Checked off: {t['title']}", note)
    return f"Checked off: {t['title']}. " + propose_line(next_up(load()))


def find(words: str):
    """Match spoken words to an open task, on this Mac."""
    state = load()
    best, score = None, 0.0
    for t in ranked(state):
        s = difflib.SequenceMatcher(None, words.lower(), t["title"].lower()).ratio()
        overlap = len(set(re.findall(r"\w{4,}", words.lower())) & set(re.findall(r"\w{4,}", t["detail"].lower())))
        s += 0.15 * overlap
        if s > score:
            best, score = t, s
    return best if score >= 0.45 else None


def evidence_from_email(emails: list) -> list:
    """Tick off tasks when a confirmation email arrives (e.g. 'Thanks for applying')."""
    ticked = []
    state = load()
    for e in emails:
        text = f"{e.get('subject', '')} {e.get('body', '')[:600]}"
        if not DONE_PROOF.search(text):
            continue
        sender = re.sub(r"<.*?>|\"", "", e.get("from", "")).lower()
        generic = {"thank", "thanks", "your", "application", "applying", "noreply", "careers", "jobs", "team", "engineer",
                   "engineering", "role", "roles", "product", "software", "senior", "staff", "position", "talent",
                   "hiring", "recruiting", "with", "from", "next", "step", "about"}
        org = set(re.findall(r"[a-z]{4,}", sender.split("@")[-1].split(".")[0] + " " + sender)) - generic
        for t in ranked(state):
            if t.get("source") == "you said" and not re.search(r"\b(apply|applied|application|submit|register)", t["detail"], re.I):
                continue  # only tick off tasks that are about applying/submitting somewhere
            if org & set(re.findall(r"[a-z]{4,}", t["detail"].lower())):
                ticked.append(finish(t["id"], f"proof: '{e.get('subject', '')[:60]}'"))
                state = load()
                break
    return ticked


# ---------- breaks: you step away, Myelin works ----------

def _minutes(text: str) -> int:
    m = re.search(r"(\d+(?:\.\d+)?|an|a|one|two|three|half an)\s*(hours?|hrs?|minutes?|mins?)", text or "", re.I)
    if not m:
        return 60
    words = {"an": 1, "a": 1, "one": 1, "two": 2, "three": 3, "half an": 0.5}
    n = words.get(m.group(1).lower()) or float(m.group(1))
    return int(n * 60 if m.group(2).lower().startswith("h") else n)


def add_request(title: str, detail: str) -> str:
    """Something you asked Myelin to do: it goes first in the queue."""
    state = load()
    tid = _id("asked", title + datetime.now().isoformat(timespec="minutes"))
    state["tasks"][tid] = {"id": tid, "source": "you said", "title": title[:90], "detail": detail or title,
                           "why": "", "due": due_date(detail or title, need_word=True), "link": "",
                           "myelin_can_help": True, "private": _private(detail or title), "status": "open",
                           "priority": 1, "asked": True}
    save(state)
    return tid


def start_working(ids: list) -> None:
    """Brain dump without a break: Myelin starts on the new tasks right away."""
    state = load()
    away = state.get("away")
    if away and away.get("status") == "working":
        away["plan"] += [i for i in ids if i not in away["plan"]]
    else:
        state["away"] = {"mode": "working", "since": datetime.now().isoformat(timespec="minutes"),
                         "until": datetime.now().isoformat(timespec="minutes"), "plan": ids, "done": [], "status": "working"}
    save(state)


def plan_break(minutes: int, asked: list = None) -> dict:
    """Decide what Myelin will do while you're away: what you asked first, then only work it can really do."""
    state = load()
    order = ranked(state)
    work = [state["tasks"][i] for i in (asked or []) if i in state["tasks"]]
    if len(work) < 2:  # only fill spare time with tasks Myelin can actually move forward
        work += [t for t in order if t.get("myelin_can_help") and not t["private"] and t not in work][:2 - len(work)]
    until = datetime.now() + timedelta(minutes=minutes)
    for t in order:  # tasks due today come back the moment you're back
        if t["due"] == date.today().isoformat():
            state["tasks"][t["id"]]["snooze_until"] = ""
    state["away"] = {"mode": "break", "since": datetime.now().isoformat(timespec="minutes"),
                     "until": until.isoformat(timespec="minutes"),
                     "plan": [t["id"] for t in work], "done": [], "status": "working"}
    save(state)
    return {"until": until, "work": work}


def break_line(p: dict) -> str:
    titles = [t["title"] for t in p["work"]]
    todo = ("; ".join(titles[:-1]) + "; and " + titles[-1]) if len(titles) > 1 else (titles[0] if titles else "")
    if not todo:
        return (f"Enjoy your break. The groundwork is ready for when you're back. Until {p['until'].strftime('%-I:%M %p')} "
                "I'll keep an eye on your inbox. Nothing gets submitted or sent without you.")
    return (f"Enjoy your break. Until {p['until'].strftime('%-I:%M %p')} I'll work on: {todo}. "
            "I'll also keep an eye on your inbox. Nothing gets submitted or sent without you.")


def work_during_break(sarvam, progress=lambda m: None) -> None:
    while True:
        state = load()
        away = state.get("away") or {}
        todo = [i for i in away.get("plan", []) if i not in away.get("done", [])]
        if not todo:
            break
        tid = todo[0]
        t = state["tasks"].get(tid)
        if not t or t["status"] != "open" or t.get("groundwork_done"):
            state["away"]["done"].append(tid)
            save(state)
            continue
        try:
            groundwork(sarvam, tid, progress)
        except Exception as e:
            print("groundwork failed:", tid, e, flush=True)
        state = load()
        state["away"]["done"].append(tid)
        save(state)
    state = load()
    if state.get("away"):
        state["away"]["status"] = "finished"
        save(state)


def welcome_back() -> str:
    """Read out what happened while you were away, then what needs you."""
    import inbox
    state = load()
    away = state.pop("away", None) or {}
    save(state)
    parts = []
    prepared = [state["tasks"][i] for i in away.get("done", []) if i in state["tasks"]]
    if prepared:
        parts.append(f"While you were away I did the groundwork for {len(prepared)} thing{'s' if len(prepared) != 1 else ''}.")
        decisions = [t for t in prepared if t.get("decision")]
        if decisions:
            parts.append(f"{len(decisions)} need a quick decision from you. First: {decisions[0]['decision'].rstrip('.')}.")
    ib = inbox.latest()
    if ib.get("checked_label"):
        n_need = len(ib.get("needs_you", []))
        parts.append(f"In your inbox, {n_need} email{'s' if n_need != 1 else ''} need{'s' if n_need == 1 else ''} you, "
                     f"and {ib.get('kept', 0)} private one{'s' if ib.get('kept', 0) != 1 else ''} stayed on your Mac.")
    n = next_up(load())
    if n["task"] and not prepared:
        due = f", due {n['due_label']}" if n["due_label"] else ""
        parts.append(f"First up: {n['task']['title']}{due}. Shall we start?")
    return " ".join(parts) or "Welcome back. Nothing new while you were away."


# ---------- understanding what you say ----------

INTERPRET = (
    "You help a person work through their tasks. You get the CURRENT task (with its steps), the next few tasks, "
    "and what the person just said, in their own words. Work out what they want. Return ONLY JSON:\n"
    "{\"action\": one of "
    "\"start\" (begin the current task), "
    "\"step_done\" (they finished the current step), "
    "\"task_done\" (a task is finished; set \"task\" to which one, by its number), "
    "\"later\" (set the current task aside; set \"when\" to their words like 'in 2 hours', 'at 10 pm', 'tomorrow', or '' ), "
    "\"drop\" (they don't want to do a task at all; set \"task\" by number), "
    "\"switch\" (they want to work on another listed task now; set \"task\" by number), "
    "\"away\" (they are taking a break or stepping away; set \"when\" to how long, e.g. '2 hours'; and set "
    "\"requests\" to EVERY piece of work they ask you to do meanwhile, each as {\"title\": short, \"detail\": full instructions in their words}), "
    "\"bye\" (they are just saying goodbye or thanks; nothing to do), "
    "\"add\" (they list one or more things they need to do or keep putting off, without leaving; set \"requests\" "
    "to each one as {\"title\": short, \"detail\": full in their words}), "
    "\"back\" (they are back from a break), "
    "\"other_work\" (they want to do something not in the list first, e.g. keep building; set \"when\" if they said), "
    "\"note\" (they're giving information about the current task, e.g. 'I already recorded it'), "
    "\"question\" (anything else: answer it), "
    "\"reply\": one or two short, warm sentences to say back, "
    "\"task\": number or null, \"when\": string}.\n"
    "Never invent facts. If they mention a deadline, respect it. "
    "Any 'I need to / I have to / I want to / I keep putting off <something>' that is NOT already in the tasks list "
    "is \"add\", even one thing, even while other tasks are in progress: never ask how to help with it, just add it. "
    "\"other_work\" is only for work they will do themselves that you can't help with."
)


def _brief(t: dict) -> str:
    return "a private task" if t["private"] else _clean(t["title"])


def interpret(sarvam, said: str) -> str:
    """Understand free speech about tasks and act on it. Returns what to say back."""
    state = load()
    n = next_up(state)
    cur = n["task"]
    now_iso = datetime.now().isoformat(timespec="minutes")
    aside = [t for t in state["tasks"].values() if t["status"] == "open" and not t.get("merged_into")
             and (t.get("snooze_until") or "") > now_iso]
    others = [t for t in ranked(state) if not cur or t["id"] != cur["id"]][:6]
    numbered = {}
    if cur:
        numbered[1] = cur
    for t in aside + others:
        numbered[len(numbered) + 1] = t

    def view(i, t):
        return {"number": i, "task": _brief(t),
                "details": "" if t["private"] else _clean(t["detail"])[:300],
                "due": _when(t["due"]), "set_aside": t in aside,
                "steps": [{"text": "a step" if t["private"] else x["text"], "done": x["done"]} for x in t.get("steps", [])]}
    ctx = {"current_task_number": 1 if cur else None,
           "tasks": [view(i, t) for i, t in numbered.items()],
           "now": datetime.now().strftime("%a %d %b, %-I:%M %p")}
    out = core._extract_json(core._chat(sarvam, INTERPRET + " Task numbers refer to the 'tasks' list; "
                                        "always set \"task\" to the number of the task they mean (the current one is 1).",
                                        json.dumps({"context": ctx, "they_said": said}), 700))
    target = numbered.get(out.get("task")) if isinstance(out.get("task"), int) else None
    action, reply, when = out.get("action", "question"), out.get("reply", ""), out.get("when") or ""
    target = numbered.get(out.get("task")) if isinstance(out.get("task"), int) else None

    if action == "start":
        return "ACCEPT"
    if action == "bye":
        away = state.get("away")
        if away and away.get("status") == "working":
            return f"Enjoy! I'm on it until {datetime.fromisoformat(away['until']).strftime('%-I:%M %p')}."
        return reply or "Bye for now."
    if action == "add" and out.get("requests"):
        ids = [add_request(r.get("title", ""), r.get("detail", "")) for r in out["requests"] if r.get("title")]
        return "ADD:" + ",".join(ids)
    if action == "away":
        away = state.get("away")
        if away and away.get("status") == "working" and not out.get("requests") and away.get("until", "") > now_iso:
            return f"You're all set. I'm on it until {datetime.fromisoformat(away['until']).strftime('%-I:%M %p')}."
        ids = [add_request(r.get("title", ""), r.get("detail", "")) for r in (out.get("requests") or []) if r.get("title")]
        return "AWAY:" + str(_minutes(when or said)) + ":" + ",".join(ids)
    if action == "back":
        return welcome_back()
    if action == "step_done":
        return step_done()
    if action == "task_done":
        return finish((target or cur)["id"], "you said it's done") if (target or cur) else reply
    if action == "later":
        if "tomorrow" in when.lower() and n["due_label"] != "today":
            return later()
        return later_today(when or said)
    if action == "other_work":
        if cur and cur["status"] == "open":
            msg = later_today(when or said)  # "Sure. I'll bring back X at 9:30 PM. What would you like..."
            back = msg.split(". ")[1] if msg.count(". ") >= 2 else ""
            return f"Sounds good, let's keep working. {back}." if back else "Sounds good, let's keep working."
        return reply or "Sure. What are we working on?"
    if action == "drop":
        if not target:
            return "Which task should I drop?"
        t = state["tasks"][target["id"]]
        t.update(status="dropped", done_at=datetime.now().isoformat(timespec="minutes"))
        state["current"] = None
        save(state)
        return f"Dropped: {t['title']}. " + propose_line(next_up(load()))
    if action == "switch" and target:
        state["current"] = target["id"]
        state["tasks"][target["id"]]["snooze_until"] = ""
        save(state)
        return f"Switching to {target['title']}. Want to start it now?"
    if action == "note" and (target or cur):
        state["tasks"][(target or cur)["id"]].setdefault("notes", []).append(said)
        save(state)
    return reply or "Okay."


# ---------- voice ----------


YES = re.compile(r"^\s*(yes|yeah|yep|sure|ok(ay)?|let'?s (do|go|start)|go ahead|start|take it)\b", re.I)
LATER_TODAY = re.compile(r"(more work|something else|other (stuff|things|work)|before (the|that|this|we)|"
                         r"\bfirst\b|in a bit|later today|in (\d+|an|a|half an) (hours?|minutes?|mins?)|\bat \d)", re.I)
LATER = re.compile(r"\b(later|not now|tomorrow|skip|snooze)\b", re.I)
DONE = re.compile(r"\b(done|finished|did it|completed|submitted|sent it)\b", re.I)
NEXT = re.compile(r"\b(what'?s next|what next|next task|what should i do|what now)\b", re.I)


def handle(sarvam, said: str):
    """Instant shortcuts for very short replies; anything else is understood by Sarvam in interpret()."""
    words = len(said.split())
    if re.search(r"\b(i'?m|i am) back\b|^\s*back\b", said, re.I) and words <= 6:
        return welcome_back()
    if words > 4:
        return None
    if NEXT.search(said):
        return propose_line(next_up(load()))
    if YES.search(said):
        return "ACCEPT"  # app runs accept() in the background
    if LATER_TODAY.search(said) and not YES.match(said):
        return later_today(said)
    if LATER.search(said):
        if next_up(load())["due_label"] == "today":
            return later_today(said)  # never push a task due today to tomorrow
        return later()
    if DONE.search(said):
        n = next_up(load())
        other = find(re.sub(DONE, "", said))
        if other and (not n["task"] or other["id"] != n["task"]["id"]) and len(said.split()) > 3:
            return finish(other["id"], "you said it's done")
        return step_done()
    return None
