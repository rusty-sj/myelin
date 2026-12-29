# Myelin

**Get your depth back.**

*Myelin is the coating on nerve fibers that thickens with deep, focused practice. Constant switching never builds it.*

Myelin is a voice-first agent for the personal tasks you keep putting off. Tell it everything on your mind in one go. While you rest or focus, it does the groundwork: the research, the drafts, the deadlines. When you're back, each task has shrunk to a small decision. Your private data stays on your own computer.

*Built for the Sarvam Year-End Hackathon, "Stop Procrastinating" track.*

## Why I built this

I was a Staff Software Engineer at Visa. This year, AI started writing the code, and I was left with everything around it: security patches every two weeks, release approvals, booking release slots, finding people to support each release. The work that needed my mind shrank. The work that didn't kept growing.

My focus changed too. Every time I waited on an AI answer, I glanced at another screen and lost the thread. I have always loved going deep into a problem until I truly understand it. Slowly that depth disappeared, and I started to feel shallow, like an impostor.

So I left Visa to get my depth back. But even outside work, the same pattern followed me: endless small tasks, too many open loops, and every one of them pulling at my attention.

Myelin is what I wish I had.

## Who it's for

Busy professionals whose personal to-do list grows faster than they can clear it. They work full days, then carry a scattered list of life admin: applications, renewals, bookings, research before decisions, replies they owe someone.

> A 29-year-old engineer in Bengaluru wants to switch jobs, renew her passport, find a physiotherapist, plan a trip home and reply to her landlord. None of it is hard. All of it has been "this weekend" for weeks.

I'm the first user.

## The problem

People don't put these tasks off because they're lazy. Each one has a heavy **getting-started cost**: finding the right page, the form, the deadline, the requirements, the words for the email. So the list sits in their head and drains focus from the work that matters.

Research backs this up. Procrastination is mostly about the unpleasant feeling at the moment of starting, not about time management ([WEF, Pychyl](https://www.weforum.org/stories/emerging-technologies/the-real-reasons-you-procrastinate-and-how-to-stop/)). Making the start smaller, by breaking a task into steps or lowering the start-up discomfort, makes people more likely to begin ([eScholarship](https://escholarship.org/uc/item/1bq1w68p), [UC Santa Barbara](https://www.universityofcalifornia.edu/news/two-minute-fix-procrastination)). Life admin is especially easy to postpone because it rarely has a clear deadline ([HuffPost](https://huffingtonpost.co.uk/entry/why-you-really-put-off-life-admin_uk_6315f055e4b0536be0474424)).

Today's tools don't remove that cost:

- **To-do apps** remind you. You still do all the work.
- **Chat assistants** need you to drive every step, and you wait on them.
- **Errand agents** (Duckbill, Meta Muse, Instinct and others) are mostly US-only, and most need your personal data in the cloud.

## The idea

Everything on your plate falls into two piles: **things that need your mind**, and **things that don't**.

Myelin takes the second pile. It does the getting-started work for each task, so what's left for you is a five-minute decision you make when you're ready. The thinking stays yours.

## How it works

1. **Say what you keep putting off.** Talk, in your own words, as many things as you like. Myelin turns them into tasks.
2. **Step away.** "I'm taking a two-hour break." Myelin works through the list: it searches the web and reads official pages, finds deadlines and requirements, drafts replies, and checks your inbox for anything new. It never sends, submits or pays for anything.
3. **Come back to decisions, not chores.** "I'm back." Myelin tells you, out loud, what it did and the first decision waiting for you: *"Call QI Spine or Physiotattva to confirm Saturday availability."* Every fact links to its source.
4. **Talk to it like a teammate.** "Not now", "do the landlord one first", "I already booked the train", "what's next?" It understands and keeps your list in order.

## Privacy by design

Myelin can read your Gmail, but your private mail never leaves your computer.

- A local model (Qwen 2.5 7B via Ollama) reads each email on your Mac first.
- Bank, health, insurance, tax, ID, dating and family email stays on the Mac. Not even a summary is sent.
- Everything else becomes a short note with people's names, amounts, long numbers, links and codes hidden. Only that goes to Sarvam's model.
- Real names are put back on your Mac. A privacy line shows how much was sent and how much stayed.
- Tasks about money, health or relationships are planned by the local model only.

**Tested:** on 40 labelled sample emails ([`eval_privacy.py`](eval_privacy.py), [results](examples/eval/results.md)), Myelin kept **16 of 16 private emails** on the Mac and leaked **0** names, amounts, numbers, addresses or codes in what it would send. One ordinary email was kept unnecessarily. The first run kept 15 of 16 and leaked one first name; I added a rule for dating sites and hid each part of a person's name, then re-ran it. The sample emails are my own, so this is a sanity check, not a benchmark.

## Built with Sarvam

- **Saaras v3** (speech-to-text) listens. Long talks are split into pieces and joined, and you see your words as you speak.
- **Sarvam 105B Conversations** is the brain: it understands what you say, plans each task, decides which tools to use, writes the groundwork and the brief.
- **Bulbul v3** (text-to-speech) speaks every answer, so you can look away from the screen.

Around them: a local model for privacy, Gmail (read-only), web search ([Exa](https://exa.ai)) and page reading ([Jina Reader](https://jina.ai/reader)). Each user brings their own keys.

## Try it

```
pip install sarvamai python-dotenv google-api-python-client google-auth-oauthlib
echo "SARVAM_API_KEY=your_key" > .env        # optional: EXA_API_KEY=... for web research
python app.py --demo                          # sample person and inbox, safe to explore
python app.py                                 # your own data, at http://localhost:8765
python eval_privacy.py                        # the privacy test (needs Ollama + qwen2.5:7b)
```

Demo mode uses a sample person and a sample inbox, and starts fresh every run. Your own data stays in `data/` on your computer and is never committed.

## Honest limits

- Mac only for now, and it runs as a local web page, not an installed app yet.
- It prepares; it doesn't act on websites yet. Filling forms in your browser (with you pressing submit) is next.
- Web research can be out of date. Myelin marks what it couldn't confirm, and you should check anything important.
- Gmail access works for test users only until Google reviews the app.

## Progress

- **Day 1 (25 Dec):** a spoken morning brief, and the first voice conversation.
- **Day 2 (26 Dec):** the privacy guard; real Gmail, read-only; one task list ranked by deadline; a "Next up" card you talk to in your own words; breaks ("I'm taking a break" / "I'm back"); web research with sources.
- **Day 3 (27 Dec):** refocused on the procrastination problem. Brain dump, groundwork for each task, the five-minute decision, demo mode, and the privacy test.
