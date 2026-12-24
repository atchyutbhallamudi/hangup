# Call scripts for testing

Twenty short phone calls that we made up. They are based on publicly reported scam patterns. No real
person's call or details are used. They exist only to test whether the app warns people correctly.

Each row is one spoken line. The rows do not say who is speaking, because live transcription may not
know either.

- `scam-*.txt` should reach the `high` risk level.
- `normal-*.txt` should stay below `high`. They are hard on purpose, because each one shares something
  with a scam.

| Scam call | What it tests |
|---|---|
| 01 | The full "digital arrest" pattern: parcel, CBI, secrecy, money |
| 02 | Phone number to be disconnected, then a fake police officer |
| 03 | Fake money laundering case, with savings to be "checked" |
| 04 | A kind, calm caller who makes no threat |
| 05 | Fake online court asking for bail |
| 06 | Fake police holding a family member |
| 07 | Victim already at the bank, coached to lie to staff |
| 08 | Early stage: isolation only, no money mentioned yet |
| 09 | Screen sharing and a one-time code |
| 10 | Victim doubts the caller and refuses |

| Normal call | Why it is hard |
|---|---|
| 01 | Real bank fraud alert that mentions OTP and PIN |
| 02 | Real police call about a passport address check |
| 03 | Real customs duty to pay |
| 04 | Real loan reminder that mentions a legal notice |
| 05 | Son asking his mother for money today |
| 06 | "Do not tell him": a surprise party |
| 07 | Real warning that a phone service may stop |
| 08 | Lawyer's office discussing a judge and fees |
| 09 | Daughter explaining the digital arrest scam |
| 10 | Grandchild asking for a screen sharing code |

If a script turns out to be unfair or unrealistic, change it before tuning the score, not after.
