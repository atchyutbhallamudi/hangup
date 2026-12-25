# HangUp

Listens to a phone call on speaker and warns an older family member, in their own language, when the
call sounds like a scam such as a "digital arrest".

Built for the Sarvam Year-End Hackathon.

**Status:** working prototype, with a web page and an Android app in 11 languages. On our 20 written test
scripts it caught all 10 scams, with no false alarms on the 10 normal calls. We tuned it on those scripts,
so expect worse results on real calls.

## How it works

1. The browser records the call in 8-second clips.
2. **Saaras** (`saaras:v4`) turns speech in Indian languages into English text.
3. **Prism** (`sarvam-prism`) gives a probability for six yes/no questions, such as "Does someone
   demand secrecy?"
4. `app/risk.py` combines the answers into one risk score, with reasons.
5. When the risk is high, **Bulbul** (`bulbul:v4-flash`) speaks a warning.

See [docs/architecture.md](docs/architecture.md) for the design, who owns which files, and the build plan.

## Run it on Windows

You need Python 3.13 or newer.

```powershell
git clone <this repo's URL>
cd hangup
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.venv\Scripts\python -m uvicorn app.main:app --reload
```

Open http://localhost:8000. On Mac or Linux, use `.venv/bin/python` and `cp` instead.

It starts in **practice mode** with fake answers, so no API key is needed. To use Sarvam:

1. Create a key at https://indus.sarvam.ai/key-management.
2. In `.env`, set `SARVAM_API_KEY` to your key and `MOCK_SARVAM=false`.
3. Also set `OPEN_ACCESS=true`, so that you need no access code on your own computer.
4. Restart the server.

## Access codes

Checking calls costs Sarvam credits, so a server with a real key only does it for people with an access
code. Anyone else can still open the page and watch a practice call: a made-up scam call with saved
answers and a saved voice, which costs nothing.

1. Set `CODE_SECRET` and `ADMIN_PASSWORD`. [.env.example](.env.example) explains both.
2. Open `/admin`, enter the admin password, and type a name and how many minutes a day that person gets.
3. Send them the code. The web page and the Android app ask for it once and remember it.

- **Switch someone off:** add their name to `BLOCKED_CODES`, with commas between names, and restart the
  server. The admin page lists the names that are switched off.
- **Cancel every code:** change `CODE_SECRET`.
- **Lost a code?** The same name and minutes always give the same code.
- **The daily limit is approximate.** It starts again at midnight in India, and also whenever the server
  restarts. On a free host that sleeps when nobody uses it, that can be several times a day. Every clip
  counts as 8 seconds, but Sarvam accepts up to 30. Someone with a code who writes their own program could
  get almost 4 times their minutes.

The server keeps no list of codes. Each code carries its own name, minutes and signature.

To make the practice call again after changing its lines, the questions or a warning message, run
`.venv\Scripts\python -m app.practice`. This uses a few credits.

## Check your changes

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
```

## The data the page and server share

`POST /api/analyze` takes form fields `file` (audio, 30 seconds or less) and `history` (the transcript so
far). It returns:

```json
{
  "text": "Do not tell your family.",
  "language": "hi-IN",
  "transcript": "I am calling from the CBI.\nDo not tell your family.",
  "risk": {
    "score": 0.919,
    "level": "high",
    "signals": { "authority": 0.95, "threat": 0.03, "secrecy": 0.95, "payment": 0.03, "credentials": 0.03, "trick": 0.95 },
    "reasons": ["Claims to be from an authority", "Demands secrecy or says not to hang up", "Seems to be tricking you for money or details"]
  }
}
```

`level` is `low`, `medium` or `high`. `POST /api/analyze-text` takes `{"text": "..."}` and returns only
`risk`. `POST /api/warning` takes `{"language": "hi-IN"}` and returns `text` and `audio`.

When `GET /api/health` returns `"needs_code": true`, send the access code with these three requests in an
`X-Access-Code` header. The server answers `401` if the code does not work and `429` if it has no minutes
left today. `GET /api/code` checks a code without using any minutes.

## Privacy and limits

- Audio goes to Sarvam AI for processing. This app does not save recordings or transcripts.
- Test with scripted calls. Do not record real people without their consent.
- Phones generally do not let apps listen to calls, so the call must be on speaker near the device.
- It can miss scams and raise false alarms. It is an aid, not a guarantee.

## Test data

We tuned the scoring on our own scripts in `tests/calls` and on calls from
[ICFD-31k](https://github.com/SPELLAILab/ICFD-31k), an Indian fraud call dataset released for defensive
research. Its data is not in this repo.

## Put it online

[render.yaml](render.yaml) sets the server up on [Render](https://render.com)'s free plan.

1. Sign in to Render with GitHub, then choose **New > Blueprint** and connect this repo.
2. Type any Blueprint name and keep the branch as `main`.
3. Render asks for two values. Paste your Sarvam key into `SARVAM_API_KEY`, and make up an
   `ADMIN_PASSWORD` of 12 or more characters. Render makes `CODE_SECRET` by itself.
4. Choose **Deploy Blueprint** and wait until the service says **Live**.
5. Open the service's `onrender.com` address, add `/admin`, and make the first access code.

- Do not set `OPEN_ACCESS` there, or anyone with the link could spend your Sarvam credits.
- To switch a code off, add `BLOCKED_CODES` on the service's **Environment** page.
- The free server sleeps after 15 minutes without visitors, and the next visit takes about a minute to
  wake it. Open the page a few minutes before you show it to anyone.

On another host, set the same three values and use the start command from `render.yaml`. Run one copy
only, because each copy counts the daily minutes separately. Use HTTPS, because browsers block the
microphone without it.
