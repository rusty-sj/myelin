"""Demo: 'Check my inbox for anything urgent', privacy-first.

1. A local model on your Mac reads each raw email (sample data only).
2. Private categories (bank, health, insurance, personal) never leave the Mac.
3. Everything else is reduced to a short, cleaned summary.
4. Only those summaries go to Sarvam's model, which decides what's urgent.
5. Real names are put back on your Mac, and a privacy receipt shows what was sent.

Usage: python guard_demo.py [examples/inbox.json]
"""
import json
import sys

import myelin_core as core
import privacy_guard as guard

DECIDE = (
    "You are Myelin. Given short, anonymised email summaries, decide which need the human today. "
    "Return ONLY JSON: {\"urgent\": [{\"id\": n, \"why\": short reason, \"suggested_action\": short}], "
    "\"can_wait\": [ids]}. Keep placeholders like [PERSON_1] exactly as written."
)


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "examples/inbox.json"
    emails = json.load(open(path))
    vault = guard.Vault()

    print("STEP 1-3  Local model on this Mac reads and cleans each email\n")
    guarded = [guard.guard_email(e, vault) for e in emails]
    to_send = [g for g in guarded if not g["kept_on_device"]]
    for g in guarded:
        if g["kept_on_device"]:
            print(f"  #{g['id']}  [{g['category']}]  kept on this Mac, never sent ({g.get('reason', '')})")
        else:
            print(f"  #{g['id']}  [{g['category']}]  will send: {g['summary']}")

    print("\nSTEP 4  Exactly what goes to Sarvam:\n")
    payload = [{k: g.get(k, "") for k in ("id", "category", "organization", "subject", "summary")} for g in to_send]
    print(json.dumps(payload, indent=2))

    sarvam = core.client()
    decision = core._extract_json(core._chat(sarvam, DECIDE, json.dumps(payload), 600))

    print("\nSTEP 5  Sarvam's decision, with real names restored on this Mac:\n")
    for u in decision.get("urgent", []):
        print(f"  URGENT #{u['id']}: {vault.reveal(u.get('why', ''))} -> {vault.reveal(u.get('suggested_action', ''))}")
    print(f"  Can wait: {decision.get('can_wait', [])}")

    print("\nPRIVACY RECEIPT")
    print(guard.receipt(guarded))


if __name__ == "__main__":
    main()
