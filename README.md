# HangUp

[![Tests](https://github.com/atchyutbhallamudi/hangup/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/atchyutbhallamudi/hangup/actions/workflows/tests.yml)

HangUp listens to a phone call on speaker. When the call sounds like a scam, it warns an older family member in
their own language, and brings their family into the call while it is still going on.

**Watch the full video (4 minutes) and two short ones, one of them on a real phone:** https://hangup.onrender.com/#watch

**Then try it yourself, without a code or a second phone:** https://hangup.onrender.com/family/

[![Two phones during a call. Amma's phone says: Be careful. Your phone shows what the caller says and asks: Is it safe? It is a scam, or it looks fine.](docs/images/family.png)](https://hangup.onrender.com/family/)

**To check a real call or a letter, use the access code `HANGUP-DEMO`.** The home page shows it too. It works for
everyone until the end of 30 December 2026.

You are Asha. A stranger tells your mother that you had an accident and need money. Read the call while it goes on,
and decide. The answers come from a real run of Sarvam's models on a made-up Hindi call.

The [home page](https://hangup.onrender.com) plays another made-up scam call, with the warning in 11 languages. The
pages for [a letter](https://hangup.onrender.com/letter/) and [a complaint](https://hangup.onrender.com/story/) have a
button "See an example". None of this needs a code either. The first visit can take a minute to load, because the free
server sleeps when nobody uses it.

| Amma's phone | Her son's phone, during the call | The same warning in Hindi |
|---|---|---|
| <img src="docs/images/call.png" width="250" alt="A red screen says: This sounds like a scam. Hang up now. Do not send money. Do not share an OTP. Call your family."> | <img src="docs/images/guardian.png" width="250" alt="The guardian page says: Amma's call sounds like a scam. It shows a summary of the call and what is being said now."> | <img src="docs/images/call-hindi.png" width="250" alt="The same red warning screen in Hindi."> |

These are real answers from Sarvam's models to a made-up scam call.

## Why family

In a "digital arrest", callers pretend to be the police and frighten someone for hours. They also say "do not
tell your family", because one call to a son or daughter could end the scam. HangUp brings the family back in.
A parent links one or two guardians beforehand, and then:

- **When the app is sure**, it tells the parent to hang up, and alerts the guardians.
- **When it is not sure**, a guardian reads the call live in their own language, and decides if it is a scam.
- **The warning can speak in a guardian's own voice**, because a parent trusts their child more than a machine.
- **After a scam call**, one tap calls the guardian.

It is our answer to the New Year resolution **Call Family More**, for the Sarvam Year-End Hackathon.

**Status:** working prototype, with a web page and an Android app in 11 languages. On 200 calls that it had never
seen, it gave a warning for 95 of the 100 scams, and 81 of them turned red. Of the 100 ordinary calls, 5 turned red.
These calls were written, not real. See [How well it works](#how-well-it-works).

## Before and after a call

| A letter that worries you | After a scam |
|---|---|
| <img src="docs/images/letter.png" width="250" alt="A red screen says: This letter looks like a scam. Do not pay. Do not call the number in the letter. Do not share an OTP. Show it to your family."> | <img src="docs/images/story.png" width="250" alt="A red screen says: Call 1930 now. The sooner you call, the better the chance to stop the money. Below it is a button that calls 1930."> |

- **Check a letter:** scammers also send fake arrest warrants, court orders and prize letters. Take a photo or
  choose a PDF, and HangUp says in your language what the letter wants and if it looks like a scam. On 28 made-up
  letters that were not used to build it, 13 of the 14 scams turned red and one turned yellow, and none of the 14
  genuine ones gave a warning. We have not tested real letters. See [docs/letters.md](docs/letters.md).
- **Tell us what happened:** speak in your own language. HangUp first says what cannot wait, such as "Call 1930
  now", and then drafts a complaint for the police. You check it, correct it and copy it, because HangUp sends
  nothing. Our code throws away any number that you did not say. See [docs/stories.md](docs/stories.md).

A letter without warning signs is never called genuine, and an error never looks like a calm result.

## How it works

1. The browser records the call in 8-second clips.
2. **Saaras** (`saaras:v4`) turns speech in Indian languages into English text.
3. **Prism** (`sarvam-prism`) gives a probability for six yes/no questions, such as "Does someone
   demand secrecy?" It also compares the call with 21 kinds of scam, most of them from news reports.
4. `app/risk.py` combines the answers into one risk score, with reasons. If Prism is almost sure that the
   whole call is a trick, that alone is enough for a warning.
5. When the risk is high, **Bulbul** (`bulbul:v4-flash`) speaks a warning.
6. When the app is not sure, it suggests something safe to say, such as "I will come to your office or
   branch tomorrow and do it there."
7. It also alerts the person's **guardians**. **Sarvam 105B** sums up the call for them, and **Mayura**
   (`mayura:v1`) puts every new line into their language. See [Guardians](#guardians).
8. If the call matches a known scam, the screen shows its name and the news report behind it.
9. **Instant Voice Cloning** makes the warning in a guardian's own voice, if they recorded a few sentences.

For a letter, **Document AI** reads the page, Prism looks for the signs of a scam, and 105B says in simple words
what the letter wants. For a complaint, **Dictate** writes down the story, Prism finds out what was lost, 105B
picks out the facts, and **Sarvam Translate** (`sarvam-translate:v1`) makes a copy in the person's language.

See [docs/architecture.md](docs/architecture.md) for the design, who owns which files, and the build plan.

[![A timeline of a call: speech to English, scam signs, and what the phone shows](docs/images/how.png)](https://hangup.onrender.com/how/)

https://hangup.onrender.com/how/ plays a real run of a made-up Hindi call and shows what each model answered
and how long it took. Half of the clips were checked within 0.92 seconds, and 95 of 100 within 1.02 seconds.
We measured that on December 28, 2026 with 40 clips, from a laptop in India.

## How well it works

We measured this on December 28, 2026, on calls that were never used to build HangUp. Nothing was changed
afterwards. As in the app, each call was checked again after every line or two, and the highest colour counts.

| Calls | Red | Yellow | No warning |
|---|---|---|---|
| 100 scams from the ICFD-31k dataset | 81 | 14 | 5 |
| 100 ordinary calls from ICFD-31k, 50 of which sound like a scam on purpose | 5 | 16 | 79 |
| 50 short scams of 2 to 5 sentences | 46 | 2 | 2 |
| 50 short ordinary calls that share words with a scam, such as OTP or police | 1 | 2 | 47 |

- **Usually before the middle of the call:** half of the dataset scams that turned red did so in the first 43% of
  the call.
- **What it misses:** kinds of scam that it does not know, and requests that sound harmless, such as "install the
  support app and tell me the number". The 5 dataset scams without a warning were all of new kinds.
- **What it gets wrong:** genuine callers who push hard or come from an authority. The false alarms were two travel
  agents, a bank, an election office, an email provider and a constable who had to verify a passport.
- **Spoken calls:** 34 of our own scripts, read by computer voices in 4 languages with the sound of a phone line. All 10
  scams turned red, and so did 2 of the 24 ordinary calls. We had tuned on these scripts.

All of these calls were written by a computer or by us. We have acted scam calls on two real phones, but we have not
measured real calls, so expect worse results there. [docs/accuracy.md](docs/accuracy.md) explains how we tested, what
we changed because of it and what we tried and dropped.

## When Sarvam is slow or down

A warning that comes late is no warning. So every request during a call has a time limit, and all of them
together fit in one 8-second clip.

| If this happens | HangUp does this |
|---|---|
| Saaras takes more than 2 seconds | It asks once more. After that, the phone says that it is not protecting the call |
| Prism takes more than 1.5 seconds | It asks Sarvam 105B instead, with a limit of 1.25 seconds |
| 105B does not answer either | It looks for the words scammers use |
| Nothing could check the words | It keeps them for the next clip, and wipes them after 45 seconds |
| A model fails 3 times in a row | It rests for 5 seconds, then one request finds out if it works again |

The backups are weaker than Prism, so they can turn the screen yellow and ask the guardians, but never red:

- **Sarvam 105B** warned on all 10 of our scam scripts and on 2 of the 10 normal ones.
- **The word rules** warned on 9 of the 10 scam scripts and on 2 of the 10 normal ones. But we wrote them with
  those scripts in view. Of 5 scam calls that we had kept apart, they caught only 1. So when they find
  nothing, the phone does not say that the call is fine.

## The pages

| Address | For | Look |
|---|---|---|
| `/` | Everyone. It plays the practice call and asks how you will use HangUp | |
| `/family/` | Everyone. You are the guardian in a made-up call, and see both phones | Like the real pages |
| `/how/` | Anyone who wants to see how a call is checked, step by step, with real times. In English only | |
| `/call/` | The person who gets the calls | Neutral, then blue, yellow or red with the call |
| `/guardian/` | A family member who helps to decide. The QR code opens this page | Neutral, then yellow or red with the call |
| `/letter/` | Anyone with a letter that worries them | Neutral, then pale blue, yellow or red with the letter |
| `/story/` | Someone who was called by a scammer, or their family | Red if a call to 1930 or the bank cannot wait |
| `/app/` | Anyone who wants the Android app. The download, and how to set it up step by step | Neutral, with drawings of a phone |
| `/code/` | Anyone who needs an access code | Neutral |
| `/admin/` | Whoever runs the server | Neutral, with a navy top bar |

Each page names your role at the top. Someone who has set up one role goes straight to that page.

The top bar has a button for dark mode and one for the sound of buttons. Dark mode follows the device until
you choose. Buttons are always silent during a call, because the microphone would hear them.

## Get the Android app

Open https://hangup.onrender.com/app/ on an Android phone (Android 8 or newer) and press **Download the app**.
The page shows every step with a drawing, in 11 languages: install it, allow the microphone, turn on the shield in
Accessibility, enter your access code, add a guardian, and try it without a call. HangUp needs Accessibility to hear
a call, and cannot read the screen. The app only needs the internet, because it uses the server above.

- **Android may say "Restricted setting"** when you turn on the shield. The page shows where to allow it.
- **In India, Google Play Protect may block the app**, because it comes from a website and uses Accessibility.
  Scammers use such apps too, so please leave this protection on. Open the web page on a second phone instead,
  which needs no app. That also works next to an iPhone.

You can also [build the app yourself](android/README.md#build-it).

## Run it on Windows

You need Python 3.13 or newer.

```powershell
git clone <this repo's URL>
cd hangup
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.venv\Scripts\python -m uvicorn app.main:app --reload --timeout-graceful-shutdown 2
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
answers and a saved voice, which costs nothing. The pages for a letter and for a complaint have a made-up
example with saved answers too.

1. Set `CODE_SECRET` and `ADMIN_PASSWORD`. [.env.example](.env.example) explains both.
2. Open `/admin`, enter the admin password, and type a name and how many minutes a day that person gets.
3. Send them the code. The web page and the Android app ask for it once and remember it.

People can also ask for a code. The button **Request access code** is on the home page, the app page and
wherever a code is needed. The Android app has it too, as "Request a code". It asks for a name, and who they are if
they want to say so. Their request shows up on the admin page, where you choose the minutes and press **Give a code**
or **Say no**. The code then appears on the page where they asked, so nobody has to share an email address or a phone
number.

- **Get an alert:** press **Alert me on this device** on the admin page. Without it, look at the page now and then.
- Requests need the database (`DATABASE_URL`), like guardians do. At most 50 can wait at once.
- Each request gets its own number in the code, such as `RAVI101`, so two people with the same name have separate
  minutes.

- **A code for everyone:** `OPEN_CODE` in [app/access.py](app/access.py) is for the days when the hackathon is judged.
  The home page, the tour, the app page and every page that needs a code show it. All visitors share its 180 minutes
  a day. It ends by itself on the date in `OPEN_CODE_ENDS`. To stop it sooner, add `HANGUP` to `BLOCKED_CODES`.
- **Switch someone off:** add their name to `BLOCKED_CODES`, with commas between names, and restart the
  server. The admin page lists the names that are switched off.
- **Cancel every code:** change `CODE_SECRET`. Guardians and the admin must then turn on their alerts again.
- **Lost a code?** The same name and minutes always give the same code.
- **The daily limit is approximate.** It starts again at midnight in India, and also whenever the server
  restarts. On a free host that sleeps when nobody uses it, that can be several times a day. Every clip
  counts as 8 seconds, but Sarvam accepts up to 30. Someone with a code who writes their own program could
  get almost 4 times their minutes.

The server keeps no list of codes. Each code carries its own name, minutes and signature. For a request, the database
only keeps the name and the minutes, and the server makes the code again from those.

To make the practice call again after changing its lines, the questions or a warning message, run
`.venv\Scripts\python -m app.practice`. To make the example letter and the example story again, run
`.venv\Scripts\python -m app.examples`. For the call on the `/family/` page, run
`.venv\Scripts\python -m app.family_call`. All three use a few credits. To record the run on the `/how/` page again,
run `.venv\Scripts\python -m app.recording "a laptop in India"`, with the place where you are.

## Guardians

A red call gives a warning at once. A yellow one means the app is not sure, and then a family member can
decide. The protected person links one or two guardians beforehand.

1. On the call page or in the Android app, choose to add a guardian. It shows a QR code and a link that
   work once, for one hour.
2. The guardian opens it on their own phone, types their name and turns on alerts. There is no app to
   install and no password.
3. When a call turns yellow, the guardian gets an alert. Their page shows a short summary by Sarvam 105B,
   then every new line of the call, translated into their language.
4. They tap **It is a scam** or **It looks fine**. "Scam" turns the protected phone red, with the spoken
   warning.

The rules behind it:

- Red never waits for a guardian, and "It looks fine" never stops a later red warning.
- If two guardians disagree, "scam" wins.
- If nobody answers within a minute, the person is told to hang up and call back on a number they know.
- The protected phone says when guardians can read the call. They cannot read a call that never
  turned yellow or red.
- If the guardian part breaks, calls are still checked as before.
- The guardian's page keeps a connection open, and the server tells it at once when something changed. With the
  server and the page on the same computer, a new English line was on the page after about 15 milliseconds. Over
  the internet it takes longer, and other languages first wait for the translation. If a network blocks this, the
  page asks every 2 to 5 seconds instead.

### In your own voice

A guardian can record the warning on their page. They read a few sentences aloud, choose the parent's language, and
hear the result. The parent's phone then plays it when a call turns red, in Hindi for example, even if the guardian
read the sentences in English.

A copied voice is also what some scammers use, so there are strict rules:

- **The sentences contain the consent:** "This is my own voice. I agree that HangUp may use it to warn my family".
  Saaras writes down what was said, and Prism checks that the person agreed. Otherwise no voice is copied. In our
  test with computer voices, recordings with consent scored 0.90 or more, 0.71 or more when read very slowly, and
  eight without it 0.18 or less. The limit is 0.6. This cannot prove whose voice it is.
- **The voice can only say one fixed message**, which is in [app/family_voice.py](app/family_voice.py). Nobody can
  type another text.
- **The recording is not kept.** The database holds the finished warning until the guardian deletes it, records it
  again or stops being a guardian. Only the phones of the same family can get it.
- A family can make 10 recordings a day, and all families together 100. Only someone with an access code can start a
  family. A guardian can still record after that code is switched off.
- If anything goes wrong, the phone plays the usual voice.

We tested this with computer voices only. In all 11 languages, Saaras understood the finished warnings as well as the
usual ones. Nobody has checked yet how much a real person's copy sounds like them.

### One tap to call

A guardian can also save their phone number. After a call turns red, the web page shows a button such as "Call Asha".
The Android app shows it when the call has ended. The button opens the phone's dialer, and the person starts the call.

### iPhone and database

On an iPhone, alerts only work after the page is added to the Home Screen. We have not tested an iPhone.

`DATABASE_URL` holds the address of a Postgres database, which remembers who guards whom. Without it,
guardians work on your own computer until the server stops, and are switched off on a server that asks
for access codes.

## Check your changes

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
```

One test needs a Postgres database. It is skipped unless `TEST_DATABASE_URL` holds the address of one.

GitHub runs all of this on every push, with an empty Postgres database, so there no test is skipped. The tests
never call Sarvam, so they need no key and cost nothing. The steps are in
[.github/workflows/tests.yml](.github/workflows/tests.yml).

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
    "reasons": ["Claims to be from an authority", "Demands secrecy or says not to hang up", "Seems to be tricking you for money or details"],
    "match": null,
    "ask": null,
    "dodged": false
  },
  "checked_by": "prism"
}
```

`checked_by` is `prism`, or the backup that stood in for it: `sarvam-105b` or `words`. If nothing could check
the clip, the server answers `502`. The `Server-Timing` header holds the milliseconds of each step, and
`GET /api/timings` has the times since the server started, as numbers only.

`level` is `low`, `medium` or `high`. `POST /api/analyze-text` takes `{"text": "..."}` and returns only
`risk`. `POST /api/warning` takes `{"language": "hi-IN"}` and returns `text` and `audio`. With an `X-Phone-Key` header
(see below), it returns the warning in a guardian's voice if there is one in that language, and the guardian's `name`.

`match` is the scam that the call looks like: `id`, English `name`, `publisher`, `date` and `url`. The last
three are `null` if the scam has no news report. Below `high` it is only a guess, so the screens say "It
could be". `ask` is a safe thing to say to the caller (`id` and English `text`), and is only there when
`level` is `medium`. `dodged` is `true` if the caller then avoided it. `GET /scams.json` has the names and
the questions in all 11 languages, by `id`.

When `GET /api/health` returns `"needs_code": true`, send the access code with these three requests in an
`X-Access-Code` header. The server answers `401` if the code does not work and `429` if it has no minutes
left today. `GET /api/code` checks a code without using any minutes.

If the server has guardians, `GET /api/health` returns `"guardians": true`. To use them, send a long random
key that only this phone knows in an `X-Phone-Key` header, and a new `call` id for each call as a form
field of `/api/analyze`. The answer then has `guardians`: `null` if nobody was asked, or `answer` (`asked`,
`fine`, `scam` or `nobody`) and the guardian's `name`. [app/guardian_api.py](app/guardian_api.py) has the
other requests.

`POST /api/letter`, `POST /api/story/listen` and `POST /api/story/complaint` need the same code, and each request
counts as one clip. [docs/letters.md](docs/letters.md) and [docs/stories.md](docs/stories.md) describe them.

## Privacy and limits

- Audio goes to Sarvam AI for processing. This app does not save recordings or transcripts.
- Letters go to Sarvam AI too, and its documentation says that it keeps documents for up to 45 days. This app does
  not save letters, stories or complaints. The pages say so before anyone chooses a file or speaks.
- If a clip was heard but could not be checked, the server keeps its words in memory for the next clip, for at
  most 45 seconds.
- When a call turns yellow or red, linked guardians can read a summary and what is said from then on. The
  server keeps this in memory only and wipes it when the call ends.
- The database holds the names people typed, the guardian's language, where to send their alerts, and
  fingerprints of the secret keys. If a guardian adds them, it also holds their phone number and the warning in their
  voice. It holds nothing about calls.
- When someone asks for an access code, the database keeps their name, what they wrote and your answer. It deletes
  them when they are 30 days old and someone asks again or opens the admin page. It also holds where to send the
  admin's alerts.
- A guardian's recording goes to Sarvam AI, which copies the voice for that one request. This app does not keep the
  recording, and does not save the voice in Sarvam's voice library.
- Test with scripted calls. Do not record real people without their consent.
- Phones generally do not let apps listen to calls, so the call must be on speaker near the device.
- It can miss scams and raise false alarms. It is an aid, not a guarantee.

## Test data

We tuned the scoring on our own scripts in `tests/calls` and on calls from
[ICFD-31k](https://github.com/SPELLAILab/ICFD-31k), an Indian fraud call dataset released for defensive
research. Its data is not in this repo. The calls we tuned on are not the ones we measured with.

> Rishi Ahuja, Kumar Prateek and Simranjit Singh. ICFD-31k: A Large-Scale Dataset and Benchmark for Real-Time
> Conversational Fraud Detection. IJCAI-ECAI 2026.

## Put it online

[render.yaml](render.yaml) sets the server up on [Render](https://render.com)'s free plan.

1. Sign in to Render with GitHub, then choose **New > Blueprint** and connect this repo.
2. Type any Blueprint name and keep the branch as `main`.
3. Render asks for three values. Paste your Sarvam key into `SARVAM_API_KEY`, and make up an
   `ADMIN_PASSWORD` of 12 or more characters. For guardians, make a free database at
   [Neon](https://neon.com) and paste its connection string into `DATABASE_URL`. Render makes
   `CODE_SECRET` by itself.
4. Choose **Deploy Blueprint** and wait until the service says **Live**.
5. Open the service's `onrender.com` address, add `/admin`, and make the first access code.

- Do not set `OPEN_ACCESS` there, or anyone with the link could spend your Sarvam credits.
- If the server was already running before guardians were added, Render does not ask for `DATABASE_URL`.
  Add it by hand on the service's **Environment** page.
- To switch a code off, add `BLOCKED_CODES` on the service's **Environment** page.
- The free server sleeps after 15 minutes without visitors, and the next visit takes about a minute to
  wake it. Open the page a few minutes before you show it to anyone.

On another host, set the same four values and use the start command from `render.yaml`. Run one copy
only, because each copy counts the daily minutes and keeps the running calls separately. Use HTTPS, because browsers block the
microphone without it.
