"""Myelin local app: python app.py, then open http://localhost:8765

Standard library server only. Your thread card is saved in data/ (never committed).
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import re
import threading
import time

import gmail_hands
import inbox

import home
import myelin_core as core

PORT = int(os.environ.get("MYELIN_PORT", "8765"))
STATIC = os.path.join(os.path.dirname(__file__), "static")
SARVAM = core.client()


JOB = {"state": "idle", "progress": "", "reply": "", "audio": ""}


LOCK = threading.Lock()


def run_inbox_job(quiet: bool = False):
    def progress(msg):
        if not quiet:
            JOB["progress"] = msg
    with LOCK:
        try:
            result = inbox.check(SARVAM, progress=progress)
            if not quiet:
                JOB.update(state="done", progress="", reply=result["spoken"], audio=core.speak(SARVAM, result["spoken"]))
        except Exception as e:
            print("inbox check failed:", e, flush=True)
            if not quiet:
                JOB.update(state="done", progress="", reply=f"I couldn't finish the inbox check: {str(e)[:150]}", audio="")


def background_checks():
    """Check the inbox quietly every 15 minutes so answers are ready when asked."""
    while True:
        if gmail_hands.connected() and not inbox.is_fresh() and JOB["state"] != "running":
            run_inbox_job(quiet=True)
        time.sleep(60)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(STATIC, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if self.path == "/api/card":
            return self._json(core.load_card())
        if self.path == "/api/home":
            return self._json(home.home())
        if self.path == "/api/job":
            out = dict(JOB)
            if JOB["state"] == "done":
                JOB.update(state="idle", reply="", audio="")
                out["home"] = home.home()
            return self._json(out)
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        try:
            card = core.load_card()
            if self.path == "/api/preview":  # live caption while you're still talking
                return self._json({"text": core.transcribe(SARVAM, self._body())})
            if self.path in ("/api/talk", "/api/type"):
                if self.path == "/api/talk":
                    said = core.transcribe(SARVAM, self._body())
                else:
                    said = json.loads(self._body()).get("text", "").strip()
                if not said:
                    return self._json({"error": "I didn't catch that. Try again?"}, 400)
                if core.route(SARVAM, said) == "check_inbox":
                    if inbox.is_fresh():
                        r = inbox.latest()
                        reply = f"As of {r['checked_label']}: " + r["spoken"]
                    else:
                        if JOB["state"] != "running":
                            JOB.update(state="running", progress="Starting…", reply="", audio="")
                            threading.Thread(target=run_inbox_job, daemon=True).start()
                        reply = "On it. Reading your inbox privately. The details will appear below."
                else:
                    card, reply = core.take_turn(SARVAM, card, said)
                reply_said = said
            elif self.path == "/api/done":
                home.mark_done(json.loads(self._body()).get("n"))
                return self._json(home.home())
            elif self.path == "/api/undone":
                home.mark_undone(json.loads(self._body()).get("n"))
                return self._json(home.home())
            elif self.path == "/api/park":
                note = json.loads(self._body()).get("text", "").strip()
                card = core.park(card, note)
                reply = "Parked. Go rest; I'll keep the thread."
            elif self.path == "/api/where":
                reply = core.where_was_i(SARVAM, card)
            elif self.path == "/api/reset":
                card, reply = json.loads(json.dumps(core.EMPTY_CARD)), "Fresh thread. What are we solving?"
            else:
                return self._send(404, b"not found", "text/plain")
            core.save_card(card)
            self._json({"card": card, "reply": reply, "said": locals().get("reply_said", ""),
                        "home": home.home(), "audio": core.speak(SARVAM, reply)})
        except Exception as e:  # keep the demo alive; show a readable error in the UI
            code = getattr(e, "status_code", "")
            body = getattr(e, "body", "") or str(e)
            print(f"ERROR {self.path} {code} {body}", flush=True)
            self._json({"error": f"Something went wrong ({code}): {str(body)[:200]}"}, 500)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Myelin running at http://localhost:{PORT}")
    threading.Thread(target=background_checks, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
