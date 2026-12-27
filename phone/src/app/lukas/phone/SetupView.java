package app.lukas.phone;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;

/** The settings screen: the PC link, what Lukas may use, and the voice key. */
final class SetupView extends ScrollView {
    private final Activity a;
    private final Store store;
    private final Runnable back;
    private final LinearLayout page;

    SetupView(Activity activity, Runnable back) {
        super(activity);
        this.a = activity;
        this.back = back;
        this.store = new Store(activity);
        setClickable(true);
        page = Ui.column(activity);
        page.setPadding(dp(18), dp(10), dp(18), dp(30));
        addView(page);
    }

    private int dp(float v) { return Ui.dp(a, v); }

    private void add(LinearLayout to, View v, int top) {
        LinearLayout.LayoutParams p = Ui.lp(-1, -2, 0);
        p.topMargin = dp(top);
        to.addView(v, p);
    }

    private void section(String name) {
        TextView t = Ui.text(a, name, 12, Ui.CYAN, true);
        t.setLetterSpacing(0.14f);
        add(page, t, 24);
    }

    private LinearLayout card() {
        LinearLayout c = Ui.column(a);
        c.setBackground(Ui.box(a, Ui.CARD, 20, Ui.LINE));
        c.setPadding(dp(16), dp(14), dp(16), dp(14));
        add(page, c, 10);
        return c;
    }

    /** Draw the screen again with what is on and off right now. */
    void refresh() {
        int at = getScrollY();
        page.removeAllViews();

        LinearLayout head = Ui.row(a);
        ImageButton b = Ui.round(a, R.drawable.ic_back, Ui.TEXT, Ui.CARD, Ui.LINE, "Back", v -> back.run());
        head.addView(b, Ui.lp(dp(46), dp(46), 0));
        TextView title = Ui.text(a, "Setup", 24, Ui.TEXT, true);
        title.setPadding(dp(14), 0, 0, 0);
        head.addView(title);
        add(page, head, 0);

        section("YOUR PC");
        pcCard();
        section("WHAT LUKAS CAN USE");
        accessCard();
        if (!listed("enabled_accessibility_services", ScreenService.class)
                || !listed("enabled_notification_listeners", NoteService.class) || !has(basic())) blockedCard();
        section("VOICE");
        keyCard();

        TextView version = Ui.text(a, "Lukas 1.4", 12, Ui.DIM, false);
        version.setPadding(0, dp(22), 0, 0);
        version.setGravity(android.view.Gravity.CENTER);
        add(page, version, 0);
        post(() -> scrollTo(0, at));
    }

    // ── PC ──────────────────────────────────────────────────────────────────
    private void pcCard() {
        LukasService s = LukasService.instance;
        boolean linked = s != null && s.linked(), paired = !store.secret("pc_code").isEmpty();
        LinearLayout c = card();
        add(c, Ui.text(a, linked ? (s.relayed() ? "Linked over the internet" : "Linked directly")
                : paired ? "Looking for your PC…" : "Not linked", 17, linked ? Ui.GREEN : Ui.TEXT, true), 0);
        add(c, Ui.text(a, linked ? "Your PC and phone can reach each other."
                : paired ? "Keep Lukas running on the PC, with internet." : "Tell Lukas on the PC: \"connect my phone\".",
                13, Ui.DIM, false), 2);
        LinearLayout buttons = Ui.row(a);
        buttons.addView(Ui.button(a, paired ? "New code" : "Enter code", Ui.BG, Ui.CYAN, 0, v -> enterCode()));
        if (paired) {
            LinearLayout.LayoutParams p = Ui.lp(-2, -2, 0);
            p.leftMargin = dp(10);
            buttons.addView(Ui.button(a, "Unlink", Ui.RED, 0, Ui.LINE, v -> relink("")), p);
        }
        add(c, buttons, 12);
    }

    private void relink(String code) {
        store.putSecret("pc_code", code);
        a.startService(new Intent(a, LukasService.class).setAction(LukasService.LINK));
        postDelayed(this::refresh, 300);
    }

    private EditText field(String hint, int type) {
        EditText e = new EditText(a);
        e.setHint(hint);
        e.setSingleLine();
        e.setInputType(type);
        return e;
    }

    private void enterCode() {
        LinearLayout box = Ui.column(a);
        box.setPadding(dp(20), 0, dp(20), 0);
        final EditText code = field("Code shown on your PC", InputType.TYPE_CLASS_TEXT
                | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        final EditText host = field("PC address (usually found by itself)", InputType.TYPE_CLASS_TEXT);
        host.setText(store.get("pc_host", ""));
        box.addView(code);
        box.addView(host);
        new AlertDialog.Builder(a).setTitle("Link to your PC").setView(box)
                .setPositiveButton("LINK", (d, w) -> {
                    String c = PcLink.normalise(code.getText().toString());
                    store.put("pc_host", host.getText().toString().trim());
                    if (c.length() == 12) relink(c);
                    else Toast.makeText(a, "The code has 12 letters and numbers.", Toast.LENGTH_LONG).show();
                })
                .setNegativeButton("Cancel", null).show();
    }

    // ── access ──────────────────────────────────────────────────────────────
    private String[] basic() {
        return new String[]{Manifest.permission.RECORD_AUDIO, Manifest.permission.READ_SMS, Manifest.permission.SEND_SMS,
                Manifest.permission.READ_CONTACTS, Manifest.permission.CALL_PHONE,
                Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION};
    }

    private boolean has(String... permissions) {
        for (String p : permissions) if (a.checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) return false;
        return true;
    }

    private boolean listed(String setting, Class<?> service) {
        String all = Settings.Secure.getString(a.getContentResolver(), setting);
        ComponentName me = new ComponentName(a, service);
        return all != null && (all.contains(me.flattenToString()) || all.contains(me.flattenToShortString()));
    }

    void open(String action, boolean forThisApp) {
        try {
            a.startActivity(forThisApp ? new Intent(action, Uri.parse("package:" + a.getPackageName())) : new Intent(action));
        } catch (Exception e) {
            a.startActivity(new Intent(Settings.ACTION_SETTINGS));
        }
    }

    private void askBasic() {
        List<String> ask = new ArrayList<>();
        for (String p : basic()) ask.add(p);
        if (Build.VERSION.SDK_INT >= 33) ask.add(Manifest.permission.POST_NOTIFICATIONS);
        a.requestPermissions(ask.toArray(new String[0]), 1);
    }

    private void accessRow(LinearLayout card, String name, String about, boolean on, Runnable turnOn) {
        if (card.getChildCount() > 0) {
            View rule = new View(a);
            rule.setBackgroundColor(Ui.LINE);
            LinearLayout.LayoutParams p = Ui.lp(-1, dp(1), 0);
            p.topMargin = dp(12);
            p.bottomMargin = dp(12);
            card.addView(rule, p);
        }
        LinearLayout r = Ui.row(a);
        LinearLayout words = Ui.column(a);
        words.addView(Ui.text(a, name, 15, Ui.TEXT, true));
        words.addView(Ui.text(a, about, 12.5f, Ui.DIM, false));
        r.addView(words, Ui.lp(0, -2, 1));
        TextView state = on ? Ui.button(a, "✓ On", Ui.GREEN, 0x2222e39a, 0, v -> turnOn.run())
                : Ui.button(a, "Turn on", Ui.BG, Ui.CYAN, 0, v -> turnOn.run());
        LinearLayout.LayoutParams p = Ui.lp(-2, -2, 0);
        p.leftMargin = dp(10);
        r.addView(state, p);
        card.addView(r);
    }

    private void accessCard() {
        LinearLayout c = card();
        accessRow(c, "Voice and phone", "Microphone, texts, contacts, calls, location", has(basic()), this::askBasic);
        accessRow(c, "Screen control", "See the screen, tap and type",
                listed("enabled_accessibility_services", ScreenService.class),
                () -> open(Settings.ACTION_ACCESSIBILITY_SETTINGS, false));
        accessRow(c, "Notifications", "Read them to you",
                listed("enabled_notification_listeners", NoteService.class),
                () -> open(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS, false));
        accessRow(c, "Files", "Find and read files", Environment.isExternalStorageManager(),
                () -> open(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, true));
        accessRow(c, "Location in the background", "Answer \"where is my phone\"",
                has(Manifest.permission.ACCESS_BACKGROUND_LOCATION), () -> {
                    if (!has(Manifest.permission.ACCESS_FINE_LOCATION)) askBasic();
                    else a.requestPermissions(new String[]{Manifest.permission.ACCESS_BACKGROUND_LOCATION}, 2);
                });
        accessRow(c, "Stay running", "Do not let the phone close Lukas",
                a.getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(a.getPackageName()),
                () -> open(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, true));
    }

    private void blockedCard() {
        LinearLayout c = card();
        c.setBackground(Ui.box(a, 0xff231a08, 20, 0xff6b4e16));
        add(c, Ui.text(a, "Says \"App was denied access\"?", 15, Ui.AMBER, true), 0);
        add(c, Ui.text(a, "Android blocks this for apps that are not from the Play Store, until you allow it:\n\n"
                + "1. Try \"Turn on\" once, so the message appears, then close it.\n"
                + "2. Press the button below.\n"
                + "3. Tap ⋮ at the top right, then \"Allow restricted settings\", and confirm.\n"
                + "4. Come back and press \"Turn on\" again.", 13.5f, Ui.TEXT, false), 6);
        LinearLayout r = Ui.row(a);
        r.addView(Ui.button(a, "Open app info", Ui.BG, Ui.AMBER, 0,
                v -> open(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, true)));
        add(c, r, 12);
    }

    // ── voice ───────────────────────────────────────────────────────────────
    private void keyCard() {
        boolean set = !store.secret("gemini_key").isEmpty();
        LinearLayout c = card();
        add(c, Ui.text(a, set ? "Gemini key saved" : "No Gemini key yet", 15, set ? Ui.TEXT : Ui.AMBER, true), 0);
        add(c, Ui.text(a, set ? "Stored encrypted on this phone." : "Linking your PC copies it here for you.",
                13, Ui.DIM, false), 2);
        LinearLayout r = Ui.row(a);
        r.addView(Ui.button(a, set ? "Change" : "Type it", Ui.CYAN, 0, Ui.LINE, v -> typeKey()));
        add(c, r, 12);
    }

    private void typeKey() {
        final EditText key = field("Gemini API key", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        new AlertDialog.Builder(a).setTitle("Gemini key").setView(key)
                .setPositiveButton("SAVE", (d, w) -> {
                    String k = key.getText().toString().trim();
                    if (!k.isEmpty()) store.putSecret("gemini_key", k);
                    refresh();
                })
                .setNegativeButton("Cancel", null).show();
    }
}
