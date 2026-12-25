# Myelin

**AI does the chores. You do the thinking.**

Myelin is the coating on nerve fibers that thickens with deep, focused practice. Constant switching never builds it.

## The problem
- AI started writing the code. Engineers were left with the chores: approvals, release slots, compliance patches, follow-ups.
- Waiting on an AI answer pulls you to another screen. You come back shallower. Depth disappears.

## The idea
Myelin is a voice-first chief of staff that flips this:
1. **Chores go to AI.** Overnight it scans, drafts, fills forms and follows up. It never presses submit; approvals come back as one tap.
2. **Thinking stays yours.** It won't think for you. It hands you thinking work: a design question, a deep read, a hard problem.
3. **Focus is protected.** Voice in, voice out, so there are no screens to drift into. A "where was I?" recap gets you back into depth in 30 seconds.

## Built with Sarvam
- `sarvam-105b-conversations`: writes the brief and plans the day
- Text-to-speech (Bulbul): speaks the morning brief
- Speech-to-text (Saaras): voice check-ins (in progress)

## Try it
```
pip install sarvamai python-dotenv
echo "SARVAM_API_KEY=your_key" > .env
python brief.py examples/plan.md out/brief.mp3
```

Your plan lives in your own private file or repo. This repo holds only code and sample data.

## Progress
- Day 1 (25 Dec): spoken morning brief from a plan file.

Built for the Sarvam Year-End Hackathon.
