# Myelin

**Get your depth back, at work and in life.**

Myelin is the coating on nerve fibers that thickens with deep, focused practice. Constant switching never builds it.

## Why I built this

I was a Staff Software Engineer at Visa. This year, AI started writing the code, and I was left with everything around it: security patches every fifteen days, release approvals, booking release slots, finding people to support each release. Keeping systems compliant became the job.

I stopped learning. The part of my brain that used to design and solve problems went quiet.

AI changed how I focused, too. Every time I waited on an answer, I glanced at another screen, then another prompt, and lost the thread. I have always been someone who goes deep into a problem until I truly understand it. Slowly that depth disappeared, and I started to feel shallow, like an impostor.

Meanwhile, people online said AI made them love their work more, because they build whole products, not just code. I wondered whether I had only ever been coding.

So I left Visa to get my depth back. Then I faced an ocean: jobs, fellowships, part-time work, travel, plus all of life's admin. No direction, and every option pulling at my attention.

Myelin is what I wish I had.

## What Myelin does

1. **Takes the noise off your plate.** Overnight it scans job boards, tracks deadlines, drafts forms and follows up on admin. It never presses submit; anything that needs you comes back ready for one tap.
2. **Helps you find your direction.** It lays out your options, facts and trade-offs. You make the decision. Myelin will not think for you.
3. **Protects time for what grows you.** Deep work, reading, learning something new, picking up a musical instrument, going out and having real conversations. It plans these into your day and guards them.
4. **Guards your focus.** Voice in, voice out, so there are no screens to drift into. A "where was I?" recap brings you back into depth in thirty seconds.

## Who it's for

Engineers who have lost depth to AI-era chores and constant switching. I am the first user.

## How I'll know it works

- My chores get handled without eating my days.
- I spend more of my time thinking, learning and creating.
- My days have room for reading, music, and time with people.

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

Your plan stays in your own private file or repo. This repo holds only code and sample data.

## Progress

- Day 1 (25 Dec): spoken morning brief from a plan file.

Built for the Sarvam Year-End Hackathon.
