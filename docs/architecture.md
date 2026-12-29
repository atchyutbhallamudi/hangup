# Architecture and build plan

The work has two halves. **Application** records the call and shows the warnings. **Detection** turns
each clip into a risk score. They meet in one place: the web server, `app/main.py`.

```mermaid
flowchart LR
    subgraph Application
        page[Call page] --> server[Web server]
        server --> warning[Spoken warning<br/>Bulbul]
        server --> guardian[Guardian page<br/>alert, live script, decision]
        guardian -- scam or fine --> server
        server --> helper[Summary and translation<br/>Sarvam 105B, Mayura]
        server --> database[(Who guards whom<br/>Postgres)]
        guardian -- recording --> own[Warning in their voice<br/>Voice Cloning]
        own --> database
    end
    subgraph Detection
        speech[Speech to English<br/>Saaras] --> signs[Scam signs<br/>Prism]
        signs --> risk[Risk score]
        signs -. no answer in time .-> backup[Backup<br/>Sarvam 105B, then word rules]
        backup -- yellow at most --> risk
        reported[21 reported scams<br/>app/patterns.json] --> signs
        risk -.-> accuracy[Accuracy tests<br/>docs/accuracy.md]
    end
    server -- audio clip --> speech
    risk -- risk result --> server
```

## Who owns which files

| Application | Detection |
|---|---|
| `static/` (the web pages: home, `family/`, `how/`, `app/`, `code/`, `call/`, `guardian/`, `letter/`, `story/`, `admin/`) | `app/sarvam.py` (Saaras and Prism) |
| | `app/letter.py`, `app/letter_api.py` (checking a letter) |
| | `app/story.py`, `app/story_api.py` (from a story to a complaint) |
| `app/main.py` (web server) | `app/risk.py` (questions, weights, risk levels) |
| `app/warning.py` (Bulbul) | `app/radar.py`, `app/patterns.json` (reported scams), `app/trap.py` (questions for the caller) |
| `app/access.py` (access codes and daily limit), `app/code_requests.py` (people who ask for one) | `app/news.py` (finds new scams in the news), `app/wording.py` (translates their names) |
| `app/guardians.py` (guardians during a call), `app/guardian_api.py` (their web addresses) | `tests/test_detection.py`, `tests/test_risk.py`, `tests/test_radar.py`, `tests/test_trap.py` |
| `app/store.py` (database), `app/push.py` (alerts), `app/briefing.py` (summary, translation) | `tests/test_letter.py`, `tests/test_story.py`, `tests/test_news.py` |
| `app/reliable.py` (time limits, rests, times), `app/backup.py` (what stands in for Prism) | |
| `app/family_voice.py` (the warning in a guardian's voice) | |
| `app/recording.py` (records the run on the `how/` page), `app/family_call.py` (makes the call on the `family/` page) | |
| `app/practice.py` (makes the practice call), `app/examples.py` (makes the example letter and story) | `tests/accuracy.py`, `tests/letter_accuracy.py` (accuracy tests) |
| `tests/test_api.py`, `tests/test_access.py`, `tests/test_guardians.py` | |
| `tests/test_warning.py`, `tests/test_family_voice.py`, `tests/test_reliable.py`, `tests/test_backup.py` | |
| `tests/test_page.py`, `tests/test_code_requests.py` | |
| `.github/workflows/tests.yml` (runs all checks on every push) | |
| Call scripts in `tests/calls/` | |

Shared files: `README.md`, `app/config.py`, `.env.example` and the `requirements` files. Tell each other
before changing these.

## The agreement between the two halves

Detection provides three functions:

| Function | Takes | Returns |
|---|---|---|
| `transcribe(audio, content_type, history)` | One clip of 30 seconds or less, its type, and the transcript so far | English text and the spoken language |
| `detect_signals(transcript)` | The whole transcript so far | A probability from 0 to 1 for each scam sign |
| `score_risk(signals)` | Those probabilities | The risk result below |

```json
{
  "score": 0.919,
  "level": "high",
  "signals": { "authority": 0.95, "threat": 0.03, "secrecy": 0.95, "payment": 0.03, "credentials": 0.03, "trick": 0.95 },
  "reasons": ["Claims to be from an authority", "Demands secrecy or says not to hang up", "Seems to be tricking you for money or details"],
  "match": null,
  "ask": null,
  "dodged": false
}
```

`level` is `low`, `medium` or `high`. Agree together before changing any name or meaning here. The
weights and level limits can change freely, because they do not affect the shape of the result.

The page shows each reason in all 11 languages. After changing a reason in `app/risk.py`, add its
wording to `static/strings.json`. A test fails until it is there. The practice call holds saved results,
so also run `python -m app.practice` after changing the questions, weights or limits. The example letter and
story hold saved results too: run `python -m app.examples` after changing the questions or instructions in
`app/letter.py` and `app/story.py`, or the spoken warning about a letter. The call on the `family/` page is made by
`python -m app.family_call`.

The names of scams and the questions to ask are in `static/scams.json`. The page, the guardian page and the
Android app all load it from the server, so a new scam needs no new app. The README explains `match`, `ask`
and `dodged`.

Each page has its own HTML, CSS and script. They share `static/style.css` (colours for light and dark, buttons,
top bar), `static/theme.js` (chooses light or dark before the page is drawn), `static/site.js` (language menu,
fonts, dark mode and sound buttons) and `static/site.json` (words for the home page, its tour and the top bar).
The letter and story pages also share `static/tool.js` (access code and requests) and `static/tool.css`, and use
the call page's `call.css`, so red and yellow look the same everywhere. Their words are in `static/scams.json`. An
error has its own look with a warning sign, so nobody takes it for a calm result. The story page sends its
recording in clips that end when the person takes a breath, so no number is cut in two. It leaves out clips
without speech, because Dictate can hear words in silence, and those would end up in the complaint.

The home page has three videos in `static/demo/`. In `story.mp4` the phones and the call are recreated, and HangUp's
answers are real. `phone.mp4` is our own acted call, filmed on a real phone. `full.mp4` is our whole project video: how
to use HangUp, and how it is built. The second where each of their steps starts is in `static/index.html`.

`app/` offers the Android app, with drawings made of HTML and CSS, so they stay sharp and need no pictures. Its words
are in `static/app/strings.json`, which `code/` uses too. The names of the app's buttons stay in English there, because
the app is in English. A test checks that they match the app.

On a first visit `static/tour.js` points an arrow at six things, one after the other, and says what to click. It
does not come back after that, and people who have set up the app never see it. The button "Show me around" starts it.

`static/404.html` is sent for every address that does not exist. `static/preview.png` is the picture that
WhatsApp and other apps show with a link.
The pages are neutral, so blue, yellow and red always say something about a call, a letter or what to do now. The type is Instrument Sans,
with Noto Sans for the Indian scripts. It comes from Google Fonts, so Google sees that a
browser asked for it. The page never waits for it, and shows the system's own fonts until then.

The application can be built in practice mode (`MOCK_SARVAM=true`) without waiting for detection.

## Requests for an access code

- The browser that asks gets a long random ticket and looks for the answer with it. The database only holds a
  fingerprint of the ticket, so nobody can get someone else's code from it.
- The database never holds a code. When the admin says yes, it keeps the minutes, and the server makes the code from the
  name, the number of the request and the minutes.
- Only the first answer counts, because a code that was given cannot be taken back that way. `BLOCKED_CODES` does that.
- Admin alerts use the same Web Push as the guardians' alerts, at most one a minute.

## Guardians

- **Who is who, without passwords.** The protected phone makes up a long random key. The family's id is a
  fingerprint of that key. A guardian gets their own random key when they use an invitation, and every
  guardian request only reaches that guardian's family. The database only holds fingerprints of keys.
- **Invitations** are signed with `CODE_SECRET`, end after an hour and work once.
- **A running call** lives in the server's memory: the text up to the first alert, each line after it, the
  score, and the guardians' answers. The words are wiped when the call ends, or 45 seconds after the last
  clip. Guardians can see how a finished call ended for 10 more minutes.
- **The scam check comes first.** Guardians are looked up when the call starts. If the database is slow or
  broken, the answer to the phone is held up by at most a second, and the call is checked as before.
- **The page hears about changes at once.** It keeps one connection open (server-sent events), and the server
  sends the word "look" when something changed. It never sends what changed. The page then asks for the call in
  the usual way, so one place decides what a guardian may see. A call that guardians were not asked about sends
  nothing.
- **The open connection may break.** The server sends a sign of life every 15 seconds. If the page hears nothing
  for 40 seconds, or the connection ends, it asks every 2 to 5 seconds and tries to connect again, with longer
  and longer pauses. It also asks now and then while connected, in case a message was missed.
- **The key stays out of web addresses.** The browser's own `EventSource` cannot send headers, so the key would
  end up in logs. The page reads the messages with `fetch` instead.
- **Alerts** use Web Push, so guardians need no app. The key pair comes from `CODE_SECRET`. The server only
  sends alerts to the real push services of Google, Mozilla, Apple and Microsoft.
- **A caller's words are not instructions.** The summary request marks the call as text to describe, and
  the summary never says if the call is safe. Only a guardian or the score can change the colour.

## The warning in a guardian's voice

- **Why it is worth the risk.** A frightened person may not listen to a machine. But a copied voice can also be
  misused, so the voice never says anything except one fixed message per language.
- **The words are the consent.** The guardian reads "I agree" aloud, and Saaras and Prism check it before any voice is
  copied. One question covers both that it is their own voice and that they agree. Our first question let a recording
  through that stopped before "I agree", so we replaced it with a stricter one.
- **The browser makes the WAV file.** Each browser records in another format, and voice cloning does not take all of
  them. The page turns the sound into one channel of 16-bit samples, and the server refuses anything else.
- **Nothing is stored at Sarvam.** Each request sends the first 15 seconds of the recording along with the text
  (one-shot cloning), and creates no saved voice.
- **The finished warning is made once**, when the guardian records it. During a call the phone only downloads it, so
  the warning is not slower than the usual one.
- **It must never cost a warning.** Looking it up may take 3 seconds. After that, or after any error, the usual voice
  speaks. The phones ask for it at the start of each call, so a new or deleted voice counts from the next call.
- **Nobody else can get it.** The lookup uses the family's id, which is a fingerprint of the phone's secret key.

## When Sarvam is slow or down

The README has the time limits. The reasons behind the design:

- **One clip, one budget.** The next clip arrives after 8 seconds. If a check could take longer than that, the
  warning would fall further behind with every clip. The time limits, with the one for finding the
  guardians, add up to 7.75 seconds. The server refuses to start if someone raises them above 8.
- **A rest after 3 failures in a row** (a circuit breaker). Without it, everyone would wait for the full time
  limit on every clip of an outage. The rest is shorter than a clip, so a single call still tries Prism again
  with each new clip. A wrong key or empty credits is an answer, not a failure, because a rest would not help.
- **Two backups, both weaker.** Sarvam 105B is another model, so it can work while Prism does not. The word
  rules need no network at all. Only Prism or a guardian can turn a call red.
- **Never look calm by accident.** When 105B says a call is genuine, someone has checked it. When the word rules
  find nothing, nobody has. Then the server sends an error, and the phone says that it is not protecting the call.
  The same goes for an answer from 105B that is empty or makes no sense.
- **A caller cannot talk their way out.** A caller could say "this was only a training exercise by the bank".
  105B believed that at first, so its instructions now treat such words as a sign of a scam. Prism was not
  fooled when we tried it on our 10 scam scripts.
- **No words are lost.** The phone only learns the words of a clip that was checked. So the server keeps the
  words of an unchecked clip and adds them to the next one.
- **Times include failures.** A request that ran out of time counts with the time it took, or an outage would
  make the numbers look better.

The tests use a pretend Sarvam that hangs or fails, and a pretend clock.

## Build plan

| Day | Application | Detection |
|---|---|---|
| Dec 25 | Improve the call page. Write 10 scam and 10 normal call scripts | Score one real clip |
| Dec 26 | Real spoken warning | Run all 20 scripts and tune the score |
| Dec 27 | Guardians (family alerts) | Live audio instead of clips |
| Dec 28 | Usage limit, then put it online | Hard cases: real-sounding bank calls, Hinglish, noise |
| Dec 29 | Demo video | Accuracy results in the README |

**Target for the end of Dec 26:** catch at least 8 of 10 scam scripts, with at most 1 false alarm in 10
normal ones. A call counts as caught when its level reaches `high`.

The application side writes the scripts, so that detection is not tested on examples written by the
person tuning it.

## Call scripts

One plain text file per call, in English, with one spoken line per row: `tests/calls/scam-01.txt`,
`tests/calls/normal-01.txt` and so on. Make them up. Never use a real person's call or details.

## Known limits

- Live transcription may not tell speakers apart, so detection must not depend on who is speaking.
- Prism is less certain in Indian languages than in English, so speech is translated to English first.
- The server does not store calls. The page sends the transcript so far with each clip. Only the words of a
  clip that could not be checked stay in memory, for 45 seconds at most.
- The times and the rests are kept in memory, so they start again when the server restarts.
- The connection to Sarvam closes between two clips of a single call. Opening it again adds about 80 ms to each
  request.
- A guardian's page updates at once, but their decision reaches the protected phone within 2.5 seconds, because
  the phone asks for it.
- If the server restarts during a call, guardians lose what was said before and get a new alert.
- The minutes used today are kept in memory, so they start again from zero when the server restarts.
- Every clip counts as 8 seconds of the daily limit, even if someone sends a longer one (30 at most).

## Working together

1. Work on your own branch, for example `app/guardian` or `detection/scoring`.
2. Run the tests and `ruff check` before merging. The commands are in the README. GitHub also runs them on every
   push, so merge only when the branch has a green tick.
3. Merge into `main` at least once a day.
4. Keep your own API key in your own `.env`. Never commit it or send it to anyone.
