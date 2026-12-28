package in.scamshield.app;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Talks to the HangUp server, and keeps the app's settings. */
final class Api {
    static final String DEFAULT_SERVER = "https://hangup.onrender.com";
    static final int WAKE_MS = 90_000; // a free server sleeps when idle, and needs about a minute to wake
    private static final String BOUNDARY = "hangup-clip";

    private Api() { }

    /** The server is working, but it refused this access code. */
    static final class Refused extends IOException {
        final String word; // the sentence in strings.json that explains it

        Refused(int status) {
            super("server answered " + status);
            word = status == 401 ? "codeWrong" : "limitReached";
        }
    }

    static SharedPreferences settings(Context context) {
        return context.getSharedPreferences("settings", Context.MODE_PRIVATE);
    }

    static String server(Context context) {
        return settings(context).getString("server", DEFAULT_SERVER);
    }

    /** An empty address means the usual server. */
    static void saveServer(Context context, String typed) {
        String address = typed.trim().replaceAll("/+$", "");
        SharedPreferences.Editor edit = settings(context).edit();
        (address.isEmpty() ? edit.remove("server") : edit.putString("server", address)).apply();
    }

    static String language(Context context) {
        return settings(context).getString("language", "hi-IN");
    }

    static String code(Context context) {
        return settings(context).getString("code", "");
    }

    /** A secret that only this phone knows. Whoever has it can add and remove its guardians. */
    private static synchronized String phoneKey(Context context) {
        String key = settings(context).getString("phoneKey", "");
        if (key.isEmpty()) {
            key = randomId(32);
            settings(context).edit().putString("phoneKey", key).apply();
        }
        return key;
    }

    static String randomId(int bytes) {
        byte[] random = new byte[bytes];
        new SecureRandom().nextBytes(random);
        StringBuilder text = new StringBuilder();
        for (byte part : random) text.append(String.format(Locale.ROOT, "%02x", part));
        return text.toString();
    }

    /** People may type small letters, or spaces between the parts. */
    static void saveCode(Context context, String typed) {
        String code = typed.toUpperCase(Locale.ROOT).replaceAll("[^A-Z0-9]+", "-").replaceAll("^-|-$", "");
        settings(context).edit().putString("code", code).apply();
    }

    /** The same wording as the web page, copied from static/strings.json when the app is built. */
    static JSONObject words(Context context) {
        try (InputStream in = context.getAssets().open("strings.json")) {
            return new JSONObject(readAll(in)).getJSONObject(language(context));
        } catch (IOException | JSONException error) {
            throw new IllegalStateException("strings.json is missing or broken", error);
        }
    }

    /**
     * The names of reported scams and the questions to ask, in every language. They come from the server
     * and not from the app, so a new scam needs no new app.
     */
    static JSONObject scams(Context context) throws IOException, JSONException {
        return send(open(context, "/scams.json"), null);
    }

    /** Has "mode" (live, mock or missing_key), "needs_code" and "guardians". */
    static JSONObject health(Context context) throws IOException, JSONException {
        HttpURLConnection connection = open(context, "/api/health");
        connection.setReadTimeout(WAKE_MS);
        return send(connection, null);
    }

    /** Throws Refused if the code is wrong or has no minutes left today. It uses no minutes. */
    static void checkCode(Context context) throws IOException, JSONException {
        send(open(context, "/api/code"), null);
    }

    /** The call id tells the guardians' phones which call this is. */
    static JSONObject analyze(Context context, byte[] wav, String history, String call)
            throws IOException, JSONException {
        ByteArrayOutputStream body = new ByteArrayOutputStream(wav.length + 1024);
        write(body, "--" + BOUNDARY + "\r\nContent-Disposition: form-data; name=\"history\"\r\n\r\n"
                + history + "\r\n--" + BOUNDARY
                + "\r\nContent-Disposition: form-data; name=\"call\"\r\n\r\n" + call + "\r\n--" + BOUNDARY
                + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"clip.wav\"\r\n"
                + "Content-Type: audio/wav\r\n\r\n");
        body.write(wav);
        write(body, "\r\n--" + BOUNDARY + "--\r\n");
        HttpURLConnection connection = open(context, "/api/analyze");
        connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + BOUNDARY);
        return send(connection, body.toByteArray());
    }

    static JSONObject warning(Context context) throws IOException, JSONException {
        return post(context, "/api/warning", new JSONObject().put("language", language(context)));
    }

    /** What the guardians said about this call: asked, fine, scam or nobody. Null if nobody was asked. */
    static JSONObject guardianAnswer(Context context, String call) throws IOException, JSONException {
        return send(open(context, "/api/calls/" + call), null).optJSONObject("guardians");
    }

    /** Wipes what the guardians could read. */
    static void endCall(Context context, String call) throws IOException, JSONException {
        post(context, "/api/calls/" + call + "/end", new JSONObject());
    }

    /** Each has "id", "name", "alerts" and "phone", which is empty if they did not give a number. */
    static JSONArray guardians(Context context) throws IOException, JSONException {
        JSONArray found = send(open(context, "/api/guardians"), null).getJSONArray("guardians");
        settings(context).edit().putString("guardians", found.toString()).apply();
        return found;
    }

    /** The guardians that this phone can call, as it last knew them, so this also works without internet. */
    static List<JSONObject> family(Context context) {
        List<JSONObject> people = new ArrayList<>();
        try {
            JSONArray known = new JSONArray(settings(context).getString("guardians", "[]"));
            for (int i = 0; i < known.length(); i++) {
                JSONObject person = known.getJSONObject(i);
                if (!person.optString("phone").isEmpty()) people.add(person);
            }
        } catch (JSONException error) {
            return new ArrayList<>();
        }
        return people;
    }

    /** Has "link", and "qr" as rows of 1 (dark) and 0. */
    static JSONObject invite(Context context, String name) throws IOException, JSONException {
        return post(context, "/api/guardians/invite", new JSONObject().put("name", name));
    }

    static void removeGuardian(Context context, String id) throws IOException, JSONException {
        HttpURLConnection connection = open(context, "/api/guardians/" + id);
        connection.setRequestMethod("DELETE");
        send(connection, null);
        // A saved warning may be in this person's voice. The next call gets a new one.
        File[] warnings = context.getCacheDir().listFiles((folder, name) -> name.startsWith("warning-"));
        if (warnings == null) return;
        for (File warning : warnings) {
            if (!warning.delete()) throw new IOException("could not delete the saved warning");
        }
    }

    private static JSONObject post(Context context, String path, JSONObject body) throws IOException, JSONException {
        HttpURLConnection connection = open(context, path);
        connection.setRequestProperty("Content-Type", "application/json");
        return send(connection, body.toString().getBytes(StandardCharsets.UTF_8));
    }

    private static HttpURLConnection open(Context context, String path) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(server(context) + path).openConnection();
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(30000);
        connection.setRequestProperty("X-Access-Code", code(context));
        connection.setRequestProperty("X-Phone-Key", phoneKey(context));
        return connection;
    }

    private static JSONObject send(HttpURLConnection connection, byte[] body) throws IOException, JSONException {
        try {
            if (body != null) {
                connection.setDoOutput(true);
                connection.setFixedLengthStreamingMode(body.length);
                try (OutputStream out = connection.getOutputStream()) {
                    out.write(body);
                }
            }
            int status = connection.getResponseCode();
            if (status == 401 || status == 429) throw new Refused(status);
            if (status != 200) throw new IOException("server answered " + status);
            try (InputStream in = connection.getInputStream()) {
                return new JSONObject(readAll(in));
            }
        } finally {
            connection.disconnect();
        }
    }

    private static void write(ByteArrayOutputStream out, String text) throws IOException {
        out.write(text.getBytes(StandardCharsets.UTF_8));
    }

    private static String readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] part = new byte[8192];
        for (int read = in.read(part); read > 0; read = in.read(part)) out.write(part, 0, read);
        return new String(out.toByteArray(), StandardCharsets.UTF_8);
    }
}
