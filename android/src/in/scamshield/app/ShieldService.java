package in.scamshield.app;

import android.accessibilityservice.AccessibilityService;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.content.pm.ServiceInfo;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.util.Base64;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Shows a panel during phone calls, listens while the call is on speaker, and warns about scams.
 * Android lets an accessibility service hear a call, but only in voice recognition mode.
 */
public class ShieldService extends AccessibilityService {
    static final String TAG = "ScamShield";
    static volatile ShieldService running;

    private static final int RATE = 16000;
    private static final int CLIP_BYTES = RATE * 2 * 8; // 8 seconds
    private static final int QUIET_CLIPS = 2;
    private static final int CALL_ENDED_SECONDS = 3; // a short gap must not clear a red warning
    private static final long DAY = 24L * 60 * 60 * 1000;
    private static final int GREY = Color.rgb(38, 50, 76);
    private static final int GREEN = Color.rgb(27, 94, 32);
    private static final int AMBER = Color.rgb(138, 84, 0);
    private static final int RED = Color.rgb(176, 0, 32);

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService sender = Executors.newSingleThreadExecutor(); // clips stay in order
    private AudioManager audio;
    private LinearLayout panel;
    private TextView headline;
    private TextView detail;
    private Button button;
    private JSONObject words;
    private boolean inCall;
    private int gone;
    private boolean practice;

    private volatile int session; // increases on every start and stop, so late answers are ignored
    private volatile boolean listening;
    private volatile boolean speaking;
    private String transcript = "";
    private String level = "low";
    private volatile boolean alarmed; // once red, the panel stays red until the call ends
    private volatile boolean warned; // the spoken warning has played
    private int quiet;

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
            practice = false;
            showPanel();
        } else if (!now && inCall && !practice) {
            stop();
            hidePanel();
        }
        inCall = now;
        ui.postDelayed(this::watchForCalls, 1000);
    }

    /** Lets the family try the app without a call. */
    void startPractice() {
        practice = true;
        showPanel();
        start();
    }

    private void start() {
        session++;
        transcript = "";
        level = "low";
        quiet = 0;
        listening = true;
        goForeground();
        if (!alarmed) paint(GREY, word("listening"), "");
        button.setText(word("stop"));
        int mine = session;
        sender.execute(() -> prepare(mine));
        new Thread(() -> listen(mine)).start();
    }

    private void stop() {
        session++;
        listening = false;
        stopForeground(true);
        if (button != null) button.setText(word("start"));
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
                if (!alarmed) paint(AMBER, word("notProtected"), word("micLost"));
            });
        } finally {
            if (recorder != null) recorder.release();
        }
    }

    /** Checks the server and gets the spoken warning before it is needed. */
    private void prepare(int mine) {
        try {
            if (Api.mode(this).equals("missing_key")) throw new IOException("the server has no key");
        } catch (IOException | JSONException error) {
            Log.w(TAG, "server check failed: " + error.getClass().getSimpleName());
            showNotProtected(mine);
            return;
        }
        try {
            File file = warningFile();
            if (file.lastModified() < System.currentTimeMillis() - DAY) fetchWarning(file);
        } catch (IOException | JSONException error) {
            Log.w(TAG, "spoken warning not ready yet: " + error.getClass().getSimpleName());
        }
    }

    private void analyse(byte[] sound, int mine) {
        if (mine != session) return;
        long began = SystemClock.elapsedRealtime();
        try {
            JSONObject answer = Api.analyze(this, wav(sound), transcript);
            if (mine != session) return;
            transcript = answer.getString("transcript");
            quiet = answer.getString("text").isEmpty() ? quiet + 1 : 0;
            JSONObject risk = answer.getJSONObject("risk");
            level = risk.getString("level");
            // Never log what was said, only the result and how long it took.
            Log.i(TAG, (audio.getMode() == AudioManager.MODE_IN_COMMUNICATION ? "internet" : "other")
                    + " clip, loudness " + loudness(sound) + ", words heard " + (quiet == 0)
                    + ", answered in " + (SystemClock.elapsedRealtime() - began) + " ms, "
                    + level + " " + risk.getDouble("score"));
            JSONArray reasons = risk.getJSONArray("reasons");
            String found = level;
            boolean silent = quiet >= QUIET_CLIPS;
            boolean first = found.equals("high") && !alarmed;
            if (first) alarmed = true;
            ui.post(() -> {
                if (mine != session) return;
                showRisk(found, silent, reasons);
                if (first) vibrate();
            });
        } catch (IOException | JSONException error) {
            Log.w(TAG, "clip failed: " + error.getClass().getSimpleName() + " " + error.getMessage());
            showNotProtected(mine);
        }
        // If the spoken warning failed last time, this tries again.
        if (alarmed && !warned && mine == session) speakWarning(mine);
    }

    /** The big text must never suggest a call is being checked when it is not. */
    private void showNotProtected(int mine) {
        ui.post(() -> {
            if (mine == session && !alarmed) paint(AMBER, word("notProtected"), word("problem"));
        });
    }

    private void showRisk(String level, boolean silent, JSONArray reasons) {
        if (alarmed && !level.equals("high")) return;
        if (level.equals("low")) {
            paint(silent ? GREY : GREEN, word("low"), silent ? word("cannotHear") : "");
            return;
        }
        StringBuilder lines = new StringBuilder();
        JSONArray advice = words.optJSONArray(level + "Advice");
        for (int i = 0; advice != null && i < advice.length(); i++) {
            lines.append(i == 0 ? "" : "\n").append("• ").append(advice.optString(i));
        }
        JSONObject names = words.optJSONObject("reasons");
        for (int i = 0; names != null && i < reasons.length(); i++) {
            lines.append(i == 0 ? "\n\n" + word("reasonsTitle") + "\n" : "\n")
                    .append(names.optString(reasons.optString(i), reasons.optString(i)));
        }
        paint(level.equals("high") ? RED : AMBER, word(level), lines.toString());
    }

    private File warningFile() {
        return new File(getCacheDir(), "warning-" + Api.language(this) + ".wav");
    }

    /** Returns false if the server has no voice, which is normal in practice mode. */
    private boolean fetchWarning(File file) throws IOException, JSONException {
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

    private void showPanel() {
        alarmed = false;
        warned = false;
        words = Api.words(this);
        if (panel == null) {
            headline = new TextView(this);
            headline.setTextColor(Color.WHITE);
            headline.setTextSize(26);
            detail = new TextView(this);
            detail.setTextColor(Color.WHITE);
            detail.setTextSize(19);
            button = new Button(this);
            button.setTextSize(22);
            button.setMinHeight(160);
            button.setOnClickListener(v -> {
                if (!listening) {
                    start();
                    return;
                }
                stop();
                if (practice) hidePanel();
            });
            panel = new LinearLayout(this);
            panel.setOrientation(LinearLayout.VERTICAL);
            panel.setPadding(40, 32, 40, 32);
            panel.addView(headline);
            panel.addView(detail);
            panel.addView(button);
            WindowManager.LayoutParams place = new WindowManager.LayoutParams(
                    WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
                    PixelFormat.TRANSLUCENT);
            place.gravity = Gravity.TOP;
            place.y = 80;
            windows().addView(panel, place);
        }
        JSONArray steps = words.optJSONArray("steps");
        paint(GREY, word("idle"), steps == null ? "" : steps.optString(0));
        button.setText(word("start"));
    }

    private void hidePanel() {
        if (panel != null) windows().removeView(panel);
        panel = null;
    }

    private void paint(int colour, String title, String text) {
        if (panel == null) return;
        panel.setBackgroundColor(colour);
        Log.i(TAG, "panel shows: " + title); // our own wording, never the call
        headline.setText(title);
        detail.setText(text);
        detail.setVisibility(text.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private String word(String key) {
        return words.optString(key, key);
    }

    private WindowManager windows() {
        return (WindowManager) getSystemService(Context.WINDOW_SERVICE);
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
                    .setSmallIcon(R.drawable.icon).setContentTitle(word("status")).build();
            if (Build.VERSION.SDK_INT >= 30) {
                startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            } else {
                startForeground(1, notification);
            }
        } catch (RuntimeException error) {
            Log.w(TAG, "no foreground service: " + error.getClass().getSimpleName());
        }
    }

    private static int loudness(byte[] sound) {
        ByteBuffer samples = ByteBuffer.wrap(sound).order(ByteOrder.LITTLE_ENDIAN);
        double sum = 0;
        while (samples.remaining() > 1) {
            double value = samples.getShort();
            sum += value * value;
        }
        return (int) Math.sqrt(sum / (sound.length / 2.0));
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
        session++;
        listening = false;
        hidePanel();
        sender.shutdownNow();
        super.onDestroy();
    }
}
