# Android app

Listens to a phone call on the same phone, so no second device is needed. A panel appears during a
call. The person turns on the speaker and presses one button. The panel turns green, amber or red, and
a spoken warning plays when the risk is high.

It sends 8-second clips to `POST /api/analyze` and gets the voice from `POST /api/warning`. The server
does not need any changes. The wording comes from `static/strings.json`.

**Status:** first version, tested on one phone (Xiaomi, Android 14).

## Why it is an accessibility service

Android mutes other apps during a call. An accessibility service that records in voice recognition mode
is not muted. On our test phone every other recording mode was silent. The app cannot read the screen.

## Build it

You need Android Studio (for its SDK), a JDK and Git Bash on Windows.

```bash
bash android/build.sh
```

This creates `android/scam-call-shield.apk`.

## Try it

1. Turn on USB debugging on the phone and plug it in.
2. Run `adb install android/scam-call-shield.apk`
3. Run `adb reverse tcp:8000 tcp:8000`, so the phone can reach the server on your computer.
4. Start the server with a real key. See the main README.
5. Open the app, allow the microphone, turn on Scam Call Shield in Accessibility and check the server.
6. Turn up the alarm volume. The spoken warning uses it.
7. Use "Try it without a call" first, then a real call with someone who agrees to be part of the test.

## Known limits

- The call must be on speaker.
- Only one real scam call has been tested. An ordinary call has not been tested yet.
- WhatsApp calls are not supported. The sound was very quiet in our first test.
- In India, Google Play Protect may block this app if the APK is opened from a chat or a browser,
  because scammers misuse accessibility services.
- It allows plain HTTP for testing. Remove `usesCleartextTraffic` once the server has HTTPS.
