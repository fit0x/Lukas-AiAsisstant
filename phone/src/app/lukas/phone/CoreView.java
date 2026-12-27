package app.lukas.phone;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.SystemClock;
import android.view.View;

/** The reactor core: tap it to talk. */
final class CoreView extends View {
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private int colour = 0xff1e90ff;
    private float level, turn, speed = 8;
    private long last;

    CoreView(Context c) {
        super(c);
        setContentDescription("Talk to Lukas");
        line.setStyle(Paint.Style.STROKE);
        line.setStrokeCap(Paint.Cap.ROUND);
    }

    private static int alpha(int c, int a) { return (c & 0x00ffffff) | (a << 24); }

    private static int mix(int a, int b, float t) {
        int r = (int) (((a >> 16) & 255) * (1 - t) + ((b >> 16) & 255) * t);
        int g = (int) (((a >> 8) & 255) * (1 - t) + ((b >> 8) & 255) * t);
        int bl = (int) ((a & 255) * (1 - t) + (b & 255) * t);
        return 0xff000000 | r << 16 | g << 8 | bl;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        LukasService s = LukasService.instance;
        String state = s == null ? "" : s.state();
        boolean live = state.equals("LISTENING") || state.equals("SPEAKING");
        int wanted = state.equals("LISTENING") ? Ui.GREEN : state.equals("SPEAKING") ? Ui.CYAN
                : state.equals("CONNECTING") ? Ui.AMBER : 0xff1e90ff;

        long now = SystemClock.uptimeMillis();
        float dt = last == 0 ? 0.033f : Math.min(0.1f, (now - last) / 1000f);
        last = now;
        colour = mix(colour, wanted, 0.14f);
        level += ((live && s != null ? s.level() : 0) - level) * 0.3f;
        speed += ((live ? 38 : state.equals("CONNECTING") ? 90 : 9) - speed) * 0.08f;
        turn = (turn + speed * dt) % 360;

        float cx = getWidth() / 2f, cy = getHeight() / 2f, size = Math.min(cx, cy) * 0.96f;
        if (size <= 0) return;
        float breathe = (float) Math.sin(now / 700.0) * 0.022f;

        // glow
        fill.setShader(new RadialGradient(cx, cy, size, new int[]{alpha(colour, 105), alpha(colour, 28), alpha(colour, 0)},
                new float[]{0.3f, 0.66f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawCircle(cx, cy, size, fill);

        // tick ring
        line.setStrokeWidth(size * 0.008f);
        for (int i = 0; i < 72; i++) {
            double a = Math.toRadians(i * 5 + turn * 0.25f);
            boolean long_ = i % 6 == 0;
            float from = size * (long_ ? 0.845f : 0.868f), to = size * 0.895f;
            line.setColor(alpha(colour, long_ ? 150 : 60));
            canvas.drawLine(cx + (float) Math.cos(a) * from, cy + (float) Math.sin(a) * from,
                    cx + (float) Math.cos(a) * to, cy + (float) Math.sin(a) * to, line);
        }

        arcs(canvas, cx, cy, size * 0.77f, size * 0.022f, turn, 3, 64, 230);
        arcs(canvas, cx, cy, size * 0.66f, size * 0.008f, -turn * 1.4f, 2, 118, 130);

        // the orb
        float r = size * 0.49f * (1 + breathe + level * 0.14f);
        fill.setShader(new RadialGradient(cx - r * 0.22f, cy - r * 0.28f, r * 1.45f,
                new int[]{0xffffffff, mix(colour, 0xffffffff, 0.25f), colour, mix(colour, Ui.BG, 0.72f)},
                new float[]{0f, 0.16f, 0.48f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawCircle(cx, cy, r, fill);
        fill.setShader(null);
        line.setStrokeWidth(size * 0.006f);
        line.setColor(alpha(mix(colour, 0xffffffff, 0.5f), 150));
        canvas.drawCircle(cx, cy, r + size * 0.035f, line);

        postInvalidateDelayed(33);
    }

    private void arcs(Canvas canvas, float cx, float cy, float radius, float width, float from, int count, float sweep, int a) {
        line.setStrokeWidth(width);
        line.setColor(alpha(colour, a));
        box.set(cx - radius, cy - radius, cx + radius, cy + radius);
        for (int i = 0; i < count; i++) canvas.drawArc(box, from + i * 360f / count, sweep + level * 30, false, line);
    }
}
