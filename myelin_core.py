"""Myelin core: the shared thread card, kept in sync by voice.

The card is the 'whiteboard' you and the AI both look at. You can look away;
when you come back, the card (and a spoken recap) puts you back in context.
"""
import base64
import json
import os
import re
from datetime import datetime

from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv()
DATA_DIR = os.environ.get("MYELIN_DATA", os.path.join(os.path.dirname(__file__), "data"))
CARD_PATH = os.path.join(DATA_DIR, "thread.json")
CHAT_MODEL = "sarvam-105b-conversations"

EMPTY_CARD = {
    "goal": "",
    "where_things_stand": "",
    "turn": "you",
    "next_step": "",
    "open_questions": [],
    "ideas": [],          # each: {"text": ..., "by": "you" | "ai" | "together"}
    "parked": "",         # what you said you'd check when you come back
    "log": [],            # each: {"at": iso time, "who": "you"|"ai", "text": ...}
    "updated_at": "",
}

CARD_RULES = (
    "You are Myelin, a thinking partner that protects the human's depth. "
    "You keep a shared 'thread card' so both of you stay on the same page, like a teammate's whiteboard. "
    "Rules: the human does the thinking; you never take over their ideas. "
    "Tag every idea with who it came from: 'you' if the human said it, 'ai' if you suggested it, "
    "'together' if you built on theirs. Prefer asking a sharp question over giving an answer. "
    "Keep every field short and plain. Never invent filler questions: only list an open question if it is genuinely unresolved and matters. If the human asks you to do something you cannot do yet, say plainly what you would need to do it (e.g. access to a service) and offer the closest thing you can do now."
)


def client() -> SarvamAI:
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise SystemExit("Add SARVAM_API_KEY to .env")
    return SarvamAI(api_subscription_key=key)


def load_card() -> dict:
    if os.path.exists(CARD_PATH):
        with open(CARD_PATH) as f:
            return {**EMPTY_CARD, **json.load(f)}
    return json.loads(json.dumps(EMPTY_CARD))


def save_card(card: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    card["updated_at"] = datetime.now().isoformat(timespec="seconds")
    with open(CARD_PATH, "w") as f:
        json.dump(card, f, indent=2)


def _log(card: dict, who: str, text: str) -> None:
    card["log"].append({"at": datetime.now().isoformat(timespec="seconds"), "who": who, "text": text})
    card["log"] = card["log"][-30:]


def _chat(c: SarvamAI, system: str, user: str, max_tokens: int = 900) -> str:
    import time
    for attempt in range(3):  # retry brief network hiccups
        try:
            r = c.chat.completions(
                model=CHAT_MODEL,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                max_tokens=max_tokens,
            )
            return (r.choices[0].message.content or "").strip()
        except Exception as e:
            if attempt == 2 or getattr(e, "status_code", None) in (400, 401, 403):
                raise
            time.sleep(2 * (attempt + 1))


def _extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in model reply")
    return json.loads(m.group(0))


# The language you last spoke or typed in. Myelin answers in it; research and drafts stay in English.
SPOKEN = {"bn-IN", "en-IN", "gu-IN", "hi-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}
LANG = {"code": "en-IN"}


def _set_lang(code: str) -> None:
    LANG["code"] = code if code in SPOKEN else "en-IN"


def transcribe(c: SarvamAI, audio: bytes, filename: str = "speech.webm") -> str:
    """Speech to text in any of 11 Indian languages; Saaras detects which one."""
    r = c.speech_to_text.transcribe(file=(filename, audio), model="saaras:v3", language_code="unknown")
    if (r.transcript or "").strip():
        _set_lang(r.language_code or "en-IN")
    return (r.transcript or "").strip()


def detect_typed(c: SarvamAI, text: str) -> None:
    """Typed text: English unless it's written in another script (or clearly another language)."""
    if not re.search(r"[^\x00-\x7F\u2018-\u201d\u2026\u20b9]", text):
        return _set_lang("en-IN")
    try:
        _set_lang(c.text.identify_language(input=text[:1000]).language_code or "en-IN")
    except Exception:
        pass


def to_english(c: SarvamAI, text: str) -> str:
    """What you said, in English, so tasks and research work the same in every language."""
    if LANG["code"] == "en-IN" or not text:
        return text
    try:
        if len(text) <= 900:  # Mayura keeps "I need to / want to", so tasks stay tasks
            return c.text.translate(input=text, source_language_code=LANG["code"], target_language_code="en-IN",
                                    model="mayura:v1", mode="formal").translated_text or text
        return c.text.translate(input=text[:1900], source_language_code=LANG["code"],
                                target_language_code="en-IN", model="sarvam-translate:v1").translated_text or text
    except Exception:
        return text


def localize(c: SarvamAI, text: str) -> str:
    """Myelin's reply, in the language you're speaking, in the friendly informal 'you' (Marathi तू, Hindi तुम)."""
    if LANG["code"] == "en-IN" or not text:
        return text
    name = {"mr-IN": "Marathi", "hi-IN": "Hindi", "bn-IN": "Bengali", "gu-IN": "Gujarati", "kn-IN": "Kannada",
            "ml-IN": "Malayalam", "od-IN": "Odia", "pa-IN": "Punjabi", "ta-IN": "Tamil", "te-IN": "Telugu"}[LANG["code"]]
    informal = {"mr-IN": " Use तू / तुला / तुझा / तुझं and matching verb forms (e.g. 'तू सांग', 'तुला हवं असेल तर'), "
                         "never तुम्ही or तुम्हाला.",
                "hi-IN": " Use तुम / तुम्हें / तुम्हारा, never आप."}.get(LANG["code"], "")
    try:
        out = _chat(c, f"Translate the assistant's message into natural, spoken {name}, the way a close friend talks: "
                       f"warm, simple, everyday words, informal second person.{informal} "
                       "The speaker (Myelin) is a woman: use feminine first-person forms (Marathi 'मी करते / करेन', Hindi 'मैं करूँगी'). "
                       "For the listener, avoid gendered verb forms: use imperatives or present tense ('तू म्हण', 'बोल दो'). "
                       "Keep names of people, companies, places, apps and times as they are; common English words people "
                       "actually say (email, inbox, slot, app) can stay in English. Keep the meaning exactly. "
                       "Output ONLY the translation.", text[:1900], 700)
        if out:
            return out
    except Exception:
        pass
    try:
        return c.text.translate(input=text[:1900], source_language_code="en-IN",
                                target_language_code=LANG["code"], model="sarvam-translate:v1").translated_text or text
    except Exception:
        return text


def speak(c: SarvamAI, text: str) -> str:
    """Return base64 MP3 of the text, in the current language."""
    r = c.text_to_speech.convert(
        text=text[:2400], language_code=LANG["code"], model="bulbul:v3",
        speaker="priya", output_audio_codec="mp3", pace=1.25 if LANG["code"] == "en-IN" else 1.1,
    )
    return "".join(r.audios)


def take_turn(c: SarvamAI, card: dict, said: str) -> tuple[dict, str]:
    """Human spoke. Update the card and reply briefly, handing the turn back."""
    _log(card, "you", said)
    view = {k: v for k, v in card.items() if k not in ("log",)}
    prompt = (
        f"Current thread card (JSON):\n{json.dumps(view)}\n\n"
        f"The human just said:\n\"{said}\"\n\n"
        "Return ONLY a JSON object with keys: goal, where_things_stand, next_step, "
        "open_questions (list of strings, max 3), new_ideas (list of {text, by}: ONLY ideas not already on the card; "
        "by='you' when the human said it, even if you rephrase it; 'ai' only for your own suggestions), "
        "reply (what you say back, spoken, under 40 words; ask a question only if you truly need their input or their thinking)."
        " Keep existing values unless the human changed them."
    )
    out = _extract_json(_chat(c, CARD_RULES, prompt))
    for k in ("goal", "where_things_stand", "next_step"):
        if out.get(k):
            card[k] = out[k]
    if isinstance(out.get("open_questions"), list):
        card["open_questions"] = out["open_questions"][:3]
    seen = {i["text"].strip().lower() for i in card["ideas"]}
    for idea in out.get("new_ideas") or []:
        if isinstance(idea, dict) and idea.get("text") and idea["text"].strip().lower() not in seen:
            seen.add(idea["text"].strip().lower())
            card["ideas"].append({"text": idea["text"], "by": idea.get("by", "you")})
    reply = out.get("reply") or "Got it. What's your next thought?"
    card["turn"] = "you"
    _log(card, "ai", reply)
    return card, reply


def park(card: dict, note: str) -> dict:
    card["parked"] = note
    _log(card, "you", f"Parked: {note}")
    return card


def where_was_i(c: SarvamAI, card: dict) -> str:
    view = {k: v for k, v in card.items() if k != "log"}
    recent = card["log"][-6:]
    prompt = (
        f"Thread card:\n{json.dumps(view)}\nRecent turns:\n{json.dumps(recent)}\n\n"
        "The human is coming back after a break. In under 60 spoken words: say what we're solving, "
        "where things stand, and what they parked (if anything). "
        "End with ONE question that gets their brain back in, not a summary."
    )
    text = _chat(c, CARD_RULES + " Reply in plain spoken English, no lists or symbols.", prompt, 400)
    _log(card, "ai", f"Recap: {text}")
    return text


TOOLS = [{
    "type": "function",
    "function": {
        "name": "check_inbox",
        "description": "Read the user's recent email (Gmail, inbox, mail) privately and tell them what needs action.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}]


def route(c: SarvamAI, said: str) -> str:
    """Let Sarvam's model decide whether the request needs a tool. Returns a tool name or ''."""
    mail = r"(g-?mail|inbox|e-?mails?|mails?)"
    if re.search(rf"\b(check|read|scan|look at|go through|anything (new )?in|what'?s in)\b.{{0,25}}\b{mail}\b", said, re.I) \
            or re.fullmatch(rf"\W*(my |the )?{mail}\W*", said, re.I):
        return "check_inbox"
    if len(said.split()) > 25:  # a brain dump of tasks, not a request to read email
        return ""
    try:
        r = c.chat.completions(
            model=CHAT_MODEL,
            messages=[{"role": "system", "content": "Decide if the user's request needs a tool. Call check_inbox ONLY if the "
                       "user asks you to check or read their email. A list of tasks they're putting off (even 'reply to X') "
                       "is NOT a request to check email: call no tool."},
                      {"role": "user", "content": said}],
            tools=TOOLS, max_tokens=200,
        )
        calls = getattr(r.choices[0].message, "tool_calls", None) or []
        return calls[0].function.name if calls else ""
    except Exception:
        return ""
