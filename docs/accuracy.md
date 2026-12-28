# How we tested the detection

The README has the results. This page explains how we got them, and what they cannot tell.

## The final test

- **The code was frozen first.** We tested the version that was live on December 28, 2026 (commit `7f3775e`), and
  changed nothing after seeing the results.
- **ICFD-31k:** 200 calls, picked at random from those we had never scored. 100 are scams: 34 plain ones, 33 subtle
  ones and 33 of types that the dataset keeps apart as "unseen". 100 are ordinary: 50 plain ones and 50 that sound like a
  scam but are not.
- **Short calls:** 50 scams and 50 ordinary calls of 2 to 5 sentences. A computer wrote them without seeing our code or
  our other calls. They are like the calls that people make up when they try the app.
- **Call by call, not line by line:** a call counts as red if it is red at any moment, because the app then says "Hang
  up now" and stays red.

| ICFD-31k calls | Red | Any warning |
|---|---|---|
| Plain scams | 32 of 34 | 34 of 34 |
| Subtle scams | 26 of 33 | 33 of 33 |
| New types of scam | 23 of 33 | 28 of 33 |
| Plain ordinary calls | 1 of 50 | 6 of 50 |
| Ordinary calls that sound like a scam | 4 of 50 | 15 of 50 |

With 100 calls each, chance plays a part. The real share of scams that turn red is probably between 72% and 87%, and of
ordinary calls between 2% and 11% (95% ranges).

## What we changed because of tests

- **"You won 15 lakh in our lottery" looked calm.** Prism was almost sure that it was a trick, but no other sign was
  there yet, and our sum talked the answer down. Now that answer alone is enough for a warning. On the 200 calls
  above, 67 scams and 4 ordinary calls would be red without this rule, and 81 and 5 are red with it.
- **Comparing calls with reported scams** came before that. On 320 earlier calls it raised the scams that turned red from
  66 to 111 of 160, and the false alarms from 5 to 7 of 160.
- **Letters are read in their own language.** Translated into English first, genuine ones looked more suspicious.

## What we tried and dropped

- **Weights learned from the dataset.** They gave "claims to be the police", "threatens" and "demands secrecy" no weight
  at all. Digital arrest calls depend on exactly these, so we set the weights by hand.
- **A small model trained on the dataset.** It did well there, but flagged about half of our own ordinary calls. It had
  learned how the dataset sounds. The authors of ICFD-31k report better results on
  their dataset than ours, with models that were trained on its calls.
- **Waiting for two clips that agree.** On those 320 calls it avoided 2 false alarms, but lost 15 scams.

## What these numbers cannot tell

- Every call was written by a computer or by us. Real scammers and real families talk differently.
- Only the 34 spoken calls went through speech recognition, on December 26. We scored those words again with the final
  version. The other calls were checked as text, without mishearing.
- We tuned on the scripts of the spoken calls, so that result is the weakest of all.
- The limits were tuned on other calls from ICFD-31k, so its results may be a little too good.
- The languages were tested with computer voices, not with people.

## Test it yourself

```powershell
.venv\Scripts\python -m tests.accuracy --every-line
.venv\Scripts\python -m tests.letter_accuracy
```

These use the 20 calls and 20 letters in this repo and a few Sarvam credits. We tuned on both, so both should come out
perfect. The calls of the final test are not in the repo: the terms of ICFD-31k do not clearly allow sharing them again.

For letters and complaints, see [letters.md](letters.md) and [stories.md](stories.md).
