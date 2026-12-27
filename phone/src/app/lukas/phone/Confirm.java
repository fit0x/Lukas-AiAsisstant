package app.lukas.phone;

import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.view.WindowManager;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * Only a press by the user approves anything. The question is shown in Lukas, over whatever app is open
 * (when screen control is on), or as a notification. No answer means no.
 */
final class Confirm {
    private static volatile CountDownLatch pending;
    private static volatile boolean answer;

    static boolean pending() { return pending != null; }

    static void answer(boolean yes) {
        CountDownLatch p = pending;
        if (p != null) {
            answer = yes;
            p.countDown();
        }
    }

    static synchronized boolean ask(Context app, String title, String detail) {
        answer = false;
        pending = new CountDownLatch(1);
        final AlertDialog[] shown = new AlertDialog[1];
        new Handler(Looper.getMainLooper()).post(() -> {
            Context host = MainActivity.visible;
            boolean overlay = host == null && ScreenService.instance != null;
            if (overlay) host = ScreenService.instance;
            if (host == null) {
                notify(app, title, detail);
                return;
            }
            AlertDialog d = new AlertDialog.Builder(host, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                    .setTitle(title).setMessage(detail).setCancelable(false)
                    .setPositiveButton("CONFIRM", (x, w) -> answer(true))
                    .setNegativeButton("CANCEL", (x, w) -> answer(false)).create();
            if (overlay) d.getWindow().setType(WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY);
            try {
                d.show();
                shown[0] = d;
            } catch (RuntimeException e) {
                notify(app, title, detail);
            }
        });
        try {
            pending.await(90, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        boolean yes = answer;
        pending = null;
        new Handler(Looper.getMainLooper()).post(() -> {
            if (shown[0] != null && shown[0].isShowing()) shown[0].dismiss();
            app.getSystemService(NotificationManager.class).cancel(2);
        });
        try {
            Thread.sleep(500);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        return yes;
    }

    private static void notify(Context c, String title, String detail) {
        NotificationManager n = c.getSystemService(NotificationManager.class);
        n.createNotificationChannel(new NotificationChannel("confirm", "Confirmations", NotificationManager.IMPORTANCE_HIGH));
        n.notify(2, new Notification.Builder(c, "confirm").setSmallIcon(R.drawable.ic_stat)
                .setContentTitle(title).setContentText(detail)
                .setStyle(new Notification.BigTextStyle().bigText(detail))
                .addAction(action(c, "CONFIRM", LukasService.YES))
                .addAction(action(c, "CANCEL", LukasService.NO)).build());
    }

    private static Notification.Action action(Context c, String label, String what) {
        PendingIntent p = PendingIntent.getService(c, what.hashCode(),
                new Intent(c, LukasService.class).setAction(what), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Action.Builder(null, label, p).build();
    }
}
