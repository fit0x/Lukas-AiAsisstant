package app.lukas.phone;

import android.app.Notification;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

/** Lets Lukas read the notifications, once the user turns on notification access. */
public final class NoteService extends NotificationListenerService {
    static volatile NoteService instance;

    @Override
    public void onListenerConnected() { instance = this; }

    @Override
    public void onListenerDisconnected() { instance = null; }

    String read() {
        StringBuilder b = new StringBuilder();
        for (StatusBarNotification s : getActiveNotifications()) {
            if (s.getPackageName().equals(getPackageName())) continue;
            CharSequence title = s.getNotification().extras.getCharSequence(Notification.EXTRA_TITLE);
            CharSequence text = s.getNotification().extras.getCharSequence(Notification.EXTRA_TEXT);
            if (title == null && text == null) continue;
            String app;
            try {
                app = getPackageManager().getApplicationLabel(
                        getPackageManager().getApplicationInfo(s.getPackageName(), 0)).toString();
            } catch (Exception e) {
                app = s.getPackageName();
            }
            b.append(app).append(": ").append(title == null ? "" : title).append(" - ")
             .append(text == null ? "" : text).append('\n');
            if (b.length() > 5000) break;
        }
        return b.length() == 0 ? "No notifications." : b.toString();
    }
}
