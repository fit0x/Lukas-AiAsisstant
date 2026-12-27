package app.lukas.phone;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.SystemClock;
import android.util.Base64;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.TextView;

/** The PC's screen on the phone. To look at only: pinch to zoom, drag to move, double tap to zoom in or out. */
final class PcView extends FrameLayout {
    private final Picture picture;
    private final TextView status;
    private volatile int run;               // each start gets a number; an old thread sees it changed and ends
    private Thread thread;

    PcView(Context c, Runnable close) {
        super(c);
        setBackgroundColor(0xff000000);
        setClickable(true);
        picture = new Picture(c);
        addView(picture, new LayoutParams(-1, -1));
        status = Ui.text(c, "", 15, Ui.TEXT, false);
        status.setGravity(Gravity.CENTER);
        status.setPadding(Ui.dp(c, 30), 0, Ui.dp(c, 30), 0);
        addView(status, new LayoutParams(-1, -2, Gravity.CENTER));
        LayoutParams p = new LayoutParams(Ui.dp(c, 46), Ui.dp(c, 46), Gravity.TOP | Gravity.START);
        p.setMargins(Ui.dp(c, 12), Ui.dp(c, 12), 0, 0);
        addView(Ui.round(c, R.drawable.ic_back, Ui.TEXT, 0xcc0b1a2a, Ui.LINE, "Back", v -> close.run()), p);
    }

    void start() {
        stop();
        final int mine = run;
        status.setText("Getting your PC's screen…");
        status.setVisibility(VISIBLE);
        setKeepScreenOn(true);
        thread = new Thread(() -> watch(mine), "pc-screen");
        thread.start();
    }

    void stop() {
        run++;
        if (thread != null) thread.interrupt();
        thread = null;
        setKeepScreenOn(false);
    }

    private void watch(int mine) {
        while (run == mine) {
            long began = SystemClock.uptimeMillis(), every;
            try {
                LukasService s = LukasService.instance;
                if (s == null || !s.linked()) throw new IllegalStateException("Your PC is not linked.");
                boolean slow = s.relayed();
                byte[] jpg = Base64.decode(s.pcFrame(slow ? 640 : 1440, slow ? 40 : 60), Base64.DEFAULT);
                final Bitmap b = BitmapFactory.decodeByteArray(jpg, 0, jpg.length);
                if (b == null) throw new IllegalStateException("The PC sent something unreadable.");
                post(() -> {
                    if (run != mine) return;
                    status.setVisibility(GONE);
                    picture.show(b);
                });
                every = slow ? 1500 : 200;
            } catch (Exception e) {
                final String why = e.getMessage() == null ? "No picture." : e.getMessage();
                post(() -> {
                    if (run != mine) return;
                    status.setText(why.contains("cannot do that") ? "Close Lukas on the PC and start it again." : why);
                    status.setVisibility(VISIBLE);
                });
                every = 2000;
            }
            try {
                Thread.sleep(Math.max(50, every - (SystemClock.uptimeMillis() - began)));
            } catch (InterruptedException e) {
                return;
            }
        }
    }

    private static final class Picture extends View {
        private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
        private final RectF to = new RectF();
        private final ScaleGestureDetector pinch;
        private final GestureDetector drag;
        private Bitmap bitmap;
        private float zoom = 1, panX, panY;

        Picture(Context c) {
            super(c);
            setContentDescription("Your PC's screen");
            pinch = new ScaleGestureDetector(c, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
                @Override
                public boolean onScale(ScaleGestureDetector d) {
                    zoomTo(zoom * d.getScaleFactor(), d.getFocusX(), d.getFocusY());
                    return true;
                }
            });
            drag = new GestureDetector(c, new GestureDetector.SimpleOnGestureListener() {
                @Override
                public boolean onDown(MotionEvent e) { return true; }

                @Override
                public boolean onScroll(MotionEvent a, MotionEvent b, float dx, float dy) {
                    panX -= dx;
                    panY -= dy;
                    invalidate();
                    return true;
                }

                @Override
                public boolean onDoubleTap(MotionEvent e) {
                    zoomTo(zoom > 1.1f ? 1 : 3, e.getX(), e.getY());
                    return true;
                }
            });
        }

        void show(Bitmap b) {
            bitmap = b;
            invalidate();
        }

        /** Keep the point under the fingers where it is. */
        private void zoomTo(float wanted, float x, float y) {
            float next = Math.max(1, Math.min(6, wanted)), k = next / zoom;
            float fx = x - getWidth() / 2f, fy = y - getHeight() / 2f;
            panX = fx - (fx - panX) * k;
            panY = fy - (fy - panY) * k;
            zoom = next;
            invalidate();
        }

        @Override
        public boolean onTouchEvent(MotionEvent e) {
            pinch.onTouchEvent(e);
            drag.onTouchEvent(e);
            return true;
        }

        @Override
        protected void onDraw(Canvas canvas) {
            if (bitmap == null) return;
            float fit = Math.min(getWidth() / (float) bitmap.getWidth(), getHeight() / (float) bitmap.getHeight());
            float w = bitmap.getWidth() * fit * zoom, h = bitmap.getHeight() * fit * zoom;
            float mx = Math.max(0, (w - getWidth()) / 2), my = Math.max(0, (h - getHeight()) / 2);
            panX = Math.max(-mx, Math.min(mx, panX));
            panY = Math.max(-my, Math.min(my, panY));
            float left = (getWidth() - w) / 2 + panX, top = (getHeight() - h) / 2 + panY;
            to.set(left, top, left + w, top + h);
            canvas.drawBitmap(bitmap, null, to, paint);
        }
    }
}
