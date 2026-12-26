# Myelin

**Get your depth back.**

*Myelin is the coating on nerve fibers that thickens with deep, focused practice. Constant switching never builds it.*

## Why I built this

I was a Staff Software Engineer at Visa. This year, AI started writing the code, and I was left with everything around it: security patches every two weeks, release approvals, booking release slots, finding people to support each release. The work that needed my mind shrank. The work that didn't kept growing.

My focus changed too. Every time I waited on an AI answer, I glanced at another screen and lost the thread. I have always loved going deep into a problem until I truly understand it. Slowly that depth disappeared, and I started to feel shallow, like an impostor.

So I left Visa to get my depth back. But even outside work, the same pattern followed me: endless small tasks, too many open loops, and every one of them pulling at my attention.

Myelin is what I wish I had.

## The idea

Everything on your plate falls into two piles: **things that need your mind**, and **things that don't**.

Today they're all mixed together, so the second pile keeps interrupting the first. Myelin separates them. It takes care of the things that don't need you, and protects your time and focus for the things that do.

## How it works

1. **While you rest, it clears the second pile.** Research, tracking, drafting, follow-ups: the busywork that used to eat your day gets done in the background. Anything that needs your approval waits for you, ready to go.
2. **Each morning, it tells you only what needs you.** A short spoken plan with a few things worth your mind today. When there's a decision to make, it brings you the options and trade-offs. The thinking stays yours.
3. **During the day, it guards your focus.** You talk to it instead of opening another screen. When you step away and come back, it tells you where you left off, so you can go straight back into depth.

## Who it's for

Anyone who feels AI-era busywork and constant switching have made their work shallower. I'm the first user.

## How I'll know it works

- Less of my day goes to busywork.
- More of it goes to thinking, learning and creating.
- I have room again for the things that make me *me*.

## Built with Sarvam

- **Sarvam's language model** (`sarvam-105b-conversations`) plans the day and writes the brief.
- **Text-to-speech** (Bulbul) speaks the morning brief.
- **Speech-to-text** (Saaras) listens when you talk.

A small local model (via Ollama) acts as a privacy guard on your own computer, so the online model only sees what it needs.

## Try it

```
pip install sarvamai python-dotenv
echo "SARVAM_API_KEY=your_key" > .env
python brief.py examples/plan.md out/brief.mp3   # spoken morning brief
python app.py                                      # thread card app at http://localhost:8765
python guard_demo.py                               # privacy guard demo (needs Ollama + qwen2.5:7b)
python triage.py my_list.md                        # sort a long to-do list on your Mac
```

Your plans stay in your own private files. This repo holds only code and sample data.

## Progress

- **Day 1 (25 Dec):** a spoken morning brief from a plan file.
- **Day 1 (25 Dec):** the thread card. You talk, Myelin keeps a shared whiteboard (goal, where things stand, whose turn, next step, open questions, and whose idea was whose), replies by voice and hands the turn back with a question. "Park" before you step away; "Where was I?" brings you back.

- **Day 2 (26 Dec):** privacy guard. A local model on your own computer (Qwen 2.5 7B via Ollama) reads raw emails first. Bank, health and insurance mail never leaves the device. Everything else becomes a short summary with names, numbers, amounts and links hidden. Only that goes to Sarvam's model, which decides what's urgent. Real names are restored locally, and a privacy receipt shows exactly what was sent.
- **Day 2 (26 Dec):** triage and a new home screen. Give Myelin a long list; the local model sorts every item on your Mac into "needs you", "waiting on others", "Myelin can handle" and "notes", with plain rules overriding the model where the text is clear. The home screen shows one talk button, the few things that need you, what was handled, what's waiting (folded), and a privacy line. Saying "check my inbox" runs the privacy-guarded inbox check.

*Built for the Sarvam Year-End Hackathon.*
