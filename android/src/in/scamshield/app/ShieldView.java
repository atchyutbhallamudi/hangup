package in.scamshield.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.view.View;

/** The shield picture. Inside it are sound bars, a tick or an exclamation mark. */
final class ShieldView extends View {
    enum Mark { BARS, TICK, BANG }

    // The picture is drawn in the design's own units, 24 wide and 25 high.
    private static final float WIDE = 24;
    private static final float HIGH = 25;
    private static final float[][] BARS = {{7, 7.5f, 8.5f}, {9.8f, 6, 11.5f}, {12.6f, 6.5f, 10.5f}, {15.4f, 7.5f, 8.5f}};
    private static final float BAR_WIDTH = 1.7f;
    private static final float FLAT = 0.18f; // a silent bar is this much of its full height
    static final int BAR_COUNT = BARS.length;

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path body = new Path();
    private final Path tick = new Path();
    private final float[] wanted = new float[BAR_COUNT];
    private final float[] shown = new float[BAR_COUNT];
    private Mark mark = Mark.TICK;

    ShieldView(Context context) {
        super(context);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        line.setStyle(Paint.Style.STROKE);
        line.setStrokeJoin(Paint.Join.ROUND);

        body.moveTo(12, 1.5f);
        body.lineTo(3.5f, 5.3f);
        body.rLineTo(0, 5.9f);
        body.rCubicTo(0, 5.2f, 3.5f, 10, 8.5f, 11.3f);
        body.rCubicTo(5, -1.3f, 8.5f, -6.1f, 8.5f, -11.3f);
        body.lineTo(20.5f, 5.3f);
        body.close();

        tick.moveTo(10.6f, 16.2f);
        tick.rLineTo(-3.9f, -3.9f);
        tick.rLineTo(1.5f, -1.5f);
        tick.rLineTo(2.4f, 2.4f);
        tick.rLineTo(5.2f, -5.2f);
        tick.rLineTo(1.5f, 1.5f);
        tick.close();
    }

    void show(Mark mark, int colour) {
        this.mark = mark;
        fill.setColor(colour);
        line.setColor(colour);
        line.setStrokeWidth(mark == Mark.BANG ? 2 : 1.6f);
        if (mark != Mark.BARS) {
            java.util.Arrays.fill(wanted, 0);
            java.util.Arrays.fill(shown, 0);
        }
        invalidate();
    }

    /** One loudness per bar, from 0 for a quiet room to 1 for loud speech. */
    void hear(float[] loudness) {
        System.arraycopy(loudness, 0, wanted, 0, BAR_COUNT);
        if (mark == Mark.BARS) invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float scale = Math.min(getWidth() / WIDE, getHeight() / HIGH);
        canvas.translate((getWidth() - WIDE * scale) / 2, (getHeight() - HIGH * scale) / 2);
        canvas.scale(scale, scale);
        canvas.drawPath(body, line);
        if (mark == Mark.TICK) {
            canvas.drawPath(tick, fill);
        } else if (mark == Mark.BANG) {
            canvas.drawRect(10.9f, 6, 13.1f, 13.2f, fill);
            canvas.drawCircle(12, 16.35f, 1.35f, fill);
        } else {
            drawBars(canvas);
        }
    }

    /** Glides between two real readings. It never moves the bars without a new one. */
    private void drawBars(Canvas canvas) {
        boolean moving = false;
        for (int i = 0; i < BAR_COUNT; i++) {
            float step = wanted[i] - shown[i];
            shown[i] = Math.abs(step) < 0.01f ? wanted[i] : shown[i] + step * 0.4f;
            moving |= shown[i] != wanted[i];
            float height = BARS[i][2] * (FLAT + (1 - FLAT) * shown[i]);
            float top = BARS[i][1] + (BARS[i][2] - height) / 2;
            float round = Math.min(BAR_WIDTH, height) / 2;
            canvas.drawRoundRect(BARS[i][0], top, BARS[i][0] + BAR_WIDTH, top + height, round, round, fill);
        }
        if (moving) postInvalidateOnAnimation();
    }
}
