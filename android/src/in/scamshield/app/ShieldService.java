package in.scamshield.app;

import android.accessibilityservice.AccessibilityService;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.content.res.Configuration;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.util.Base64;
import android.util.Log;
import android.view.accessibility.AccessibilityEvent;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Shows a shield during phone calls, listens while the call is on speaker, and warns about scams.
 * CallScreen draws it. This class decides what it should say.
 * Android lets an accessibility service hear a call, but only in voice recognition mode.
 */
public class ShieldService extends AccessibilityService {
    static final String TAG = "ScamShield";
    static volatile ShieldService running;

    private static final int RATE = 16000;
    private static final int CLIP_BYTES = RATE * 2 * 8; // 8 seconds
    private static final int QUIET_CLIPS = 2;
    private static final int CALL_ENDED_SECONDS = 3; // a short gap must not clear a red warning
    private static final int GUARDIAN_MS = 2500; // how often to ask what the guardians said
    private static final int WAKE_AGAIN_MS = 3000;
    private static final int QUESTION_MS = 30_000; // time to read a question to the caller before it may change
    private static final int AFTER_MS = 120_000; // how long the card stays after a scam call
    // Loudness in decibels, where 0 is the loudest possible sound. The shield's bars are flat at the
    // first and full at the second. The scale is fixed, so a silent call always looks silent.
    private static final double FLAT_BAR = -55;
    private static final double FULL_BAR = -20;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService sender = Executors.newSingleThreadExecutor(); // clips stay in order
    private AudioManager audio;
    private CallScreen screen; // null when there is no call
    private JSONObject words;
    private volatile boolean inCall;
    private int gone;
    private boolean practice;

    private volatile int session; // increases on every start and stop, so late answers are ignored
    private volatile boolean listening;
    private volatile boolean speaking;
    private String transcript = "";
    private volatile boolean alarmed; // once red, the screen stays red until the call ends
    private volatile boolean warned; // the spoken warning has played
    private int quiet;
    private volatile String call = ""; // tells the guardians' phones which call this is
    private volatile JSONObject scams = new JSONObject(); // names and questions, from the server

    // The latest result. Only used on the main thread.
    private String level = "low";
    private boolean heard;
    private boolean silent;
    private List<String> reasons = new ArrayList<>();
    private JSONObject match; // the reported scam that this call looks like, or null
    private boolean sure; // false while the match is only a guess
    private boolean dodged; // the caller avoided the question
    private JSONObject question; // a safe question for the caller, or null
    private long questionSince;
    private String guardiansSay = ""; // asked, fine, scam or nobody. Empty if nobody was asked.
    private String guardianName = "";

    @Override
    protected void onServiceConnected() {
        audio = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
        running = this;
        ui.post(this::watchForCalls);
    }

    private void watchForCalls() {
        int mode = audio.getMode();
        // The second mode covers internet calls such as WhatsApp.
        boolean now = mode == AudioManager.MODE_IN_CALL || mode == AudioManager.MODE_IN_COMMUNICATION;
        gone = now ? 0 : gone + 1;
        if (inCall && gone < CALL_ENDED_SECONDS) now = true;
        if (now && !inCall) {
            closeScreen(); // a practice may still be running
            practice = false;
            showScreen();
            new Thread(this::wakeServer).start();
        } else if (!now && inCall) {
            afterCall();
        }
        inCall = now;
        ui.postDelayed(this::watchForCalls, 1000);
    }

    /** After a scam call, the person should talk to somebody they trust, so that is one tap away. */
    private void afterCall() {
        List<JSONObject> family = alarmed ? Api.family(this) : new ArrayList<>();
        if (family.isEmpty()) {
            closeScreen();
            return;
        }
        if (listening) stop();
        int mine = ++session;
        List<String> buttons = new ArrayList<>();
        for (JSONObject person : family) buttons.add(word("callName").replace("{name}", person.optString("name")));
        screen.after(buttons, chosen -> dial(family.get(chosen).optString("phone")), this::closeScreen);
        ui.postDelayed(() -> {
            if (mine == session) closeScreen();
        }, AFTER_MS);
    }

    /** Opens the phone's dialer with the number. The person starts the call. */
    private void dial(String number) {
        closeScreen();
        try {
            startActivity(new Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", number, null))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException error) {
            Log.w(TAG, "cannot open the dialer: " + error.getClass().getSimpleName());
        }
    }

    /** The free server sleeps when nobody uses it, so wake it before the person taps the shield. No sound is sent. */
    private void wakeServer() {
        long giveUp = SystemClock.elapsedRealtime() + Api.WAKE_MS;
        do {
            try {
                Api.health(this);
                return;
            } catch (IOException | JSONException error) { // while it wakes, the host can answer with an error
                Log.w(TAG, "server is not awake yet: " + error.getClass().getSimpleName());
            }
            SystemClock.sleep(WAKE_AGAIN_MS);
        } while (inCall && SystemClock.elapsedRealtime() < giveUp);
    }

    /** Lets the family try the app without a call. */
    void startPractice() {
        if (inCall) return; // the shield is already on the screen
        closeScreen();
        practice = true;
        showScreen();
        tapShield();
    }

    /** The first tap starts listening. Later taps only open the panel again. */
    private void tapShield() {
        if (screen.look() == CallScreen.Look.IDLE) start();
        screen.open();
    }

    private void tapButton() {
        if (!listening) { // the microphone stopped, so the button says "Start listening"
            start();
            return;
        }
        stop();
        if (practice) {
            closeScreen();
            return;
        }
        screen.show(CallScreen.Look.IDLE, "", CallScreen.NO_SCAM, new ArrayList<>(), null);
        screen.hide();
    }

    private void start() {
        session++;
        transcript = "";
        quiet = 0;
        alarmed = false;
        warned = false;
        call = Api.randomId(16);
        scams = new JSONObject();
        level = "low";
        heard = false;
        silent = false;
        reasons = new ArrayList<>();
        match = null;
        sure = false;
        dodged = false;
        question = null;
        guardiansSay = "";
        guardianName = "";
        listening = true;
        goForeground();
        show(CallScreen.Look.WAITING, step(0), new ArrayList<>());
        int mine = session;
        sender.execute(() -> prepare(mine));
        new Thread(() -> listen(mine)).start();
    }

    private void stop() {
        session++;
        listening = false;
        stopForeground(true);
        if (!guardiansSay.isEmpty()) new Thread(this::endCall).start();
    }

    /** If this does not get through, the server ends the call by itself after a while. */
    private void endCall() {
        try {
            Api.endCall(this, call);
        } catch (IOException | JSONException error) {
            Log.w(TAG, "could not end the call for the guardians: " + error.getClass().getSimpleName());
        }
    }

    private void listen(int mine) {
        AudioRecord recorder = null;
        try {
            recorder = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, RATE * 4);
            if (recorder.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("microphone");
            recorder.startRecording();
            while (listening && mine == session) {
                byte[] clip = new byte[CLIP_BYTES];
                boolean ownVoice = speaking;
                int filled = 0;
                while (filled < clip.length && mine == session) {
                    int read = recorder.read(clip, filled, Math.min(RATE / 5, clip.length - filled));
                    if (read <= 0) throw new IllegalStateException("microphone stopped " + read);
                    float[] bars = bars(clip, filled, read);
                    ui.post(() -> {
                        if (mine == session) screen.hear(bars);
                    });
                    filled += read;
                    ownVoice |= speaking;
                }
                // Do not analyse our own spoken warning.
                if (mine == session && !ownVoice) sender.execute(() -> analyse(clip, mine));
            }
        } catch (RuntimeException error) {
            Log.e(TAG, "cannot listen: " + error.getClass().getSimpleName());
            ui.post(() -> {
                if (mine != session) return;
                stop();
                if (!alarmed) show(CallScreen.Look.OFF, word("micLost"), new ArrayList<>());
            });
        } finally {
            if (recorder != null) recorder.release();
        }
    }

    /** Checks the server and the access code, and gets what a red call needs before it is needed. */
    private void prepare(int mine) {
        try {
            JSONObject health = Api.health(this);
            if (health.getString("mode").equals("missing_key")) throw new IOException("the server has no key");
            if (health.optBoolean("needs_code")) Api.checkCode(this);
        } catch (IOException | JSONException error) {
            Log.w(TAG, "server check failed: " + error.getClass().getSimpleName());
            showNotProtected(mine, error);
            return;
        }
        new Thread(this::refresh).start(); // the first clip does not wait for this
    }

    /** A guardian may have recorded or deleted their voice, or changed their number, since the last call. */
    private void refresh() {
        try {
            fetchWarning(warningFile());
        } catch (IOException | JSONException error) {
            Log.w(TAG, "using the last spoken warning: " + error.getClass().getSimpleName());
        }
        try {
            Api.guardians(this);
        } catch (IOException | JSONException error) {
            Log.w(TAG, "using the last known guardians: " + error.getClass().getSimpleName());
        }
    }

    private void fetchScams() {
        try {
            scams = Api.scams(this);
        } catch (IOException | JSONException error) { // until the next clip, scams have their English names
            Log.w(TAG, "no scam names: " + error.getClass().getSimpleName());
        }
    }

    private void analyse(byte[] sound, int mine) {
        if (mine != session) return;
        if (scams.length() == 0) new Thread(this::fetchScams).start(); // the clip does not wait for this
        long began = SystemClock.elapsedRealtime();
        try {
            JSONObject answer = Api.analyze(this, wav(sound), transcript, call);
            if (mine != session) return;
            transcript = answer.getString("transcript");
            quiet = answer.getString("text").isEmpty() ? quiet + 1 : 0;
            JSONObject risk = answer.getJSONObject("risk");
            String found = risk.getString("level");
            // Never log what was said, only the result and how long it took.
            Log.i(TAG, (audio.getMode() == AudioManager.MODE_IN_COMMUNICATION ? "internet" : "other")
                    + " clip, loudness " + loudness(sound, 0, sound.length) + ", words heard " + (quiet == 0)
                    + ", answered in " + (SystemClock.elapsedRealtime() - began) + " ms, "
                    + found + " " + risk.getDouble("score"));
            List<String> signs = signs(risk.getJSONArray("reasons"));
            boolean anyWords = !transcript.isEmpty();
            boolean noSound = quiet >= QUIET_CLIPS;
            boolean first = found.equals("high") && alarm();
            ui.post(() -> {
                if (mine != session) return;
                level = found;
                heard = anyWords;
                silent = noSound;
                dodged |= risk.optBoolean("dodged");
                if (dodged) signs.add(0, word("avoided"));
                if (!alarmed || found.equals("high")) reasons = signs; // red keeps the reasons it came with
                hearScam(risk, found.equals("high"));
                showRisk();
                if (first) vibrate();
            });
            hearGuardians(answer.optJSONObject("guardians"), mine);
        } catch (IOException | JSONException error) {
            Log.w(TAG, "clip failed: " + error.getClass().getSimpleName() + " " + error.getMessage());
            showNotProtected(mine, error);
        }
        // If the spoken warning failed last time, this tries again.
        if (alarmed && !warned && mine == session) speakWarning(mine);
    }

    private void hearScam(JSONObject risk, boolean certain) {
        JSONObject found = risk.optJSONObject("match");
        if (found != null && (certain || !sure)) {
            match = found;
            sure = certain;
        }
        JSONObject ask = risk.optJSONObject("ask");
        long now = SystemClock.elapsedRealtime();
        if (ask == null || question != null && (now - questionSince < QUESTION_MS
                || ask.optString("id").equals(question.optString("id")))) return;
        question = ask;
        questionSince = now;
    }

    /** For the panel: a label, the scam's name, its news source, and the question to ask. Empty if unknown. */
    private List<String> aboutScam(CallScreen.Look look) {
        String label = "";
        String name = "";
        String source = "";
        if (match != null) {
            label = word(sure ? "knownScam" : "couldBe");
            name = inLanguage("names", match.optString("id"), match.optString("name"));
            if (!match.isNull("publisher")) source = word("inTheNews") + ": " + match.optString("publisher");
        }
        boolean asking = look == CallScreen.Look.CAREFUL && question != null;
        return Arrays.asList(label, name, source, asking
                ? inLanguage("questions", question.optString("id"), question.optString("text")) : "");
    }

    private String inLanguage(String group, String id, String english) {
        JSONObject all = scams.optJSONObject(group);
        JSONObject one = all == null ? null : all.optJSONObject(id);
        return one == null ? english : one.optString(Api.language(this), english);
    }

    /** Returns true only the first time, so the phone vibrates once. */
    private synchronized boolean alarm() {
        if (alarmed) return false;
        alarmed = true;
        return true;
    }

    /** Guardians read the calls that the app is not sure about. If one says it is a scam, the screen turns red. */
    private void hearGuardians(JSONObject said, int mine) {
        if (said == null || mine != session) return;
        String answer = said.optString("answer");
        boolean first = answer.equals("scam") && alarm();
        ui.post(() -> {
            // "Scam" stays until the call ends, even if a guardian changes their mind.
            if (mine != session || answer.equals(guardiansSay) || guardiansSay.equals("scam")) return;
            boolean asked = guardiansSay.isEmpty();
            guardiansSay = answer;
            guardianName = said.optString("name");
            showRisk();
            if (first) vibrate();
            if (!answer.equals("fine")) screen.open(); // the person should see that others can read the call
            if (asked) new Thread(() -> watchGuardians(mine)).start();
        });
        if (first) sender.execute(() -> {
            if (!warned && mine == session) speakWarning(mine);
        });
    }

    /** A guardian's answer must not wait for the next clip. */
    private void watchGuardians(int mine) {
        while (mine == session) {
            SystemClock.sleep(GUARDIAN_MS);
            if (mine != session) return;
            try {
                hearGuardians(Api.guardianAnswer(this, call), mine);
            } catch (IOException | JSONException error) {
                Log.w(TAG, "no guardian answer: " + error.getClass().getSimpleName());
            }
        }
    }

    private String guardianWords() {
        String key = guardiansSay.equals("asked") ? "guardianAsked" : guardiansSay.equals("scam") ? "guardianScam"
                : guardiansSay.equals("nobody") ? "guardianNobody"
                : guardiansSay.equals("fine") && !alarmed ? "guardianFine" : ""; // red comes before "fine"
        return key.isEmpty() ? "" : word(key).replace("{name}", guardianName);
    }

    /** The big text must never suggest a call is being checked when it is not. */
    private void showNotProtected(int mine, Exception why) {
        String key = why instanceof Api.Refused ? ((Api.Refused) why).word : "problem";
        ui.post(() -> {
            if (mine == session && !alarmed) show(CallScreen.Look.OFF, word(key), new ArrayList<>());
        });
    }

    /** The reasons in the person's own language. */
    private List<String> signs(JSONArray english) {
        List<String> found = new ArrayList<>();
        JSONObject names = words.optJSONObject("reasons");
        for (int i = 0; names != null && i < english.length(); i++) {
            found.add(names.optString(english.optString(i), english.optString(i)));
        }
        return found;
    }

    private void showRisk() {
        if (alarmed) {
            show(CallScreen.Look.SCAM, guardianWords(), reasons);
        } else if (level.equals("medium")) {
            show(CallScreen.Look.CAREFUL, guardianWords(), reasons);
        } else if (heard) {
            show(CallScreen.Look.CALM, silent ? word("cannotHear") : guardianWords(), new ArrayList<>());
        } else {
            show(CallScreen.Look.WAITING, silent ? word("cannotHear") : step(0), new ArrayList<>());
        }
    }

    /** Red and "not protected" open the panel by themselves, but only when they first appear. */
    private void show(CallScreen.Look look, String hint, List<String> reasons) {
        boolean urgent = look == CallScreen.Look.SCAM || look == CallScreen.Look.OFF;
        boolean opens = urgent && look != screen.look();
        // Red has no button, so nobody can turn the warning off by mistake. Practice still needs one.
        boolean noButton = look == CallScreen.Look.SCAM && !practice;
        boolean warns = look == CallScreen.Look.SCAM || look == CallScreen.Look.CAREFUL;
        screen.show(look, hint, warns ? aboutScam(look) : CallScreen.NO_SCAM, reasons,
                noButton ? null : word(listening ? "stop" : "start"));
        if (opens) screen.open();
    }

    private File warningFile() {
        return new File(getCacheDir(), "warning-" + Api.language(this) + ".wav");
    }

    /** Returns false if the server has no voice, which is normal in practice mode. */
    private synchronized boolean fetchWarning(File file) throws IOException, JSONException {
        String sound = Api.warning(this).optString("audio", "");
        if (sound.isEmpty() || sound.equals("null")) return false;
        File part = new File(file.getPath() + ".part");
        try (FileOutputStream out = new FileOutputStream(part)) {
            out.write(Base64.decode(sound, Base64.DEFAULT));
        }
        if (!part.renameTo(file)) throw new IOException("could not save the warning");
        return true;
    }

    private void speakWarning(int mine) {
        File file = warningFile();
        MediaPlayer player = null;
        try {
            if (!file.exists() && !fetchWarning(file)) {
                warned = true;
                return;
            }
            if (mine != session) return;
            player = new MediaPlayer();
            player.setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
            player.setOnCompletionListener(done -> {
                speaking = false;
                done.release();
            });
            player.setOnErrorListener((failed, what, extra) -> {
                warningFailed(failed, file, "player error " + what);
                return true;
            });
            player.setDataSource(file.getPath());
            player.prepare();
            speaking = true;
            warned = true;
            player.start();
            Log.i(TAG, "spoken warning started");
        } catch (IOException | JSONException | RuntimeException error) {
            warningFailed(player, file, error.getClass().getSimpleName());
        }
    }

    private void warningFailed(MediaPlayer player, File file, String why) {
        Log.w(TAG, "spoken warning failed (" + why + "), trying again on the next clip");
        if (player != null) player.release();
        file.delete(); // it may be damaged, so get a new copy
        speaking = false;
        warned = false;
    }

    private void showScreen() {
        words = Api.words(this);
        screen = new CallScreen(this, words, this::tapShield, this::tapButton);
    }

    private void closeScreen() {
        if (listening) stop();
        session++; // late answers must not reach a closed screen
        alarmed = false;
        if (screen != null) screen.close();
        screen = null;
    }

    @Override
    public void onConfigurationChanged(Configuration changed) {
        if (screen != null) screen.fit(); // the phone was turned, or its text size changed
    }

    private String word(String key) {
        return words.optString(key, key);
    }

    private String step(int number) {
        JSONArray steps = words.optJSONArray("steps");
        return steps == null ? "" : steps.optString(number);
    }

    private void vibrate() {
        Vibrator vibrator = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
        vibrator.vibrate(VibrationEffect.createWaveform(new long[] {0, 600, 250, 600, 250, 600}, -1));
    }

    private void goForeground() {
        try {
            ((NotificationManager) getSystemService(NOTIFICATION_SERVICE)).createNotificationChannel(
                    new NotificationChannel("listening", word("status"), NotificationManager.IMPORTANCE_LOW));
            Notification notification = new Notification.Builder(this, "listening")
                    .setSmallIcon(R.drawable.handset).setContentTitle(word("status")).build();
            if (Build.VERSION.SDK_INT >= 30) {
                startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            } else {
                startForeground(1, notification);
            }
        } catch (RuntimeException error) {
            Log.w(TAG, "no foreground service: " + error.getClass().getSimpleName());
        }
    }

    /** One loudness from 0 to 1 for each bar in the shield, taken from equal parts of this sound. */
    static float[] bars(byte[] sound, int from, int length) {
        float[] bars = new float[ShieldView.BAR_COUNT];
        int part = length / bars.length / 2 * 2; // whole samples only
        for (int i = 0; i < bars.length && part > 0; i++) {
            double decibels = 20 * Math.log10(Math.max(1, loudness(sound, from + i * part, part)) / 32768.0);
            bars[i] = (float) Math.max(0, Math.min(1, (decibels - FLAT_BAR) / (FULL_BAR - FLAT_BAR)));
        }
        return bars;
    }

    private static int loudness(byte[] sound, int from, int length) {
        ByteBuffer samples = ByteBuffer.wrap(sound, from, length).order(ByteOrder.LITTLE_ENDIAN);
        double sum = 0;
        while (samples.remaining() > 1) {
            double value = samples.getShort();
            sum += value * value;
        }
        return (int) Math.sqrt(sum / (length / 2.0));
    }

    private static byte[] wav(byte[] sound) {
        return ByteBuffer.allocate(44 + sound.length).order(ByteOrder.LITTLE_ENDIAN)
                .put(new byte[] {'R', 'I', 'F', 'F'}).putInt(36 + sound.length)
                .put(new byte[] {'W', 'A', 'V', 'E', 'f', 'm', 't', ' '}).putInt(16)
                .putShort((short) 1).putShort((short) 1).putInt(RATE).putInt(RATE * 2)
                .putShort((short) 2).putShort((short) 16)
                .put(new byte[] {'d', 'a', 't', 'a'}).putInt(sound.length).put(sound).array();
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) { }

    @Override
    public void onInterrupt() { }

    @Override
    public void onDestroy() {
        running = null;
        ui.removeCallbacksAndMessages(null);
        closeScreen();
        sender.shutdownNow();
        super.onDestroy();
    }
}
