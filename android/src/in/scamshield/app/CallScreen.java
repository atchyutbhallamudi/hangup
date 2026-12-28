package in.scamshield.app;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.annotation.SuppressLint;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.graphics.text.LineBreaker;
import android.os.Build;
import android.text.Layout;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewAnimationUtils;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.view.WindowManager;
import android.view.animation.PathInterpolator;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.function.IntConsumer;

/**
 * Everything drawn over a call: a shield on the right edge, and a panel that opens out of it.
 * Each is its own small window, so the phone's call buttons keep working. Use it on the main thread.
 */
final class CallScreen {
    /** What the panel says. The colours for each one come from the design. */
    enum Look {
        IDLE(Style.SHADE, Color.WHITE, Style.INK, Style.CALM, ShieldView.Mark.TICK),
        WAITING(Style.CALM, Style.INK, Style.INK, Style.CALM, ShieldView.Mark.BARS),
        CALM(Style.CALM, Style.INK, Style.INK, Style.CALM, ShieldView.Mark.BARS),
        CAREFUL(Style.CAREFUL, Style.CAREFUL_INK, Style.CAREFUL_INK, Style.CAREFUL_DEEP, ShieldView.Mark.BANG),
        SCAM(Style.SCAM, Color.WHITE, Style.SCAM_DEEP, Style.SCAM_DEEP, ShieldView.Mark.BANG),
        ENDED(Style.SCAM, Color.WHITE, Color.WHITE, Style.SCAM_DEEP, ShieldView.Mark.BANG),
        OFF(Style.CAREFUL, Style.CAREFUL_INK, Style.CAREFUL_INK, Style.CAREFUL_DEEP, ShieldView.Mark.BANG);

        final int back;
        final int ink;
        final int button;
        final int signs;
        final ShieldView.Mark mark;

        Look(int back, int ink, int button, int signs, ShieldView.Mark mark) {
            this.back = back;
            this.ink = ink;
            this.button = button;
            this.signs = signs;
            this.mark = mark;
        }
    }

    /** No reported scam and no question. See show(). */
    static final List<String> NO_SCAM = Arrays.asList("", "", "", "");

    private static final int SIDE = 10;
    private static final int PANEL_TOP = 40;
    private static final int TAB_TOP = 196;
    private static final int TAB_WIDTH = 80;
    private static final int WIDEST_TAB = 140;
    private static final int TAB_PADDING = 16;
    private static final int PADDING = 18;
    private static final int MOST_SIGNS = 3;
    // The panel must stop above the phone's own call buttons. The design allows 512dp on a screen
    // 760dp high, which leaves 248dp for the buttons. A shorter phone still needs those 248dp.
    private static final int LOWEST = 512;
    private static final int CALL_BUTTONS = 248;
    private static final float SMALLEST_TITLE = 26;
    private static final float SMALLEST_TAB_TEXT = 10;
    private static final float SMALLEST_SHRINK = 0.6f;
    private static final float EASY_SHRINK = 0.85f; // below this, a guessed name is not worth smaller text
    private static final int OPEN_MS = 500;
    private static final int CLOSE_MS = 380;
    private static final int FADE_MS = 250;
    private static final int FLASH_MS = 500;
    private static final int FLASH_DELAY_MS = 450;

    private final Context context;
    private final WindowManager windows;
    private final JSONObject words;

    private final FrameLayout tabWindow;
    private final LinearLayout tab;
    private final ShieldView tabShield;
    private final TextView tabText;

    private final FrameLayout panelWindow;
    private final WindowManager.LayoutParams panelPlace;
    private final LinearLayout panel;
    private final ShieldView panelShield;
    private final TextView status;
    private final ImageView chevron;
    private final TextView title;
    private final TextView hint;
    private final LinearLayout about;
    private final TextView scamLabel;
    private final TextView scamName;
    private final TextView scamSource;
    private final LinearLayout ask;
    private final TextView askLabel;
    private final TextView question;
    private final LinearLayout advice;
    private final LinearLayout signs;
    private final Button act;
    private final LinearLayout calls; // to the family, after a scam call

    private final Runnable flash = this::flash;
    private List<Object> shown;
    private Look look = Look.IDLE;
    private boolean open;
    private float titleSize = 28;
    private float shrink = 1;
    private Animator circle;

    CallScreen(Context context, JSONObject words, Runnable tapShield, Runnable tapButton) {
        this.context = context;
        this.words = words;
        windows = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);

        tabShield = new ShieldView(context);
        tabText = text(14, 1.2f, Style.MEDIUM);
        tabText.setGravity(Gravity.CENTER);
        tab = column();
        tab.setGravity(Gravity.CENTER);
        tab.setMinimumHeight(dp(104));
        tab.setPadding(dp(10), dp(12), dp(6), dp(12));
        GradientDrawable edge = Style.round(context, Style.SHADE, 0);
        float round = dp(26);
        edge.setCornerRadii(new float[] {round, round, 0, 0, 0, 0, round, round});
        tab.setBackground(edge);
        tab.addView(tabShield, new LinearLayout.LayoutParams(dp(44), dp(48)));
        tab.addView(tabText, below(6));
        tab.setOnClickListener(v -> tapShield.run());
        tabWindow = new FrameLayout(context);
        tabWindow.addView(tab, new FrameLayout.LayoutParams(dp(TAB_WIDTH), ViewGroup.LayoutParams.WRAP_CONTENT));

        panelShield = new ShieldView(context);
        status = text(16, 1.25f, Style.MEDIUM);
        chevron = new ImageView(context);
        chevron.setImageResource(R.drawable.hide);
        chevron.setScaleType(ImageView.ScaleType.CENTER);
        chevron.setContentDescription("Hide the panel");
        chevron.setOnClickListener(v -> hide());
        LinearLayout top = new LinearLayout(context);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.addView(panelShield, new LinearLayout.LayoutParams(dp(34), dp(37)));
        LinearLayout.LayoutParams middle = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
        middle.setMargins(dp(10), 0, dp(10), 0);
        top.addView(status, middle);
        top.addView(chevron, new LinearLayout.LayoutParams(dp(48), dp(48)));

        title = text(28, 1.2f, Typeface.DEFAULT_BOLD);
        title.setBreakStrategy(LineBreaker.BREAK_STRATEGY_BALANCED);
        title.setHyphenationFrequency(Layout.HYPHENATION_FREQUENCY_NONE);
        hint = text(18, 1.4f, Typeface.DEFAULT);
        about = column();
        scamLabel = text(16, 1.35f, Typeface.DEFAULT);
        scamName = text(20, 1.3f, Typeface.DEFAULT_BOLD);
        scamSource = text(15, 1.35f, Typeface.DEFAULT);
        about.addView(scamLabel, below(0));
        about.addView(scamName, below(0));
        about.addView(scamSource, below(2));
        ask = column();
        askLabel = text(16, 1.35f, Typeface.DEFAULT);
        askLabel.setText(word("sayThis"));
        question = text(20, 1.3f, Typeface.DEFAULT_BOLD);
        question.setPadding(dp(14), dp(10), dp(14), dp(10));
        // A speech bubble, because these are words for the person to say.
        GradientDrawable bubble = Style.round(context, Color.WHITE, 0);
        float corner = dp(12);
        float sharp = dp(3);
        bubble.setCornerRadii(new float[] {corner, corner, corner, corner, corner, corner, sharp, sharp});
        question.setBackground(bubble);
        ask.addView(askLabel, below(0));
        ask.addView(question, below(4));
        advice = column();
        signs = column();
        signs.setPadding(dp(14), dp(12), dp(14), dp(12));
        signs.setBackground(Style.round(context, Style.CAREFUL_DEEP, 10));
        act = Style.wideButton(context, v -> tapButton.run());
        act.setTag(new float[] {20, 1.2f});
        calls = column();
        calls.setVisibility(View.GONE);

        panel = column();
        // The chevron needs a full 48dp to touch, so the top row takes 6dp from the space around it.
        panel.setPadding(dp(PADDING), dp(PADDING - 6), dp(PADDING), dp(PADDING));
        panel.setClipToPadding(false);
        panel.setBackground(Style.round(context, Style.CALM, 16));
        panel.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        LinearLayout.LayoutParams wide = below(0);
        wide.rightMargin = dp(-8);
        panel.addView(top, wide);
        panel.addView(title, below(6));
        panel.addView(hint, below(10));
        panel.addView(about, below(12));
        panel.addView(ask, below(12));
        panel.addView(advice, below(12));
        panel.addView(signs, below(14));
        panel.addView(act, below(16));
        panel.addView(calls, below(8));
        panelWindow = new FrameLayout(context);
        panelWindow.addView(panel, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        panelWindow.setVisibility(View.GONE);

        WindowManager.LayoutParams tabPlace = place(ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.RIGHT);
        tabPlace.y = dp(TAB_TOP);
        panelPlace = place(ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        show(Look.IDLE, "", NO_SCAM, new ArrayList<>(), null);
        windows.addView(tabWindow, tabPlace);
        windows.addView(panelWindow, panelPlace);
    }

    void close() {
        panel.removeCallbacks(flash);
        windows.removeView(tabWindow);
        windows.removeView(panelWindow);
    }

    Look look() {
        return look;
    }

    /**
     * Changes the words and colours. It never opens or closes the panel. A null button hides it.
     * The scam has a label, a name, a news source and a question for the caller. Empty ones are left out.
     */
    void show(Look next, String hintText, List<String> scam, List<String> found, String button) {
        // Every clip brings an answer, mostly the same one. Redrawing it would make a screen reader repeat it.
        List<Object> content = Arrays.asList(next, hintText, scam, found, button);
        if (content.equals(shown)) return;
        shown = content;
        Look before = look;
        look = next;
        tabText.setText(next == Look.IDLE ? word("check") : next == Look.CAREFUL ? word("medium")
                : next == Look.SCAM ? list("highAdvice").get(0) : next == Look.OFF ? word("notProtected") : "");
        tabText.setVisibility(tabText.length() == 0 ? View.GONE : View.VISIBLE);
        tabText.setTextColor(next.ink);
        fitTab();
        tab.setContentDescription(next == Look.IDLE ? word("check") : word("status") + ". " + tabText.getText());
        tabShield.show(next.mark, next.ink);
        fade(tab, next.back);
        if (next == Look.IDLE) return; // the panel is closed or closing, so leave its words alone

        boolean red = next == Look.SCAM || next == Look.ENDED;
        List<String> steps = next == Look.CAREFUL ? list("mediumAdvice")
                : red ? list("highAdvice") : new ArrayList<>();
        String hangUp = red ? steps.remove(0) : "";
        String big = next == Look.WAITING ? word("listening") : next == Look.CAREFUL ? word("medium")
                : next == Look.SCAM ? hangUp : next == Look.ENDED ? word("high")
                : next == Look.OFF ? word("notProtected") : word("low");
        // A yellow call can have a lot to say, so its title then moves up next to the shield.
        boolean busy = next == Look.CAREFUL && !(scam.get(1).isEmpty() && scam.get(3).isEmpty());
        status.setText(busy ? big : next == Look.SCAM ? word("high") : next == Look.OFF
                || next == Look.ENDED ? "HangUp" : word("status"));
        status.setTypeface(busy ? Typeface.DEFAULT_BOLD : Style.MEDIUM);
        status.setTag(new float[] {busy ? 22 : 16, 1.25f});
        title.setText(big);
        title.setVisibility(busy ? View.GONE : View.VISIBLE);
        act.setMinHeight(dp(busy ? 48 : 60));
        hint.setText(hintText);
        hint.setVisibility(hintText.isEmpty() ? View.GONE : View.VISIBLE);
        scamLabel.setText(scam.get(0));
        scamLabel.setVisibility(busy ? View.GONE : View.VISIBLE);
        scamName.setText(busy && !scam.get(1).isEmpty() ? scam.get(0) + ": " + scam.get(1) : scam.get(1));
        scamName.setTag(new float[] {busy ? 17 : 20, 1.3f});
        scamSource.setText(scam.get(2));
        question.setText(scam.get(3));
        if (question.length() > 0) steps.add(0, word("ifTheyRefuse"));
        for (TextView view : new TextView[] {status, title, hint, scamLabel, scamName, scamSource, askLabel}) {
            view.setTextColor(next.ink);
        }
        chevron.setImageTintList(ColorStateList.valueOf(next.ink));
        panelShield.show(next.mark, next.ink);

        advice.removeAllViews();
        for (String step : steps) {
            TextView line = red ? text(21, 1.35f, Style.MEDIUM) : text(19, 1.35f, Typeface.DEFAULT);
            line.setText(step);
            line.setTextColor(next.ink);
            advice.addView(line, below(advice.getChildCount() == 0 ? 0 : 8));
        }
        advice.setVisibility(steps.isEmpty() ? View.GONE : View.VISIBLE);
        showSigns(found);
        ((GradientDrawable) signs.getBackground()).setColor(next.signs);
        act.setText(button);
        act.setVisibility(button == null ? View.GONE : View.VISIBLE);
        Style.paintButton(act, next.button);

        fade(panel, next.back);
        fit();
        if (open && next == Look.SCAM && before != Look.SCAM) panel.postDelayed(flash, FLASH_DELAY_MS);
        Log.i(ShieldService.TAG, "panel shows: " + big); // our own wording, never the call
    }

    /** When a scam call is over: what to remember, and a button to call each guardian. It can be closed. */
    void after(List<String> buttons, IntConsumer tapped, Runnable close) {
        show(Look.ENDED, "", NO_SCAM, new ArrayList<>(), null);
        chevron.setOnClickListener(v -> close.run());
        for (int i = 0; i < buttons.size(); i++) {
            int chosen = i;
            Button button = Style.wideButton(context, v -> tapped.accept(chosen));
            button.setTag(new float[] {20, 1.2f});
            button.setText(buttons.get(i));
            Style.paintButton(button, look.button);
            calls.addView(button, below(8));
        }
        calls.setVisibility(View.VISIBLE);
        fit();
        open();
    }

    /** One real loudness per bar, about ten times a second. */
    void hear(float[] loudness) {
        tabShield.hear(loudness);
        panelShield.hear(loudness);
    }

    /** Opens the panel as a circle that grows out of the shield. */
    void open() {
        if (open) return;
        open = true;
        panelWindow.setVisibility(View.VISIBLE);
        tab.animate().translationX(tab.getLayoutParams().width).setDuration(FADE_MS)
                .withEndAction(() -> tabWindow.setVisibility(open ? View.GONE : View.VISIBLE));
        panel.getViewTreeObserver().addOnPreDrawListener(new ViewTreeObserver.OnPreDrawListener() {
            @Override
            public boolean onPreDraw() {
                panel.getViewTreeObserver().removeOnPreDrawListener(this);
                if (open) reveal(true);
                return true;
            }
        });
        panel.invalidate(); // if it was still closing, nothing else would draw it again
        if (look == Look.SCAM) panel.postDelayed(flash, FLASH_DELAY_MS);
    }

    /** Shrinks the panel back into the shield. Listening goes on. */
    void hide() {
        if (!open) return;
        open = false;
        panel.removeCallbacks(flash);
        tabWindow.setVisibility(View.VISIBLE);
        tab.animate().translationX(0).setDuration(FADE_MS).withEndAction(null);
        reveal(false);
    }

    private void reveal(boolean out) {
        if (circle != null) circle.cancel();
        circle = null;
        // Without this the panel still appears, only without the movement.
        if (!panel.isAttachedToWindow() || panel.getWidth() == 0) {
            if (!out) panelWindow.setVisibility(View.GONE);
            return;
        }
        int x = panel.getWidth();
        int y = dp(TAB_TOP) + tabShield.getTop() + tabShield.getHeight() / 2 - panelPlace.y;
        float far = (float) Math.hypot(x, Math.max(y, panel.getHeight() - y));
        circle = ViewAnimationUtils.createCircularReveal(panel, x, y, out ? 0 : far, out ? far : 0);
        circle.setDuration(out ? OPEN_MS : CLOSE_MS);
        circle.setInterpolator(new PathInterpolator(0.2f, 0.8f, 0.2f, 1));
        circle.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (!open) panelWindow.setVisibility(View.GONE);
            }
        });
        circle.start();
    }

    /**
     * Long languages: shrink the title to two lines, then leave out what matters least, so the panel
     * never reaches the phone's own call buttons. The reasons go first, then the news source, then "ask
     * your family" while there is a question to ask. If it still does not fit, all the text shrinks a
     * little, and a guessed name goes before the text gets hard to read.
     */
    void fit() {
        Point screen = new Point();
        windows.getDefaultDisplay().getRealSize(screen);
        int width = screen.x - 2 * dp(SIDE);
        int top = Math.max(dp(PANEL_TOP), statusBar());
        boolean sideways = screen.x > screen.y; // the call buttons are not below the panel then
        int lowest = sideways ? screen.y : Math.min(dp(LOWEST), screen.y - dp(CALL_BUTTONS));
        int room = lowest - top;

        about.setVisibility(scamName.length() == 0 ? View.GONE : View.VISIBLE);
        scamSource.setVisibility(scamSource.length() == 0 ? View.GONE : View.VISIBLE);
        boolean asking = question.length() > 0;
        ask.setVisibility(asking ? View.VISIBLE : View.GONE);
        View last = advice.getChildAt(advice.getChildCount() - 1);
        if (last != null) last.setVisibility(View.VISIBLE);

        shrink = 1;
        resize(panel);
        titleSize = look == Look.SCAM ? 44 : 28;
        sizeTitle();
        while (title.getVisibility() == View.VISIBLE && titleSize > SMALLEST_TITLE && titleTooBig(width)) {
            titleSize -= 2;
            sizeTitle();
        }
        while (signs.getChildCount() > 0 && height(width) > room) {
            signs.removeViewAt(signs.getChildCount() - 1);
            if (signs.getChildCount() == 1) signs.removeAllViews(); // only the heading is left
            signs.setVisibility(signs.getChildCount() == 0 ? View.GONE : View.VISIBLE);
        }
        if (height(width) > room) scamSource.setVisibility(View.GONE);
        if (asking && height(width) > room) last.setVisibility(View.GONE);
        while (height(width) > room && shrink > SMALLEST_SHRINK) {
            shrink -= 0.05f;
            if (shrink < EASY_SHRINK && look == Look.CAREFUL && about.getVisibility() == View.VISIBLE) {
                about.setVisibility(View.GONE);
                shrink = 1;
            }
            resize(panel);
            sizeTitle();
        }

        panelPlace.width = width;
        panelPlace.height = Math.min(height(width), room);
        panelPlace.y = top;
        // The window has a parent as soon as it is added, even before it is first drawn.
        if (panelWindow.getParent() != null) windows.updateViewLayout(panelWindow, panelPlace);
        float unit = context.getResources().getDisplayMetrics().density;
        Log.i(ShieldService.TAG, String.format(java.util.Locale.ROOT,
                "panel %.0f to %.0f dp, limit %.0f, screen %.0f, title %.0f, reasons %d, name %b, shrink %.2f",
                top / unit, (top + panelPlace.height) / unit, lowest / unit, screen.y / unit, titleSize,
                Math.max(0, signs.getChildCount() - 1), about.getVisibility() == View.VISIBLE, shrink));
    }

    private int height(int width) {
        panel.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        return panel.getMeasuredHeight();
    }

    private boolean titleTooBig(int width) {
        height(width);
        return title.getLineCount() > 2 || wordTooWide(title, width - 2 * dp(PADDING));
    }

    private void sizeTitle() {
        Style.size(title, titleSize * shrink, look == Look.SCAM ? 1.08f : 1.2f);
    }

    /** Long words, such as in Malayalam, make the shield wider first, and only then the text smaller. */
    private void fitTab() {
        float size = 14;
        Style.size(tabText, size, 1.2f);
        int width = dp(TAB_WIDTH - TAB_PADDING);
        while (width < dp(WIDEST_TAB - TAB_PADDING) && wordTooWide(tabText, width)) width += dp(2);
        while (size > SMALLEST_TAB_TEXT && wordTooWide(tabText, width)) {
            Style.size(tabText, size -= 0.5f, 1.2f);
        }
        // Very large system text: a wider shield is better than a word cut in two.
        int half = context.getResources().getDisplayMetrics().widthPixels / 2;
        while (width < half && wordTooWide(tabText, width)) width += dp(2);
        ViewGroup.LayoutParams place = tab.getLayoutParams();
        place.width = width + dp(TAB_PADDING);
        tab.setLayoutParams(place);
        if (tabText.length() > 0) {
            float unit = context.getResources().getDisplayMetrics().density;
            Log.i(ShieldService.TAG, "shield " + Math.round(place.width / unit)
                    + " dp wide, text " + size + " sp: " + tabText.getText());
        }
    }

    /** Android would break such a word in the middle. */
    private static boolean wordTooWide(TextView view, int width) {
        for (String word : view.getText().toString().split("\\s+")) {
            if (view.getPaint().measureText(word) > width) return true;
        }
        return false;
    }

    /** Applies the current shrink to every text that remembers its own size. */
    private void resize(ViewGroup group) {
        for (int i = 0; i < group.getChildCount(); i++) {
            View child = group.getChildAt(i);
            if (child instanceof ViewGroup) resize((ViewGroup) child);
            else if (child.getTag() instanceof float[]) {
                float[] size = (float[]) child.getTag();
                Style.size((TextView) child, size[0] * shrink, size[1]);
            }
        }
    }

    private void showSigns(List<String> found) {
        signs.removeAllViews();
        signs.setVisibility(found.isEmpty() ? View.GONE : View.VISIBLE);
        if (found.isEmpty()) return;
        TextView heading = text(16, 1.35f, Style.MEDIUM);
        heading.setText(word("reasonsTitle"));
        heading.setTextColor(look.ink);
        signs.addView(heading, below(0));
        for (String sign : found.subList(0, Math.min(MOST_SIGNS, found.size()))) {
            TextView line = text(16, 1.35f, Typeface.DEFAULT);
            line.setText(sign);
            line.setTextColor(look.ink);
            LayerDrawable bar = new LayerDrawable(new Drawable[] {new ColorDrawable(look.ink)});
            bar.setLayerWidth(0, dp(3));
            bar.setLayerGravity(0, Gravity.LEFT | Gravity.FILL_VERTICAL);
            line.setBackground(bar);
            line.setPadding(dp(15), 0, 0, 0);
            signs.addView(line, below(4));
        }
    }

    private void flash() {
        if (!open || look != Look.SCAM) return;
        ValueAnimator pulse = colour(panel, Style.SCAM, Style.SCAM_BRIGHT, Style.SCAM);
        pulse.setDuration(FLASH_MS);
        pulse.setRepeatCount(1);
        pulse.start();
    }

    private void fade(View view, int next) {
        int now = ((GradientDrawable) view.getBackground()).getColor().getDefaultColor();
        boolean pulsing = view == panel && look == Look.SCAM && view.getTag() instanceof ValueAnimator
                && ((ValueAnimator) view.getTag()).isRunning();
        if (now == next || pulsing) return;
        colour(view, now, next).setDuration(FADE_MS).start();
    }

    /** Each view runs one colour change at a time. */
    private ValueAnimator colour(View view, int... colours) {
        if (view.getTag() instanceof ValueAnimator) ((ValueAnimator) view.getTag()).cancel();
        GradientDrawable shape = (GradientDrawable) view.getBackground();
        ValueAnimator change = ValueAnimator.ofArgb(colours);
        change.addUpdateListener(step -> shape.setColor((int) step.getAnimatedValue()));
        view.setTag(change);
        return change;
    }

    private WindowManager.LayoutParams place(int width, int gravity) {
        WindowManager.LayoutParams place = new WindowManager.LayoutParams(
                width, ViewGroup.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED,
                PixelFormat.TRANSLUCENT);
        place.gravity = gravity;
        // The design measures from the very top of the screen, not from below the status bar.
        if (Build.VERSION.SDK_INT >= 30) {
            place.setFitInsetsTypes(0);
            place.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
        }
        return place;
    }

    @SuppressLint({"DiscouragedApi", "InternalInsetResource"})
    private int statusBar() {
        int id = context.getResources().getIdentifier("status_bar_height", "dimen", "android");
        return id == 0 ? 0 : context.getResources().getDimensionPixelSize(id);
    }

    private TextView text(float sp, float line, Typeface face) {
        TextView view = Style.text(context, "", sp, line, face, Style.INK);
        view.setTag(new float[] {sp, line});
        return view;
    }

    private LinearLayout column() {
        LinearLayout view = new LinearLayout(context);
        view.setOrientation(LinearLayout.VERTICAL);
        return view;
    }

    private LinearLayout.LayoutParams below(float gap) {
        LinearLayout.LayoutParams place = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        place.topMargin = dp(gap);
        return place;
    }

    private String word(String key) {
        return words.optString(key, key);
    }

    private List<String> list(String key) {
        List<String> items = new ArrayList<>();
        JSONArray found = words.optJSONArray(key);
        for (int i = 0; found != null && i < found.length(); i++) items.add(found.optString(i));
        if (items.isEmpty()) items.add(key);
        return items;
    }

    private int dp(float size) {
        return Style.dp(context, size);
    }
}
