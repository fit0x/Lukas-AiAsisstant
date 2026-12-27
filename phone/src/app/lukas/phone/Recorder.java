package app.lukas.phone;

import android.app.AppOpsManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionConfig;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.util.Base64;
import android.util.Log;
import android.view.WindowManager;

import java.io.ByteArrayOutputStream;

/**
 * Smooth pictures of the screen for the PC, using Android's screen recording. Only used when the user
 * has granted it from their PC, so that Android does not ask each time; otherwise screenshots are used.
 */
final class Recorder {
    private static final String TAG = "LukasScreen";
    private final LukasService service;
    private final Handler frames;
    private final Object lock = new Object();

    private volatile boolean active;            // the service must say it is recording
    private volatile long askedAt;
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private Bitmap latest;
    private int width, height, shortSide, screenW, screenH;
    private long seen, sent;

    Recorder(LukasService service) {
        this.service = service;
        HandlerThread t = new HandlerThread("screen-frames");
        t.start();
        frames = new Handler(t.getLooper());
    }

    boolean active() { return active; }

    boolean running() {
        synchronized (lock) { return display != null; }
    }

    /** True if Android will hand over the screen without showing the user a question. */
    boolean allowed() {
        try {
            AppOpsManager ops = service.getSystemService(AppOpsManager.class);
            return ops.unsafeCheckOpNoThrow("android:project_media", android.os.Process.myUid(),
                    service.getPackageName()) == AppOpsManager.MODE_ALLOWED;
        } catch (RuntimeException e) {
            return false;
        }
    }

    /** Start recording if we can; screenshots carry on until it does. */
    void ask(int maxShortSide) {
        shortSide = maxShortSide;
        long now = SystemClock.elapsedRealtime();
        if (active || running() || (askedAt > 0 && now - askedAt < 20_000)) return;
        ScreenService screen = ScreenService.instance;          // may open a window from the background
        if (screen == null || !allowed()) return;
        askedAt = now;
        try {
            screen.startActivity(new Intent(screen, ProjectionActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION));
        } catch (RuntimeException e) {
            Log.w(TAG, "could not ask for the screen", e);
        }
    }

    static Intent consent(Context c) {
        MediaProjectionManager m = c.getSystemService(MediaProjectionManager.class);
        return Build.VERSION.SDK_INT >= 34
                ? m.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
                : m.createScreenCaptureIntent();
    }

    /** On the main thread, straight after Android said yes. */
    void start(int resultCode, Intent data) {
        active = true;
        service.foreground();                   // Android wants the recording service type first
        try {
            MediaProjection p = service.getSystemService(MediaProjectionManager.class).getMediaProjection(resultCode, data);
            p.registerCallback(new MediaProjection.Callback() {
                @Override
                public void onStop() { stop(); }        // the screen locked, or the user ended it
            }, frames);
            synchronized (lock) {
                projection = p;
                Rect screen = screenSize();
                measure(screen);
                reader = newReader();
                display = p.createVirtualDisplay("lukas", width, height, density(),
                        DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, reader.getSurface(), null, frames);
                sent = seen = 0;
            }
            Log.i(TAG, "recording " + width + "x" + height);
        } catch (RuntimeException e) {
            Log.w(TAG, "recording did not start", e);
            stop();
        }
    }

    void stop() {
        MediaProjection p;
        synchronized (lock) {
            p = projection;
            projection = null;
            if (display != null) display.release();
            display = null;
            if (reader != null) reader.close();
            reader = null;
            latest = null;
            lock.notifyAll();
        }
        if (p != null) p.stop();
        if (active) {
            active = false;
            askedAt = 0;                        // the next look may start it again at once
            new Handler(service.getMainLooper()).post(service::foreground);
        }
    }

    private Rect screenSize() {
        ScreenService s = ScreenService.instance;
        Context c = s != null ? s : service;
        return c.getSystemService(WindowManager.class).getMaximumWindowMetrics().getBounds();
    }

    private int density() {
        return Math.max(120, service.getResources().getDisplayMetrics().densityDpi * width / Math.max(1, screenW));
    }

    private void measure(Rect screen) {
        screenW = screen.width();
        screenH = screen.height();
        float scale = Math.min(1f, shortSide / (float) Math.min(screenW, screenH));
        width = Math.round(screenW * scale) & ~1;
        height = Math.round(screenH * scale) & ~1;
    }

    private ImageReader newReader() {
        ImageReader r = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 3);
        r.setOnImageAvailableListener(this::take, frames);
        return r;
    }

    private void take(ImageReader r) {
        synchronized (lock) {
            if (r != reader) return;
            try (Image image = r.acquireLatestImage()) {
                if (image == null) return;
                Image.Plane plane = image.getPlanes()[0];
                int stride = plane.getRowStride() / plane.getPixelStride();         // rows may be padded
                if (latest == null || latest.getWidth() != stride || latest.getHeight() != height) {
                    latest = Bitmap.createBitmap(stride, height, Bitmap.Config.ARGB_8888);
                }
                plane.getBuffer().rewind();
                latest.copyPixelsFromBuffer(plane.getBuffer());
                seen++;
                lock.notifyAll();
            } catch (RuntimeException e) {
                Log.w(TAG, "a frame was lost", e);
            }
        }
    }

    /** The newest picture as base64 JPEG, waiting a moment for one. "" if the screen has not changed. */
    String next(int maxShortSide, int quality, boolean whole) throws InterruptedException {
        Bitmap picture;
        synchronized (lock) {
            if (display == null) return "";
            Rect screen = screenSize();
            if (screen.width() != screenW || screen.height() != screenH || maxShortSide != shortSide) {
                shortSide = maxShortSide;                   // turned sideways, or a different link
                measure(screen);
                ImageReader old = reader;
                reader = newReader();
                latest = null;
                display.resize(width, height, density());
                display.setSurface(reader.getSurface());
                old.close();
                sent = seen;
            }
            if (whole) sent = 0;
            long until = SystemClock.uptimeMillis() + 700;
            while ((seen == sent || latest == null) && display != null) {
                long left = until - SystemClock.uptimeMillis();
                if (left <= 0) return "";
                lock.wait(left);
            }
            if (latest == null) return "";
            sent = seen;
            picture = Bitmap.createBitmap(latest, 0, 0, Math.min(width, latest.getWidth()), latest.getHeight());
            if (picture == latest) picture = latest.copy(Bitmap.Config.ARGB_8888, false);
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream(64 * 1024);
        picture.compress(Bitmap.CompressFormat.JPEG, quality, out);
        picture.recycle();
        return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
    }
}
