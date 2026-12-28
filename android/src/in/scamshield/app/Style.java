package in.scamshield.app;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.View;
import android.widget.Button;
import android.widget.TextView;

/** Colours and shapes shared by the call panel and the setup screen. Sizes are in dp and sp. */
final class Style {
    static final int INK = Color.rgb(22, 32, 46);
    static final int CALM = Color.rgb(228, 236, 245);
    static final int CALM_DEEP = Color.rgb(29, 58, 95);
    static final int CAREFUL = Color.rgb(239, 194, 91);
    static final int CAREFUL_INK = Color.rgb(22, 32, 46);
    static final int CAREFUL_DEEP = Color.rgb(227, 179, 71);
    static final int SCAM = Color.rgb(162, 36, 30);
    static final int SCAM_BRIGHT = Color.rgb(192, 48, 40);
    static final int SCAM_DEEP = Color.rgb(125, 26, 21);
    static final int SHADE = Color.argb(184, 12, 17, 27);

    static final Typeface MEDIUM = Typeface.create("sans-serif-medium", Typeface.NORMAL);

    private Style() { }

    static int dp(Context context, float size) {
        return Math.round(size * context.getResources().getDisplayMetrics().density);
    }

    static GradientDrawable round(Context context, int colour, float radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(colour);
        shape.setCornerRadius(dp(context, radius));
        return shape;
    }

    /** Sets the text size, and the line height as a multiple of it. */
    static void size(TextView view, float sp, float line) {
        float pixels = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, sp,
                view.getResources().getDisplayMetrics());
        view.setTextSize(TypedValue.COMPLEX_UNIT_PX, pixels);
        view.setLineSpacing(pixels * line - view.getPaint().getFontMetricsInt(null), 1);
    }

    static TextView text(Context context, String text, float sp, float line, Typeface face, int colour) {
        TextView view = new TextView(context);
        view.setText(text);
        view.setTypeface(face);
        view.setTextColor(colour);
        size(view, sp, line);
        return view;
    }

    /** The wide button at the bottom of the panel and of the setup screen. */
    static Button wideButton(Context context, View.OnClickListener action) {
        Button view = new Button(context);
        view.setAllCaps(false);
        view.setTypeface(Typeface.DEFAULT_BOLD);
        view.setStateListAnimator(null);
        view.setMinHeight(dp(context, 60));
        view.setPadding(dp(context, 12), dp(context, 8), dp(context, 12), dp(context, 8));
        size(view, 20, 1.2f);
        view.setOnClickListener(action);
        paintButton(view, INK);
        return view;
    }

    /** A white button is only used on red. */
    static void paintButton(Button view, int colour) {
        boolean white = colour == Color.WHITE;
        view.setTextColor(white ? SCAM_DEEP : Color.WHITE);
        view.setBackground(new RippleDrawable(ColorStateList.valueOf(white ? Color.argb(40, 0, 0, 0)
                : Color.argb(60, 255, 255, 255)),
                round(view.getContext(), colour, 10), null));
    }
}
