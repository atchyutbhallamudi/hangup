# Android app

Listens to a phone call on the same phone, so no second device is needed. A shield appears on the right
edge during a call. The person turns on the speaker and taps it. A panel opens out of the shield and
turns blue, yellow or red, and a spoken warning plays when the risk is high.

The bars inside the shield show the real loudness of the call, about ten times a second, so a call the
app cannot hear looks flat. The panel can be hidden while the app keeps listening. It opens again by
itself when the call turns red or the app cannot check it. Red stays until the call ends.

It uses the live server at https://hangup.onrender.com unless another address is saved under "Advanced
settings". When a call starts it wakes the server, because a free server sleeps when nobody uses it. No
sound is sent before the person taps the shield.

On yellow, the panel can show which scam it could be and a safe sentence to say to the caller. On red, it
shows the scam's name and the newspaper that reported it. If a language needs more room, the panel leaves
out the reasons first, then the newspaper, and keeps the advice about money and codes. The names and
sentences come from the server's `scams.json`, so a new scam needs no new app.

Under "Guardians" on the setup screen, one or two family members can be linked with a QR code or a link.
When a call turns yellow, the panel opens and says that they can read it. Their answer shows up within a
few seconds, and "scam" turns the panel red. "Try it without a call" also alerts them if it turns yellow
or red, so tell them first. The main README explains the rules.

It sends 8-second clips to `POST /api/analyze` and gets the voice from `POST /api/warning`. The wording comes from `static/strings.json`, in 11 languages.

When a scam call has ended, a red card stays for two minutes with a button for each guardian who saved a phone number,
such as "Call Asha". It opens the phone's dialer, so the app needs no permission to make calls. The app gets the
guardians and the spoken warning at the start of every call. If that fails, it uses the last ones it had. This part is
new in version 0.9, and we have not tried it on a phone yet.

**Status:** early version. It caught scripted scams on real calls on two phones (Xiaomi with
Android 14, Oppo with Android 16).

## Why it is an accessibility service

Android mutes other apps during a call. An accessibility service that records in voice recognition mode
is not muted. On our test phone every other recording mode was silent. The app cannot read the screen.

## Build it

You need Android Studio (for its SDK), a JDK and Git Bash on Windows.

```bash
bash android/build.sh
```

This creates `android/hangup.apk`. If your SDK is not in the usual place, set `ANDROID_HOME` to
its folder first.

The first build makes a signing key, `android/app.keystore`. Android only installs an update signed with
the same key, so share that file privately with anyone else who builds the app. Never commit it.

| File | What it does |
|---|---|
| `ShieldService.java` | Listens, asks the server, decides what to show |
| `CallScreen.java` | Draws the shield and the panel over a call |
| `ShieldView.java` | The shield picture and its moving bars |
| `MainActivity.java` | The setup screen |
| `Style.java` | Colours and shapes |

## Install it

The computer is only needed to copy the app to the phone. After that the app runs by itself.

**With a cable:** turn on USB debugging in the phone's Developer options, plug it in, and run
`adb install -r android/hangup.apk`.

**Over Wi-Fi, on Android 11 or newer:** connect the phone and the computer to the same Wi-Fi. In Developer
options, turn on **Wireless debugging** and tap **Pair device with pairing code**. Then run these with the
addresses and the code that the phone shows. The second address is on the main Wireless debugging screen.

```bash
adb pair 192.168.1.5:37123
adb connect 192.168.1.5:41234
adb install -r android/hangup.apk
```

Turn debugging off again when you are done.

## Put a new version on the website

People download the app from https://hangup.onrender.com/app/. That file is `static/app/HangUp.apk`.

1. Raise `versionCode` and `versionName` in `AndroidManifest.xml`, and build the app.
2. Try it on a phone.
3. Copy `android/hangup.apk` to `static/app/HangUp.apk`. It must be signed with the same key as before, or phones refuse
   the update.
4. Change the version and the size in `static/app/index.html`. A test fails until they are right.

Version 0.9 is on the website, but we have not tried it on a phone yet.

## Try it

1. Open the app, allow the microphone, turn on HangUp in Accessibility and enter an access code.
2. Turn up the alarm volume. The spoken warning uses it.
3. Use "Try it without a call" first, then a real call with someone who agrees to be part of the test.

To test with a server on your own computer instead of the live one, keep the phone connected, start the
server with a real key (see the main README) and run `adb reverse tcp:8000 tcp:8000`. Under "Advanced
settings", save `http://127.0.0.1:8000` as the server address. Clear the box later to go back.

## Known limits

- The call must be on speaker.
- Guardians, and the names of scams, have not been tried on a real phone call yet.
- Ordinary calls have not been tested yet, so we do not know how often it raises a false alarm.
- WhatsApp calls have been tested on one phone only.
- A native speaker has not checked the wording in most languages yet.
- In India, Google Play Protect may block this app if the APK is opened from a chat or a browser,
  because scammers misuse accessibility services. Never ask people to switch that protection off. The page `/app/`
  offers the web page on a second phone instead.
- Plain HTTP only works for a test server on `127.0.0.1`. Any other address needs HTTPS.
