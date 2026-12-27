package app.lukas.phone;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Bitmap;
import android.graphics.Path;
import android.graphics.Rect;
import android.hardware.HardwareBuffer;
import android.os.Bundle;
import android.util.Base64;
import android.view.Display;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.io.ByteArrayOutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Reads and presses what is on the screen, once the user turns it on in Accessibility settings. */
public final class ScreenService extends AccessibilityService {
    static volatile ScreenService instance;

    @Override
    protected void onServiceConnected() { instance = this; }

    @Override
    public void onDestroy() {
        instance = null;
        super.onDestroy();
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) { }

    @Override
    public void onInterrupt() { }

    String foreground() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        return root == null || root.getPackageName() == null ? "" : root.getPackageName().toString();
    }

    /** Every labelled or pressable thing on the screen, as "x,y  text". */
    String read() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return "The screen cannot be read right now (it may be locked).";
        StringBuilder b = new StringBuilder("App: " + foreground() + "\n");
        walk(root, b, 0);
        return b.toString();
    }

    private void walk(AccessibilityNodeInfo n, StringBuilder b, int depth) {
        if (n == null || depth > 40 || b.length() > 7000) return;
        String label = label(n);
        if (n.isVisibleToUser() && (!label.isEmpty() || n.isClickable() || n.isEditable())) {
            Rect r = new Rect();
            n.getBoundsInScreen(r);
            b.append(r.centerX()).append(',').append(r.centerY()).append("  ")
             .append(n.isPassword() ? "[password field]" : label.isEmpty() ? "[unnamed]" : label)
             .append(n.isEditable() ? " [text box]" : n.isClickable() ? " [button]" : "").append('\n');
        }
        for (int i = 0; i < n.getChildCount(); i++) walk(n.getChild(i), b, depth + 1);
    }

    private static String label(AccessibilityNodeInfo n) {
        CharSequence t = n.getText() != null && n.getText().length() > 0 ? n.getText() : n.getContentDescription();
        if (t == null) return "";
        String s = t.toString().replace('\n', ' ').trim();
        return s.length() > 120 ? s.substring(0, 120) : s;
    }

    /** The words of whatever sits at x,y, so a press can be judged by what is really there. */
    String labelAt(int x, int y) {
        StringBuilder b = new StringBuilder();
        collect(getRootInActiveWindow(), x, y, b, 0);
        return b.toString();
    }

    private void collect(AccessibilityNodeInfo n, int x, int y, StringBuilder b, int depth) {
        if (n == null || depth > 40) return;
        Rect r = new Rect();
        n.getBoundsInScreen(r);
        if (!r.contains(x, y)) return;
        if (n.isClickable()) words(n, b, 0);
        else b.append(label(n)).append(' ');
        for (int i = 0; i < n.getChildCount(); i++) collect(n.getChild(i), x, y, b, depth + 1);
    }

    private void words(AccessibilityNodeInfo n, StringBuilder b, int depth) {
        if (n == null || depth > 8 || b.length() > 600) return;
        b.append(label(n)).append(' ');
        for (int i = 0; i < n.getChildCount(); i++) words(n.getChild(i), b, depth + 1);
    }

    boolean tap(int x, int y) { return gesture(x, y, x, y, 60); }

    boolean swipe(boolean down) {
        int w = getResources().getDisplayMetrics().widthPixels, h = getResources().getDisplayMetrics().heightPixels;
        return gesture(w / 2, down ? h * 3 / 4 : h / 4, w / 2, down ? h / 4 : h * 3 / 4, 300);
    }

    boolean gesture(int x1, int y1, int x2, int y2, int ms) {
        Path p = new Path();
        p.moveTo(x1, y1);
        if (x1 != x2 || y1 != y2) p.lineTo(x2, y2);
        final CountDownLatch done = new CountDownLatch(1);
        final boolean[] ok = {false};
        boolean sent = dispatchGesture(new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(p, 0, ms)).build(), new GestureResultCallback() {
            @Override
            public void onCompleted(GestureDescription g) {
                ok[0] = true;
                done.countDown();
            }

            @Override
            public void onCancelled(GestureDescription g) { done.countDown(); }
        }, null);
        try {
            if (sent) done.await(3, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        return ok[0];
    }

    /** The screen as a small JPEG, in base64. Windows that forbid capture (banks, passwords) come out black. */
    String capture(int maxWidth, int quality) throws Exception {
        for (int attempt = 0; ; attempt++) {
            final CountDownLatch done = new CountDownLatch(1);
            final Bitmap[] shot = {null};
            final int[] failed = {0};
            takeScreenshot(Display.DEFAULT_DISPLAY, Runnable::run, new TakeScreenshotCallback() {
                @Override
                public void onSuccess(ScreenshotResult r) {
                    try (HardwareBuffer buffer = r.getHardwareBuffer()) {
                        Bitmap hardware = Bitmap.wrapHardwareBuffer(buffer, r.getColorSpace());
                        if (hardware != null) shot[0] = hardware.copy(Bitmap.Config.ARGB_8888, false);
                    }
                    done.countDown();
                }

                @Override
                public void onFailure(int code) {
                    failed[0] = code;
                    done.countDown();
                }
            });
            done.await(4, TimeUnit.SECONDS);
            if (shot[0] != null) {
                Bitmap b = shot[0];
                if (b.getWidth() > maxWidth) {
                    b = Bitmap.createScaledBitmap(b, maxWidth, b.getHeight() * maxWidth / b.getWidth(), true);
                }
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                b.compress(Bitmap.CompressFormat.JPEG, quality, out);
                return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
            }
            // Android allows only a few pictures a second
            if (failed[0] != ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT || attempt >= 4)
                throw new IllegalStateException("The phone's screen could not be captured (code " + failed[0] + ").");
            Thread.sleep(200);
        }
    }

    /** Add to, or delete from, the end of the selected text box. */
    boolean edit(String add, boolean backspace) {
        AccessibilityNodeInfo f = findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (f == null) throw new IllegalStateException("Click a text box first.");
        if (f.isPassword()) throw new IllegalStateException("Password boxes hide their text: type passwords on the phone.");
        String now = f.isShowingHintText() || f.getText() == null ? "" : f.getText().toString();
        String next = !backspace ? now + add : now.isEmpty() ? "" : now.substring(0, now.offsetByCodePoints(now.length(), -1));
        Bundle b = new Bundle();
        b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, next);
        return f.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b);
    }

    boolean enter() {
        AccessibilityNodeInfo f = findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        return f != null && f.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId());
    }

    String type(String text) {
        AccessibilityNodeInfo f = findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (f == null) return "No text box is selected. Tap one first.";
        if (f.isPassword()) return "That is a password box. Lukas never types passwords.";
        Bundle b = new Bundle();
        b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
        return f.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b) ? "Typed." : "That box did not accept text.";
    }
}
