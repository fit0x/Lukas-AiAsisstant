package app.lukas.phone;

import android.accessibilityservice.AccessibilityService;
import android.content.Context;
import android.graphics.Rect;
import android.os.PowerManager;
import android.os.SystemClock;
import android.view.WindowManager;

import java.util.Map;

/**
 * The user watching and working this phone from their PC. These requests come only
 * over the paired link; the assistant has no tool that reaches them.
 */
final class Remote {
    private final Context c;
    private final Recorder recorder;
    private volatile long litAt;
    private volatile long lastFrame;
    private volatile boolean stopped;

    Remote(Context c, Recorder recorder) {
        this.c = c.getApplicationContext();
        this.recorder = recorder;
    }

    boolean watching() { return lastFrame > 0 && SystemClock.elapsedRealtime() - lastFrame < 6000; }

    /** The user pressed "Stop viewing" on the phone. */
    void stop() {
        stopped = true;
        lastFrame = 0;
        recorder.stop();
    }

    private ScreenService screen() {
        ScreenService s = ScreenService.instance;
        if (s == null) throw new IllegalStateException("Turn on Screen control in Lukas on the phone (Setup).");
        return s;
    }

    @SuppressWarnings("deprecation")
    private void light(int flags, long ms) {
        c.getSystemService(PowerManager.class).newWakeLock(flags, "lukas:view").acquire(ms);
    }

    /** One picture. From screen recording when granted ("" = nothing moved), else a screenshot. */
    @SuppressWarnings("deprecation")
    String frame(Map<String, Object> a) throws Exception {
        boolean start = Json.bool(a.get("start"));
        if (start) stopped = false;
        if (stopped) throw new IllegalStateException("Stopped on the phone.");
        ScreenService s = screen();
        if (!c.getSystemService(PowerManager.class).isInteractive())
            throw new IllegalStateException("The phone's screen is off. Press Wake.");
        lastFrame = SystemClock.elapsedRealtime();
        if (lastFrame - litAt > 2000) {                         // do not let it time out while being watched
            litAt = lastFrame;
            light(PowerManager.SCREEN_DIM_WAKE_LOCK, 6000);
        }
        int side = (int) Math.max(240, Math.min(1080, Json.num(a.get("max"), 540)));
        int quality = (int) Math.max(25, Math.min(85, Json.num(a.get("q"), 55)));
        if (recorder.running()) {
            String picture = recorder.next(side, quality, start);
            lastFrame = SystemClock.elapsedRealtime();
            return picture;
        }
        recorder.ask(side);
        return s.capture(side, quality);
    }

    /** Positions arrive as 0..10000 across the whole screen. */
    private static int at(Object v, int size) {
        return (int) Math.max(0, Math.min(size - 1, Json.num(v, 0) * size / 10000));
    }

    @SuppressWarnings("deprecation")
    String input(Map<String, Object> a) {
        if (stopped) throw new IllegalStateException("Stopped on the phone.");
        String kind = Json.str(a.get("kind")), key = Json.str(a.get("key"));
        if (kind.equals("key") && key.equals("wake")) {
            light(PowerManager.SCREEN_BRIGHT_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP, 8000);
            return "ok";
        }
        ScreenService s = screen();
        Rect d = s.getSystemService(WindowManager.class).getMaximumWindowMetrics().getBounds();
        int x = at(a.get("x"), d.width()), y = at(a.get("y"), d.height());
        boolean ok;
        switch (kind) {
            case "tap":
                ok = s.gesture(x, y, x, y, 60);
                break;
            case "hold":
                ok = s.gesture(x, y, x, y, 700);
                break;
            case "swipe":
                ok = s.gesture(x, y, at(a.get("x2"), d.width()), at(a.get("y2"), d.height()),
                        (int) Math.max(100, Math.min(1500, Json.num(a.get("ms"), 300))));
                break;
            case "text":
                ok = s.edit(Json.str(a.get("text")), false);
                break;
            case "key":
                if (key.equals("backspace")) ok = s.edit("", true);
                else if (key.equals("enter")) ok = s.enter();
                else {
                    int action = key.equals("back") ? AccessibilityService.GLOBAL_ACTION_BACK
                            : key.equals("home") ? AccessibilityService.GLOBAL_ACTION_HOME
                            : key.equals("recents") ? AccessibilityService.GLOBAL_ACTION_RECENTS
                            : key.equals("notifications") ? AccessibilityService.GLOBAL_ACTION_NOTIFICATIONS : -1;
                    ok = action >= 0 && s.performGlobalAction(action);
                }
                break;
            default:
                ok = false;
        }
        if (!ok) throw new IllegalStateException("The phone did not accept that.");
        return "ok";
    }
}
