package in.scamshield.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;

/** One-time setup, done by a family member. During calls everything happens in ShieldService. */
public class MainActivity extends Activity {
    private static final String[][] LANGUAGES = {
        {"hi-IN", "हिन्दी"}, {"en-IN", "English"}, {"bn-IN", "বাংলা"}, {"gu-IN", "ગુજરાતી"},
        {"kn-IN", "ಕನ್ನಡ"}, {"ml-IN", "മലയാളം"}, {"mr-IN", "मराठी"}, {"od-IN", "ଓଡ଼ିଆ"},
        {"pa-IN", "ਪੰਜਾਬੀ"}, {"ta-IN", "தமிழ்"}, {"te-IN", "తెలుగు"},
    };
    private Button microphone;
    private Button service;
    private Button practice;
    private TextView result;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(48, 96, 48, 48);

        page.addView(label("Scam Call Shield", 28));
        page.addView(label("Set this up once for your family member. After that, a panel appears during "
                + "phone calls. They turn the speaker on and press one button.\n", 17));

        page.addView(label("Warn them in", 17));
        RadioGroup languages = new RadioGroup(this);
        for (int i = 0; i < LANGUAGES.length; i++) {
            RadioButton choice = new RadioButton(this);
            choice.setId(i + 1);
            choice.setText(LANGUAGES[i][1]);
            choice.setTextSize(19);
            choice.setChecked(LANGUAGES[i][0].equals(Api.language(this)));
            languages.addView(choice);
        }
        languages.setOnCheckedChangeListener((group, id) ->
                Api.settings(this).edit().putString("language", LANGUAGES[id - 1][0]).apply());
        page.addView(languages);

        microphone = button("", v -> requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, 1));
        service = button("", v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        practice = button("Try it without a call", v -> {
            if (ShieldService.running != null) ShieldService.running.startPractice();
        });
        page.addView(microphone);
        page.addView(service);
        page.addView(practice);

        page.addView(label("\nServer address", 17));
        EditText address = new EditText(this);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setText(Api.server(this));
        page.addView(address);
        result = label("", 17);
        page.addView(button("Save and check the server", v -> {
            String text = address.getText().toString().trim().replaceAll("/+$", "");
            Api.settings(this).edit().putString("server", text).apply();
            checkServer();
        }));
        page.addView(result);
        page.addView(label("\nWhile it is listening, the sound is sent to our server and Sarvam AI to be "
                + "checked. This app does not save it. It cannot read your screen.", 15));

        ScrollView scroll = new ScrollView(this);
        scroll.addView(page);
        setContentView(scroll);
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        refresh();
    }

    private void refresh() {
        boolean allowed = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        boolean on = ShieldService.running != null;
        microphone.setText(allowed ? "✓ Microphone allowed" : "1. Allow the microphone");
        microphone.setEnabled(!allowed);
        service.setText(on ? "✓ Scam Call Shield is on" : "2. Turn on Scam Call Shield in Accessibility");
        practice.setEnabled(allowed && on);
    }

    private void checkServer() {
        result.setText("Checking...");
        new Thread(() -> {
            String message;
            try {
                String mode = Api.mode(this);
                message = mode.equals("live") ? "✓ Connected" : "Connected, but the server is in " + mode + " mode";
            } catch (Exception error) {
                message = "Cannot reach the server (" + error.getClass().getSimpleName() + ")";
            }
            String shown = message;
            runOnUiThread(() -> result.setText(shown));
        }).start();
    }

    private TextView label(String text, int size) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        return view;
    }

    private Button button(String text, View.OnClickListener action) {
        Button view = new Button(this);
        view.setText(text);
        view.setTextSize(18);
        view.setAllCaps(false);
        view.setOnClickListener(action);
        return view;
    }
}
