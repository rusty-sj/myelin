"""Myelin morning brief: turn a plan file into a short spoken briefing.

Usage: python brief.py [plan.md] [out.mp3]
Uses Sarvam's fast LLM (sarvam-105b-conversations) to write the brief and Sarvam TTS to speak it.
"""
import base64
import os
import sys

from dotenv import load_dotenv
from sarvamai import SarvamAI

SYSTEM = (
    "You are Myelin, a calm chief of staff. AI does the chores; the human does the thinking. "
    "Write a spoken morning brief under 120 words, plain English, no lists or symbols. "
    "Order: one line on what was handled overnight; then at most three things that need "
    "the human's brain today, most urgent first; end with one short line that protects focus "
    "(e.g. one deep-work block, no switching). Never suggest doing the thinking for them."
)


def write_brief(client: SarvamAI, plan: str) -> str:
    r = client.chat.completions(
        model="sarvam-105b-conversations",
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": plan}],
        max_tokens=600,
    )
    return r.choices[0].message.content.strip()


def speak(client: SarvamAI, text: str, out_path: str) -> None:
    r = client.text_to_speech.convert(
        text=text[:2400], language_code="en-IN", model="bulbul:v3",
        speaker="priya", output_audio_codec="mp3", pace=1.25,
    )
    with open(out_path, "wb") as f:
        f.write(base64.b64decode("".join(r.audios)))


def main() -> None:
    load_dotenv()
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise SystemExit("Add SARVAM_API_KEY to .env")
    plan_path = sys.argv[1] if len(sys.argv) > 1 else "examples/plan.md"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "out/brief.mp3"
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    client = SarvamAI(api_subscription_key=key)
    text = write_brief(client, open(plan_path).read())
    print(text)
    speak(client, text, out_path)
    print(f"\nSaved audio: {out_path}")


if __name__ == "__main__":
    main()
