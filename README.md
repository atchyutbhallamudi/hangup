# Scam Call Shield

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
cd scam-call-shield
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.venv\Scripts\python -m uvicorn app.main:app --reload
```

Open http://localhost:8000. On Mac or Linux, use `.venv/bin/python` and `cp` instead.

It starts in **practice mode** with fake answers, so no API key is needed. To use Sarvam:

1. Create a key at https://indus.sarvam.ai/key-management.
2. In `.env`, set `SARVAM_API_KEY` to your key and `MOCK_SARVAM=false`.
3. Restart the server.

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

## Privacy and limits

- Audio goes to Sarvam AI for processing. This app does not save recordings or transcripts.
- Test with scripted calls. Do not record real people without their consent.
- Phones generally do not let apps listen to calls, so the call must be on speaker near the device.
- It can miss scams and raise false alarms. It is an aid, not a guarantee.

## Test data

We tuned the scoring on our own scripts in `tests/calls` and on calls from
[ICFD-31k](https://github.com/SPELLAILab/ICFD-31k), an Indian fraud call dataset released for defensive
research. Its data is not in this repo.

## Before you put it online

The API has no login or usage limit yet, so anyone with the link could spend your Sarvam credits. Add
a limit first. Set the `.env` values in your host's settings, and use HTTPS, because browsers block the
microphone without it.

Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
