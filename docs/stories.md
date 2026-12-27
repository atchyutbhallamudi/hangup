# Telling what happened

After a scam, people are frightened, and a form in English is the last thing they need. HangUp lets them
speak in their own language and drafts a complaint for 1930 or cybercrime.gov.in. HangUp sends nothing. The
family checks the draft and hands it in.

1. **Dictate** writes down what the person meant. "I sent forty five, no, fifty four thousand" becomes
   "I sent 54000".
2. The person can correct the text, or say more.
3. **Prism** answers what was lost: money, details such as an OTP, or nothing. That decides the first step on
   the screen, for example "Call 1930 now".
4. **Sarvam 105B** picks the facts out of the story and puts them into a form.
5. Our own code checks the facts and writes the complaint. A number that the person did not say is thrown
   away. Whatever is missing is listed, so that they can look for it. Their own words are always added at
   the end.
6. **Sarvam Translate** makes a copy in their language, so that they can check it.

## How well it works

A helper wrote 22 stories that were not used to build this, two in each of the 11 languages, with labels for
the right facts. Computer voices spoke them.

| Checked | Right |
|---|---|
| Money that was lost, or that none was | 22 of 22 |
| The scammer's phone number, or that none was said | 22 of 22 |
| What was lost: money, details or nothing | 21 of 22 |

In the one mistake, someone had shared their card number and PIN and still had their money, but the app said
"money". The advice is then to call 1930. We also read every complaint. In three of them it had guessed "UPI"
because a payment app was named, so we removed that line from the form.

Computer voices are clearer than a frightened person on an old phone, so expect more mistakes in real life.
Names are not checked by our code. That is why the person must read the draft.

## For the page

`POST /api/story/listen` takes a `file` of 30 seconds or less, like the clips of a call, and returns
`{"text": "..."}`. For a longer story, send several clips and put the texts together.

`POST /api/story/complaint` takes `{"text": "...", "language": "hi-IN"}`, with 4000 characters at most:

```json
{
  "lost": "money",
  "complaint": "To: Cyber Crime Police\nSubject: ...",
  "translation": "the same in Hindi, or empty",
  "missing": ["when", "transaction_id"]
}
```

- Both need an access code, and each counts as one clip.
- `lost` is `money`, `details`, `nothing` or `unclear`. **Show the words with that name first**, above the
  complaint, because calling 1930 cannot wait for a form.
- `missing` holds `when`, `amount_lost`, `bank`, `transaction_id` or `caller_number`. The words for them are
  `missingWhen`, `missingAmount`, `missingBank`, `missingTransaction` and `missingCaller`.
- Status 422 means `notHeard` for a clip and `notAStory` for a complaint. For any other error, show `problem`.
  It also says to call 1930.
- All words are in `static/scams.json` under `story`, in 11 languages. Show `privacy` before the person
  speaks, and `check` next to the draft.
- Let the person change the draft before they copy it.
