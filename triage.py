"""Triage a long to-do list, then work on what Myelin can do alone.

  python triage.py LIST.md            # sort every item (local model only, nothing leaves the Mac)
  python triage.py LIST.md --work 5   # then do up to 5 'can do now' items in the background

Sorting runs on the local model. Work items are cleaned by the privacy guard
before Sarvam sees them. Results go to data/ (never committed):
  data/needs_you.md   the short list that needs a human
  data/triage.json    every item with its pile and reason
  data/work/*.md      what Myelin prepared on its own
"""
import argparse
import json
import os
import re
import time

import myelin_core as core
import privacy_guard as guard

DATA = core.DATA_DIR
BATCH = 8
PAUSE_S = float(os.environ.get("MYELIN_PAUSE", "4"))  # breathing room between batches, keeps the Mac cooler

# What Myelin's hands can do today. Anything else is 'not_yet' or 'needs_you'.
CAPABILITIES = (
    "draft: write a draft, checklist, outline, plan, questions or notes from what is known; "
    "summarize: condense information already in the list; "
    "scan_jobs: search public company job boards for roles"
)

SORT_SYSTEM = (
    "You sort a person's to-do list strictly. For each numbered item return one object with keys: "
    "n (the number), pile, confidence (high or low), why (under 12 words), "
    "action (only if pile is can_do: the concrete thing to produce). "
    "Piles: "
    "info = a goal, wish, fact, preference, research note, or something already decided or done. Not a task. "
    "waiting = the next step is someone else replying or something arriving. "
    "needs_you = needs the person to decide, call, attend, log in, pay, sign, write in their own words, or be present. "
    "not_yet = would need web browsing, sending messages, or access to accounts. "
    "can_do = ONLY if an assistant with these capabilities (" + CAPABILITIES + ") can produce something genuinely useful "
    "from the item's own text, such as a checklist, outline, or question list. Be strict: most items are NOT can_do. "
    "Examples: 'Applied 22 Dec. Waiting.' -> waiting. 'Next: say if you want it.' -> needs_you. "
    "'Attend meeting 31 Dec' -> needs_you. 'Staff only, no down-level' -> info. "
    "'Interview gaps: Bloom filter, LRU, top-K' -> can_do (action: practice question list). "
    "Return ONLY JSON: {\"items\": [ ... ]}."
)

SKIP_SECTIONS = ("big goals", "dropped or decided", "if you only read this")

WORK_SYSTEM = (
    "You are Myelin, a careful assistant. Prepare the task below so the person needs minimal effort. "
    "Use only the information given; never invent facts, names, dates or numbers. "
    "Keep placeholders like [PERSON_1] exactly as written. "
    "Output plain markdown under 200 words: a title line, what you prepared, and what still needs the person (if anything)."
)


def read_items(path: str) -> list:
    items, section = [], ""
    for line in open(path):
        line = line.rstrip()
        if line.startswith("#"):
            section = line.lstrip("# ").strip()
        elif re.match(r"^\s*[-*]\s+\S", line) or re.match(r"^\s*\d+\.\s+\S", line):
            text = re.sub(r"^\s*([-*]|\d+\.)\s+", "", line)
            if not any(k in section.lower() for k in SKIP_SECTIONS):
                items.append({"n": len(items) + 1, "section": section, "text": text})
    return items


def sort_items(items: list) -> list:
    out = []
    for i in range(0, len(items), BATCH):
        chunk = items[i:i + BATCH]
        listing = "\n".join(f"{it['n']}. [{it['section']}] {it['text']}" for it in chunk)
        try:
            res = json.loads(guard.local_model(SORT_SYSTEM, listing)).get("items", [])
        except Exception as e:
            res = []
            print(f"  batch {i // BATCH + 1}: local model error {e}")
        by_n = {r.get("n"): r for r in res if isinstance(r, dict)}
        for it in chunk:
            r = by_n.get(it["n"], {})
            pile = r.get("pile") if r.get("pile") in ("can_do", "waiting", "needs_you", "not_yet", "info") else "needs_you"
            if pile == "can_do" and r.get("confidence") != "high":
                pile = "needs_you"  # unsure -> ask the human rather than produce junk
            out.append({**it, "pile": pile, "why": r.get("why", ""), "action": r.get("action", "")})
        print(f"  sorted {min(i + BATCH, len(items))}/{len(items)}")
        time.sleep(PAUSE_S)
    return out


HUMAN_WORDS = re.compile(r"\b(submit|your own words|essays?|decide|say if|call|log ?in|sign|pay|attend|interview|referral|self-ratings?)\b", re.I)
WAITING_WORDS = re.compile(r"\b(waiting|await|follow-up sent|outcome not recorded|under review|no reply)\b", re.I)


def apply_rules_after(items: list) -> list:
    """Plain rules override the model where the text is unambiguous."""
    for it in items:
        if it["pile"] in ("can_do", "needs_you") and WAITING_WORDS.search(it["text"]) and not HUMAN_WORDS.search(it["text"]):
            it["pile"] = "waiting"
        elif it["pile"] == "can_do" and HUMAN_WORDS.search(it["text"]):
            it["pile"] = "needs_you"
    return items


def clean_for_cloud(text: str, vault: guard.Vault) -> str:
    """Hide names with the local model, then numbers/links/amounts with rules."""
    # Your own task list rarely contains other people's details; company names are kept.
    # Hide emails, links, amounts, phone numbers, long numbers and codes.
    return guard.apply_rules(text, vault)


def do_work(sorted_items: list, limit: int) -> list:
    os.makedirs(os.path.join(DATA, "work"), exist_ok=True)
    sarvam = core.client()
    done = []
    for it in [x for x in sorted_items if x["pile"] == "can_do"][:limit]:
        vault = guard.Vault()
        safe = clean_for_cloud(f"Task: {it['text']}\nWhat to produce: {it['action']}", vault)
        draft = vault.reveal(core._chat(sarvam, WORK_SYSTEM, safe, 700))
        path = os.path.join(DATA, "work", f"{it['n']:03d}.md")
        with open(path, "w") as f:
            f.write(draft + f"\n\n---\nSent to Sarvam (cleaned):\n{safe}\n")
        done.append({**it, "work_file": path})
        print(f"  worked on #{it['n']}: {it['text'][:60]}")
    return done


def write_report(sorted_items: list, done: list) -> str:
    piles = {p: [x for x in sorted_items if x["pile"] == p] for p in ("can_do", "waiting", "needs_you", "not_yet", "info")}
    lines = ["# Needs you", "",
             f"{len(sorted_items)} items sorted on this Mac. "
             f"Myelin can do {len(piles['can_do'])}, needs you for {len(piles['needs_you'])}, "
             f"waiting on others {len(piles['waiting'])}, can't do yet {len(piles['not_yet'])}, notes/goals {len(piles['info'])}.", ""]
    if done:
        lines += ["## Done in the background (review when you like)"]
        lines += [f"- #{d['n']} {d['text']}  →  {d['work_file']}" for d in done] + [""]
    lines += ["## Needs you"] + [f"- #{x['n']} {x['text']}  ({x['why']})" for x in piles["needs_you"]] + [""]
    lines += ["## Myelin can do (queued)"] + [f"- #{x['n']} {x['text']}  →  {x['action']}" for x in piles["can_do"]] + [""]
    lines += ["## Waiting on others"] + [f"- #{x['n']} {x['text']}" for x in piles["waiting"]] + [""]
    lines += ["## Not possible yet (needs hands we haven't built)"] + [f"- #{x['n']} {x['text']}  ({x['why']})" for x in piles["not_yet"]]
    path = os.path.join(DATA, "needs_you.md")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("list")
    ap.add_argument("--work", type=int, default=0, help="how many 'can do' items to work on")
    a = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    items = read_items(a.list)
    print(f"Sorting {len(items)} items on this Mac (local model, nothing leaves)...")
    sorted_items = apply_rules_after(sort_items(items))
    with open(os.path.join(DATA, "triage.json"), "w") as f:
        json.dump(sorted_items, f, indent=1)
    done = do_work(sorted_items, a.work) if a.work else []
    print("Report:", write_report(sorted_items, done))


if __name__ == "__main__":
    main()
