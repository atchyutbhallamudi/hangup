package in.scamshield.app;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

/** Talks to the HangUp server, and keeps the app's three settings. */
final class Api {
    static final String DEFAULT_SERVER = "http://127.0.0.1:8000";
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

    static String language(Context context) {
        return settings(context).getString("language", "hi-IN");
    }

    static String code(Context context) {
        return settings(context).getString("code", "");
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

    /** Has "mode" (live, mock or missing_key) and "needs_code". */
    static JSONObject health(Context context) throws IOException, JSONException {
        return send(open(context, "/api/health"), null);
    }

    /** Throws Refused if the code is wrong or has no minutes left today. It uses no minutes. */
    static void checkCode(Context context) throws IOException, JSONException {
        send(open(context, "/api/code"), null);
    }

    static JSONObject analyze(Context context, byte[] wav, String history) throws IOException, JSONException {
        ByteArrayOutputStream body = new ByteArrayOutputStream(wav.length + 1024);
        write(body, "--" + BOUNDARY + "\r\nContent-Disposition: form-data; name=\"history\"\r\n\r\n"
                + history + "\r\n--" + BOUNDARY
                + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"clip.wav\"\r\n"
                + "Content-Type: audio/wav\r\n\r\n");
        body.write(wav);
        write(body, "\r\n--" + BOUNDARY + "--\r\n");
        HttpURLConnection connection = open(context, "/api/analyze");
        connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + BOUNDARY);
        return send(connection, body.toByteArray());
    }

    static JSONObject warning(Context context) throws IOException, JSONException {
        HttpURLConnection connection = open(context, "/api/warning");
        connection.setRequestProperty("Content-Type", "application/json");
        String body = new JSONObject().put("language", language(context)).toString();
        return send(connection, body.getBytes(StandardCharsets.UTF_8));
    }

    private static HttpURLConnection open(Context context, String path) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(server(context) + path).openConnection();
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(30000);
        connection.setRequestProperty("X-Access-Code", code(context));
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
