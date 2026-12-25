package in.scamshield.app;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

/** One-time setup, done by a family member. During calls everything happens in ShieldService. */
public class MainActivity extends Activity {
    private static final int PAGE = Color.rgb(244, 246, 249);
    private static final int LINE = Color.rgb(227, 231, 238);
    private static final int SOFT = Color.rgb(90, 100, 114);
    private static final int SOFTER = Color.rgb(70, 80, 95);
    private static final String[][] LANGUAGES = {
        {"en-IN", "English"}, {"hi-IN", "हिन्दी"}, {"te-IN", "తెలుగు"}, {"ta-IN", "தமிழ்"},
        {"bn-IN", "বাংলা"}, {"gu-IN", "ગુજરાતી"}, {"kn-IN", "ಕನ್ನಡ"}, {"mr-IN", "मराठी"},
        {"pa-IN", "ਪੰਜਾਬੀ"}, {"ml-IN", "മലയാളം"}, {"od-IN", "ଓଡ଼ିଆ"},
    };

    private LinearLayout ready;
    private ShieldView shield;
    private TextView headline;
    private TextView explanation;
    private Row microphone;
    private Row service;
    private Row server;
    private Row code;
    private Row language;
    private Button practice;
    private TextView privacy;
    private LinearLayout advanced;
    private EditText address;
    private String serverProblem = "Checking..."; // empty once the server has answered properly
    private String codeProblem = ""; // empty if the access code works, or if none is needed
    private boolean needsCode;
    private int check; // increases on every check, so a slow old answer is ignored

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(PAGE);
        getWindow().setNavigationBarColor(PAGE);
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);

        LinearLayout page = column();
        page.setPadding(dp(18), dp(18), dp(18), dp(18));
        page.addView(readyCard(), below(0));

        LinearLayout steps = card();
        microphone = new Row(steps, "Microphone", v ->
                requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, 1));
        service = new Row(steps, "Shield", v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        server = new Row(steps, "Server", v -> {
            if (!serverProblem.isEmpty()) advanced.setVisibility(View.VISIBLE);
            checkServer();
        });
        code = new Row(steps, "Access code", v -> enterCode());
        page.addView(steps, below(14));

        LinearLayout choice = card();
        language = new Row(choice, "Warn in", v -> chooseLanguage());
        language.showChoice();
        page.addView(choice, below(14));

        practice = Style.wideButton(this, v -> {
            if (ShieldService.running != null) ShieldService.running.startPractice();
        });
        practice.setText("Try it without a call");
        page.addView(practice, below(14));

        privacy = text("While it is listening, the sound is sent to our server and Sarvam AI to be checked. "
                + "This app does not save it. It cannot read your screen.", 16, SOFTER);
        page.addView(privacy, below(14));

        TextView more = text("Advanced settings", 16, SOFTER);
        more.setGravity(Gravity.CENTER);
        more.setMinHeight(dp(48));
        more.setOnClickListener(v -> {
            advanced.setVisibility(advanced.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE);
            refresh();
        });
        page.addView(more, below(14));
        page.addView(advancedSettings(), below(0));

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(PAGE);
        scroll.addView(page);
        setContentView(scroll);
    }

    private View readyCard() {
        ready = new LinearLayout(this);
        ready.setGravity(Gravity.CENTER_VERTICAL);
        ready.setPadding(dp(20), dp(22), dp(20), dp(22));
        ready.setBackground(Style.round(this, Style.CALM, 28));
        shield = new ShieldView(this);
        ready.addView(shield, new LinearLayout.LayoutParams(dp(58), dp(64)));
        LinearLayout words = column();
        headline = Style.text(this, "", 26, 1.2f, Typeface.DEFAULT_BOLD, Style.INK);
        explanation = text("", 16, Style.INK);
        words.addView(headline, below(0));
        words.addView(explanation, below(4));
        LinearLayout.LayoutParams rest = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
        rest.leftMargin = dp(16);
        ready.addView(words, rest);
        return ready;
    }

    private View advancedSettings() {
        advanced = column();
        advanced.setVisibility(View.GONE);
        advanced.addView(text("Server address", 16, Style.INK), below(0));
        address = new EditText(this);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setSingleLine();
        address.setTextColor(Style.INK);
        address.setText(Api.server(this));
        address.setContentDescription("Server address");
        advanced.addView(address, below(0));
        Button save = Style.wideButton(this, v -> {
            String typed = address.getText().toString().trim().replaceAll("/+$", "");
            Api.settings(this).edit().putString("server", typed).apply();
            checkServer();
        });
        save.setText("Save and check the server");
        advanced.addView(save, below(8));
        return advanced;
    }

    @Override
    protected void onResume() {
        super.onResume();
        checkServer();
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        // After "Don't allow" twice, Android stops asking, so open this app's own settings instead.
        if (results.length > 0 && results[0] != PackageManager.PERMISSION_GRANTED
                && !shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) {
            startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.fromParts("package", getPackageName(), null)));
        }
        refresh();
    }

    private void refresh() {
        boolean allowed = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        boolean on = ShieldService.running != null;
        boolean connected = serverProblem.isEmpty();
        boolean coded = connected && codeProblem.isEmpty();
        microphone.show(allowed, allowed ? "Allowed" : "Allow");
        service.show(on, on ? "On" : "Turn on");
        server.show(connected, connected ? "Connected" : serverProblem);
        code.show(coded, !connected ? "Waiting for the server" : !coded ? codeProblem
                : needsCode ? Api.code(this).split("-")[0] : "Not needed");
        for (String[] choice : LANGUAGES) {
            if (choice[0].equals(Api.language(this))) language.value(choice[1], true);
        }

        boolean all = allowed && on && coded;
        ((GradientDrawable) ready.getBackground()).setColor(all ? Style.CALM : Style.CAREFUL);
        shield.show(all ? ShieldView.Mark.TICK : ShieldView.Mark.BANG, all ? Style.CALM_DEEP : Style.CAREFUL_INK);
        headline.setText(all ? "Ready for calls" : "Not ready yet");
        explanation.setText(all ? "During a call, tap the shield on the right."
                : !allowed ? "Allow the microphone first."
                : !on ? "Turn on the shield in Accessibility."
                : !connected ? "The server is not answering yet." : "Check the access code.");
        practice.setEnabled(allowed && on);
        practice.setAlpha(allowed && on ? 1 : 0.4f);
        // People should know where the sound goes before they allow the microphone.
        privacy.setVisibility(!allowed || advanced.getVisibility() == View.VISIBLE ? View.VISIBLE : View.GONE);
    }

    private void checkServer() {
        serverProblem = "Checking...";
        refresh();
        int mine = ++check;
        new Thread(() -> {
            String problem;
            String refusal = "";
            boolean asks = false;
            try {
                JSONObject health = Api.health(this);
                String mode = health.getString("mode");
                problem = mode.equals("live") ? "" : mode.equals("mock") ? "Practice mode" : "Needs a key";
                asks = health.optBoolean("needs_code");
                if (asks) Api.checkCode(this);
            } catch (Api.Refused refused) {
                problem = "";
                refusal = Api.code(this).isEmpty() ? "Enter it"
                        : refused.word.equals("codeWrong") ? "Does not work" : "No minutes left today";
            } catch (Exception error) {
                problem = "Not connected";
            }
            String serverFound = problem;
            String codeFound = refusal;
            boolean needed = asks;
            runOnUiThread(() -> {
                if (mine != check) return;
                serverProblem = serverFound;
                codeProblem = codeFound;
                needsCode = needed;
                refresh();
            });
        }).start();
    }

    private void enterCode() {
        EditText box = new EditText(this);
        box.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        box.setSingleLine();
        box.setTextColor(Style.INK);
        box.setText(Api.code(this));
        box.setContentDescription("Access code");
        LinearLayout space = column();
        space.setPadding(dp(20), dp(8), dp(20), 0);
        space.addView(box, below(0));
        new AlertDialog.Builder(this).setTitle("Access code").setView(space)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Save", (dialog, which) -> {
                    Api.saveCode(this, box.getText().toString());
                    checkServer();
                }).show();
    }

    private void chooseLanguage() {
        String[] names = new String[LANGUAGES.length];
        int chosen = 0;
        for (int i = 0; i < names.length; i++) {
            names[i] = LANGUAGES[i][1];
            if (LANGUAGES[i][0].equals(Api.language(this))) chosen = i;
        }
        new AlertDialog.Builder(this).setTitle("Warn in").setSingleChoiceItems(names, chosen, (dialog, which) -> {
            Api.settings(this).edit().putString("language", LANGUAGES[which][0]).apply();
            dialog.dismiss();
            refresh();
        }).show();
    }

    /** One line in a white card: an icon, a name and a value. Tapping it does what the value says. */
    private final class Row {
        private final LinearLayout view = new LinearLayout(MainActivity.this);
        private final ImageView icon = new ImageView(MainActivity.this);
        private final TextView name;
        private final TextView value = text("", 16, SOFT);

        Row(LinearLayout card, String label, View.OnClickListener action) {
            if (card.getChildCount() > 0) {
                View line = new View(MainActivity.this);
                line.setBackgroundColor(LINE);
                LinearLayout.LayoutParams thin = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1));
                thin.setMargins(dp(18), 0, dp(18), 0);
                card.addView(line, thin);
            }
            name = text(label, 18, Style.INK);
            view.setGravity(Gravity.CENTER_VERTICAL);
            view.setMinimumHeight(dp(60));
            view.setPadding(dp(18), dp(6), dp(18), dp(6));
            view.addView(icon, new LinearLayout.LayoutParams(dp(26), dp(26)));
            LinearLayout.LayoutParams rest = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
            rest.setMargins(dp(14), 0, dp(14), 0);
            view.addView(name, rest);
            view.addView(value);
            view.setOnClickListener(action);
            card.addView(view);
        }

        /** For a row that opens a list: an arrow at the end instead of a tick at the start. */
        void showChoice() {
            view.removeView(icon);
            LinearLayout.LayoutParams end = new LinearLayout.LayoutParams(dp(26), dp(26));
            end.leftMargin = dp(14);
            view.addView(icon, end);
            ((LinearLayout.LayoutParams) name.getLayoutParams()).leftMargin = 0;
            icon.setImageResource(R.drawable.choose);
            icon.setImageTintList(ColorStateList.valueOf(Style.CALM_DEEP));
        }

        void show(boolean done, String text) {
            icon.setImageResource(done ? R.drawable.done : R.drawable.todo);
            icon.setImageTintList(ColorStateList.valueOf(done ? Style.CALM_DEEP : SOFT));
            value(text, !done);
        }

        void value(String text, boolean strong) {
            value.setText(text);
            value.setTextColor(strong ? Style.INK : SOFT);
            value.setTypeface(strong ? Style.MEDIUM : Typeface.DEFAULT);
        }
    }

    private LinearLayout card() {
        LinearLayout view = column();
        view.setBackground(Style.round(this, Color.WHITE, 22));
        return view;
    }

    private LinearLayout column() {
        LinearLayout view = new LinearLayout(this);
        view.setOrientation(LinearLayout.VERTICAL);
        return view;
    }

    private LinearLayout.LayoutParams below(int gap) {
        LinearLayout.LayoutParams place = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        place.topMargin = dp(gap);
        return place;
    }

    private TextView text(String text, float size, int colour) {
        return Style.text(this, text, size, 1.35f, Typeface.DEFAULT, colour);
    }

    private int dp(float size) {
        return Style.dp(this, size);
    }
}
