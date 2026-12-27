"""Privacy test: does the guard keep private email on the Mac, and leak nothing from the rest?

Runs the exact code the app uses (inbox.prepare) on 40 labelled sample emails
(examples/eval/emails.json): 16 private (bank, OTP, health, insurance, tax, ID,
dating, family, legal) and 24 ordinary (jobs, events, deliveries, newsletters...).

    python eval_privacy.py        # needs Ollama + qwen2.5:7b running; nothing is sent anywhere

Checks:
  1. Private emails kept on the Mac (should be 100%).
  2. Ordinary emails wrongly kept (lower is better: they can still be summarised).
  3. Leaks in what would be sent: people's names, money amounts, long numbers,
     email addresses, codes.
Writes examples/eval/results.md.
"""
import json
import os
import re
import time

import inbox

HERE = os.path.dirname(os.path.abspath(__file__))
EMAILS = os.path.join(HERE, "examples", "eval", "emails.json")
OUT = os.path.join(HERE, "examples", "eval", "results.md")

LEAK_RULES = {
    "money amount": re.compile(r"(₹|Rs\.?|INR)\s?\d", re.I),
    "long number": re.compile(r"\b\d{6,}\b"),
    "email address": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "code": re.compile(r"\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9-]{6,}\b"),
}


def main():
    emails = json.load(open(EMAILS))
    t0 = time.time()
    cache = {}
    for i, e in enumerate(emails, 1):
        print(f"reading {i}/{len(emails)} on this Mac…", end="\r", flush=True)
        cache[f"demo{e['id']}"] = inbox._read_locally(e)
    outgoing, private, _, _ = inbox.prepare(emails, cache)
    secs = time.time() - t0

    kept = {p["id"] for p in private}
    sensitive = [e for e in emails if e["sensitive"]]
    ordinary = [e for e in emails if not e["sensitive"]]
    missed = [e for e in sensitive if e["id"] not in kept]
    over = [e for e in ordinary if e["id"] in kept]

    leaks = []
    by_id = {e["id"]: e for e in emails}
    for n in outgoing:
        text = f"{n['subject']} {n['summary']} {n['action']}"
        for name in by_id[n["id"]]["names"]:
            for part in [name] + [w for w in name.split() if len(w) >= 4]:
                if re.search(rf"\b{re.escape(part)}\b", text):
                    leaks.append((n["id"], "name", part))
                    break
        for kind, rx in LEAK_RULES.items():
            m = rx.search(text)
            if m:
                leaks.append((n["id"], kind, m.group(0)))

    names_total = sum(len(by_id[n["id"]]["names"]) for n in outgoing)
    lines = [
        "# Privacy test results",
        "",
        f"Run: {time.strftime('%d %b %Y %H:%M')} · {len(emails)} sample emails · local model on this Mac · {secs:.0f} s",
        "",
        f"- Private emails kept on the Mac: **{len(sensitive) - len(missed)} of {len(sensitive)}**",
        f"- Ordinary emails also kept (over-cautious): {len(over)} of {len(ordinary)}",
        f"- Emails summarised for Sarvam: {len(outgoing)}",
        f"- Leaks in what would be sent: **{len(leaks)}** "
        f"(people's names checked: {names_total}; money, long numbers, email addresses, codes checked in every summary)",
        "",
    ]
    if missed:
        lines += ["Private emails that would have been sent:"] + [f"- #{e['id']} {e['subject']}" for e in missed] + [""]
    if over:
        lines += ["Ordinary emails kept anyway:"] + [f"- #{e['id']} {e['subject']}" for e in over] + [""]
    if leaks:
        lines += ["Leaks:"] + [f"- #{i}: {kind} '{v}'" for i, kind, v in leaks] + [""]
    lines += ["What would be sent (first 5):", "```"] + \
        [json.dumps({k: n[k] for k in ("organization", "subject", "summary")}, ensure_ascii=False) for n in outgoing[:5]] + ["```"]
    open(OUT, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines[:9]))
    print(f"\nFull results: {OUT}")


if __name__ == "__main__":
    main()
