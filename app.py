"""Myelin local app: python app.py, then open http://localhost:8765

Standard library server only. Your thread card is saved in data/ (never committed).
"""
import json
import os
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
if "--demo" in sys.argv:  # sample person + sample inbox, reset fresh every run (safe to record)
    demo_dir = os.path.join(HERE, "data_demo")
    shutil.rmtree(demo_dir, ignore_errors=True)
    os.makedirs(demo_dir)
    shutil.copy(os.path.join(HERE, "examples", "demo", "profile.md"), demo_dir)
    os.environ["MYELIN_DATA"] = demo_dir
    os.environ["MYELIN_DEMO"] = "1"

import re
import threading
import time
from datetime import datetime

import gmail_hands
import inbox

import home
import tasks
import myelin_core as core

PORT = int(os.environ.get("MYELIN_PORT", "8765"))
STATIC = os.path.join(os.path.dirname(__file__), "static")
SARVAM = core.client()


JOB = {"state": "idle", "progress": "", "reply": "", "audio": ""}
CHAT_PATH = os.path.join(os.environ.get("MYELIN_DATA", os.path.join(HERE, "data")), "chat.json")


def chat_log(who: str, text: str) -> None:
    """Keep the conversation on screen (last 40 lines, on this Mac)."""
    try:
        with open(CHAT_PATH) as f:
            items = json.load(f)
    except (OSError, ValueError):
        items = []
    items.append({"who": who, "text": text, "at": time.strftime("%H:%M")})
    with open(CHAT_PATH, "w") as f:
        json.dump(items[-40:], f)


LOCK = threading.Lock()


def run_inbox_job(quiet: bool = False):
    def progress(msg):
        if not quiet:
            JOB["progress"] = msg
    with LOCK:
        try:
            result = inbox.check(SARVAM, progress=progress)
            tasks.rebuild(SARVAM)
            if not quiet:
                spoken = core.localize(SARVAM, inbox_line(result))
                chat_log("myelin", spoken)
                JOB.update(state="done", progress="", reply=spoken, audio=core.speak(SARVAM, spoken))
        except Exception as e:
            print("inbox check failed:", e, flush=True)
            if not quiet:
                JOB.update(state="done", progress="", reply=f"I couldn't finish the inbox check: {str(e)[:150]}", audio="")


def inbox_line(r: dict) -> str:
    """Full sentences (they translate well): what needs you, what stayed private, and the offer to do the groundwork."""
    needs, kept = r.get("needs_you", []), r.get("kept", 0)
    when = datetime.fromtimestamp(r.get("checked_at", time.time())).strftime("%-I:%M %p")
    if not needs:
        line = f"I checked your inbox at {when}. Nothing needs you right now."
    else:
        titles = "; ".join(n["title"] for n in needs[:3])
        line = (f"I checked your inbox at {when}. {len(needs)} email{'s need' if len(needs) != 1 else ' needs'} you: {titles}. "
                "Say \"let's do it\" and I'll prepare the reply. I'll ask your permission before anything is sent.")
    if kept:
        line += f" {kept} private email{'s' if kept != 1 else ''} stayed on this Mac."
    return line


def _locked(fn):
    with LOCK:
        try:
            fn()
        except Exception as e:
            print("background work failed:", e, flush=True)


def run_job(fn, label="Working…"):
    """Run slow work in the background; the page polls /api/job for progress and the answer."""
    if JOB["state"] == "running":
        return False
    JOB.update(state="running", progress=label, reply="", audio="")

    def work():
        with LOCK:
            try:
                reply = fn(lambda m: JOB.__setitem__("progress", m))
            except Exception as e:
                print("job failed:", e, flush=True)
                reply = f"Something went wrong: {str(e)[:150]}"
            reply = core.localize(SARVAM, reply)
            chat_log("myelin", reply)
            JOB.update(state="done", progress="", reply=reply, audio=core.speak(SARVAM, reply))
    threading.Thread(target=work, daemon=True).start()
    return True


def background_checks():
    """Check the inbox quietly every 15 minutes so answers are ready when asked."""
    while True:
        if (gmail_hands.connected() or os.environ.get("MYELIN_DEMO")) and not inbox.is_fresh() and JOB["state"] != "running":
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
        if self.path == "/logo.svg":
            with open(os.path.join(STATIC, "logo.svg"), "rb") as f:
                return self._send(200, f.read(), "image/svg+xml")
        if self.path == "/api/chat":
            try:
                with open(CHAT_PATH) as f:
                    return self._json(json.load(f))
            except (OSError, ValueError):
                return self._json([])
        if self.path == "/api/home":
            return self._json(home.home())
        if self.path == "/api/next":
            st = tasks.load()
            n = tasks.next_up(st)
            away = st.get("away")
            if away and away.get("mode") == "working" and away.get("status") == "finished":
                away = None
            if away:
                away = away | {"until_label": tasks.datetime.fromisoformat(away["until"]).strftime("%-I:%M %p"),
                               "plan_titles": [st["tasks"][i]["title"] for i in away["plan"] if i in st["tasks"]],
                               "done_titles": [st["tasks"][i]["title"] for i in away["done"] if i in st["tasks"]]}
            return self._json(n | {"line": tasks.propose_line(n), "away": away})
        if self.path.startswith("/api/work/"):
            name = os.path.basename(self.path[len("/api/work/"):])
            path = os.path.join(tasks.WORK_DIR, name)
            if name.endswith(".md") and os.path.exists(path):
                with open(path, "rb") as f:
                    return self._send(200, f.read(), "text/plain; charset=utf-8")
            return self._send(404, b"not found", "text/plain")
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
            if self.path == "/api/say":  # speak a line (e.g. a task coming back)
                return self._json({"audio": core.speak(SARVAM, core.localize(SARVAM, json.loads(self._body()).get("text", "")[:400]))})
            if self.path == "/api/preview":  # live caption while you're still talking
                return self._json({"text": core.transcribe(SARVAM, self._body())})
            if self.path in ("/api/talk", "/api/type"):
                if self.path == "/api/talk":
                    said = core.transcribe(SARVAM, self._body())
                else:
                    said = json.loads(self._body()).get("text", "").strip()
                if not said:
                    return self._json({"error": "I didn't catch that. Try again?"}, 400)
                if self.path == "/api/type":
                    core.detect_typed(SARVAM, said)
                shown, said = said, core.to_english(SARVAM, said)  # you see your words; Myelin works in English
                task_reply = tasks.handle(SARVAM, said)
                if task_reply == "ACCEPT":
                    run_job(lambda p: tasks.accept(SARVAM, p), "Starting the task…")
                    reply = "Let's do it. Give me a moment to set it up."
                elif task_reply:
                    reply = task_reply
                elif core.route(SARVAM, said) == "check_inbox":
                    if inbox.is_fresh():
                        r = inbox.latest()
                        reply = inbox_line(r)
                    else:
                        if JOB["state"] != "running":
                            JOB.update(state="running", progress="Starting…", reply="", audio="")
                            threading.Thread(target=run_inbox_job, daemon=True).start()
                        reply = "On it. Reading your inbox privately. The details will appear below."
                else:
                    reply = tasks.interpret(SARVAM, said)
                    if reply.startswith("ADD:"):
                        ids = [x for x in reply[4:].split(",") if x]
                        tasks.start_working(ids)
                        threading.Thread(target=lambda: _locked(lambda: tasks.work_during_break(SARVAM)), daemon=True).start()
                        titles = [tasks.load()["tasks"][i]["title"] for i in ids]
                        reply = (f"Got it, {len(ids)} thing{'s' if len(ids) != 1 else ''}: " + "; ".join(titles) +
                                 ". I'm starting the groundwork now. You'll only need to make the final calls.")
                    if reply.startswith("AWAY:"):
                        _, mins, asked = reply.split(":", 2)
                        plan = tasks.plan_break(int(mins), [x for x in asked.split(",") if x])
                        reply = tasks.break_line(plan)
                        threading.Thread(target=lambda: _locked(lambda: tasks.work_during_break(SARVAM)), daemon=True).start()
                    if reply == "ACCEPT":
                        run_job(lambda p: tasks.accept(SARVAM, p), "Starting the task…")
                        reply = "Let's do it. Give me a moment to set it up."
                reply_said = shown
            elif self.path == "/api/task":
                action = json.loads(self._body()).get("action")
                if action == "accept":
                    run_job(lambda p: tasks.accept(SARVAM, p), "Starting the task…")
                    reply = "Let's do it. Give me a moment to set it up."
                elif action == "later":
                    reply = tasks.later()
                elif action == "later_today":
                    reply = tasks.later_today()
                elif action == "done":
                    reply = tasks.step_done()
                else:
                    reply = tasks.propose_line(tasks.next_up(tasks.load()))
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
            if locals().get("reply_said"):
                chat_log("you", reply_said)
            elif self.path == "/api/task":
                chat_log("you", {"accept": "Let's do it", "later": "Not now", "later_today": "Not now",
                                 "done": "Done with this step"}.get(action, action))
            reply = core.localize(SARVAM, reply)
            chat_log("myelin", reply)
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
    print(f"Myelin running at http://localhost:{PORT}" + ("  (DEMO MODE: sample data)" if os.environ.get("MYELIN_DEMO") else ""))
    if not os.path.exists(tasks.TASKS_PATH):
        tasks.rebuild(SARVAM)
    threading.Thread(target=background_checks, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
