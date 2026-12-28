package app.lukas.phone;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;

public final class MainActivity extends Activity {
    static volatile MainActivity visible;
    private final Handler main = new Handler(Looper.getMainLooper());

    private SetupView setup;
    private PcView pcView;
    private TasksView tasksView;
    private LinearLayout home, hero, messages;
    private CoreView core;
    private TextView state, pc;
    private ScrollView scroll;
    private HorizontalScrollView chips;
    private EditText input;
    private ImageButton action;
    private boolean chatting, keyboard;
    private String shownLink = "", shownAction = "";

    private int dp(float v) { return Ui.dp(this, v); }

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().setDecorFitsSystemWindows(false);

        FrameLayout root = new FrameLayout(this);
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{Ui.BG_TOP, Ui.BG, Ui.BG}));
        home = Ui.column(this);
        root.addView(home, new FrameLayout.LayoutParams(-1, -1));

        home.addView(header());

        hero = Ui.column(this);
        core = new CoreView(this);
        core.setOnClickListener(v -> tapCore());
        hero.addView(core, Ui.lp(-1, 0, 1));
        state = Ui.text(this, "", 15, Ui.DIM, false);
        state.setGravity(Gravity.CENTER);
        state.setLetterSpacing(0.06f);
        state.setPadding(0, dp(2), 0, dp(10));
        hero.addView(state, Ui.lp(-1, -2, 0));
        home.addView(hero, Ui.lp(-1, 0, 1));

        scroll = new ScrollView(this);
        scroll.setVerticalFadingEdgeEnabled(true);
        scroll.setFadingEdgeLength(dp(24));
        messages = Ui.column(this);
        messages.setPadding(dp(14), dp(6), dp(14), dp(6));
        scroll.addView(messages);
        home.addView(scroll, Ui.lp(-1, -2, 0));

        home.addView(suggestions());
        home.addView(inputBar());

        setup = new SetupView(this, this::closeSetup);
        setup.setVisibility(View.GONE);
        root.addView(setup, new FrameLayout.LayoutParams(-1, -1));
        pcView = new PcView(this, this::closePcScreen);
        pcView.setVisibility(View.GONE);
        root.addView(pcView, new FrameLayout.LayoutParams(-1, -1));
        tasksView = new TasksView(this, this::closeTasks);
        tasksView.setVisibility(View.GONE);
        root.addView(tasksView, new FrameLayout.LayoutParams(-1, -1));

        root.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            keyboard = insets.isVisible(WindowInsets.Type.ime());
            arrange();
            return insets;
        });
        setContentView(root);
    }

    // ── the pieces ──────────────────────────────────────────────────────────
    private View header() {
        LinearLayout h = Ui.row(this);
        h.setPadding(dp(20), dp(10), dp(14), dp(6));
        TextView name = Ui.text(this, "LUKAS", 21, Ui.TEXT, true);
        name.setLetterSpacing(0.32f);
        h.addView(name, Ui.lp(0, -2, 1));
        pc = Ui.text(this, "", 12, Ui.DIM, true);
        pc.setPadding(dp(12), dp(7), dp(12), dp(7));
        pc.setOnClickListener(v -> openSetup());
        h.addView(pc);
        LinearLayout.LayoutParams see = Ui.lp(dp(44), dp(44), 0);
        see.leftMargin = dp(10);
        h.addView(Ui.round(this, R.drawable.ic_screen, Ui.TEXT, Ui.CARD, Ui.LINE, "See my PC's screen", v -> openPcScreen()), see);
        LinearLayout.LayoutParams p = Ui.lp(dp(44), dp(44), 0);
        p.leftMargin = dp(10);
        h.addView(Ui.round(this, R.drawable.ic_tune, Ui.TEXT, Ui.CARD, Ui.LINE, "Setup", v -> openSetup()), p);
        return h;
    }

    private View suggestions() {
        chips = new HorizontalScrollView(this);
        chips.setHorizontalScrollBarEnabled(false);
        LinearLayout r = Ui.row(this);
        r.setPadding(dp(14), dp(4), dp(6), dp(4));
        String[][] ideas = {{"Battery", "What's my battery?"}, {"On my PC", "What is open on my PC right now?"},
                {"Messages", "Read my latest messages"}, {"Flashlight", "Turn on the flashlight"},
                {"Find files", "Find my latest downloads"}};
        for (String[] idea : ideas) {
            LinearLayout.LayoutParams p = Ui.lp(-2, -2, 0);
            p.rightMargin = dp(8);
            r.addView(Ui.button(this, idea[0], Ui.TEXT, Ui.CARD, Ui.LINE, v -> ask(idea[1])), p);
        }
        LinearLayout.LayoutParams first = Ui.lp(-2, -2, 0);
        first.rightMargin = dp(8);
        r.addView(Ui.button(this, "See my PC", Ui.CYAN, Ui.CARD, Ui.LINE, v -> openPcScreen()), 0, first);
        LinearLayout.LayoutParams second = Ui.lp(-2, -2, 0);
        second.rightMargin = dp(8);
        r.addView(Ui.button(this, "PC tasks", Ui.CYAN, Ui.CARD, Ui.LINE, v -> openTasks()), 1, second);
        chips.addView(r);
        return chips;
    }

    private View inputBar() {
        LinearLayout bar = Ui.row(this);
        bar.setPadding(dp(14), dp(8), dp(14), dp(12));
        input = new EditText(this);
        input.setHint("Message Lukas");
        input.setTypeface(Ui.font(false));
        input.setTextSize(16);
        input.setTextColor(Ui.TEXT);
        input.setHintTextColor(Ui.DIM);
        input.setMaxLines(4);
        input.setBackground(Ui.box(this, Ui.CARD, 26, Ui.LINE));
        input.setPadding(dp(20), dp(13), dp(20), dp(13));
        input.setMinHeight(dp(52));
        input.setImeOptions(EditorInfo.IME_ACTION_SEND);
        input.setRawInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        input.setOnEditorActionListener((v, id, event) -> {
            send();
            return true;
        });
        input.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) { }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) { }

            @Override
            public void afterTextChanged(Editable s) { showAction(); }
        });
        bar.addView(input, Ui.lp(0, -2, 1));
        action = Ui.round(this, R.drawable.ic_mic, Ui.BG, Ui.CYAN, 0, "Talk", v -> {
            if (input.getText().toString().trim().isEmpty()) toggleMic();
            else send();
        });
        LinearLayout.LayoutParams p = Ui.lp(dp(52), dp(52), 0);
        p.leftMargin = dp(10);
        bar.addView(action, p);
        return bar;
    }

    // ── keeping it up to date ───────────────────────────────────────────────
    /** A big core until there is a conversation; then the words get the room. */
    private void arrange() {
        LinearLayout.LayoutParams h = (LinearLayout.LayoutParams) hero.getLayoutParams();
        LinearLayout.LayoutParams c = (LinearLayout.LayoutParams) core.getLayoutParams();
        LinearLayout.LayoutParams s = (LinearLayout.LayoutParams) scroll.getLayoutParams();
        boolean big = !chatting && !keyboard;
        h.height = big ? 0 : -2;
        h.weight = big ? 1 : 0;
        c.height = big ? 0 : dp(150);
        c.weight = big ? 1 : 0;
        s.height = big ? -2 : 0;
        s.weight = big ? 0 : 1;
        core.setVisibility(keyboard ? View.GONE : View.VISIBLE);
        chips.setVisibility(chatting ? View.GONE : View.VISIBLE);
        hero.requestLayout();
        scroll.requestLayout();
    }

    private void showAction() {
        LukasService s = LukasService.instance;
        String want = !input.getText().toString().trim().isEmpty() ? "send" : s != null && s.listening() ? "stop" : "mic";
        if (want.equals(shownAction)) return;
        shownAction = want;
        action.setImageResource(want.equals("send") ? R.drawable.ic_send : want.equals("stop") ? R.drawable.ic_stop : R.drawable.ic_mic);
        action.setBackground(Ui.pressable(this, want.equals("stop") ? Ui.RED : Ui.CYAN, 100, 0));
        action.setImageTintList(ColorStateList.valueOf(Ui.BG));
        action.setContentDescription(want.equals("send") ? "Send" : want.equals("stop") ? "Stop listening" : "Talk");
    }

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            LukasService s = LukasService.instance;
            String now = s == null ? "" : s.state();
            state.setText(now.equals("LISTENING") ? "Listening…" : now.equals("SPEAKING") ? "Speaking · tap to stop"
                    : now.equals("CONNECTING") ? "Connecting…" : now.isEmpty() ? "Starting…" : "Tap to talk");
            state.setTextColor(now.equals("LISTENING") ? Ui.GREEN : now.equals("SPEAKING") ? Ui.CYAN
                    : now.equals("CONNECTING") ? Ui.AMBER : Ui.DIM);
            String link = s != null && s.linked() ? (s.relayed() ? "net" : "direct") : "none";
            if (!link.equals(shownLink)) {
                shownLink = link;
                int colour = link.equals("direct") ? Ui.GREEN : link.equals("net") ? Ui.CYAN : Ui.DIM;
                pc.setText(link.equals("direct") ? "● PC linked" : link.equals("net") ? "● PC online" : "○ No PC");
                pc.setTextColor(colour);
                pc.setBackground(Ui.pressable(MainActivity.this, Ui.CARD, 20, (colour & 0x00ffffff) | 0x55000000));
                if (setup.getVisibility() == View.VISIBLE) setup.refresh();
            }
            showAction();
            main.postDelayed(this, 250);
        }
    };

    @Override
    protected void onResume() {
        super.onResume();
        visible = this;
        startForegroundService(new Intent(this, LukasService.class));
        shownLink = "";
        main.post(tick);
        refresh();
        if (setup.getVisibility() == View.VISIBLE) setup.refresh();     // back from a settings page
        if (pcView.getVisibility() == View.VISIBLE) pcView.start();
        if (tasksView.getVisibility() == View.VISIBLE) tasksView.start();
    }

    @Override
    protected void onPause() {
        visible = null;
        main.removeCallbacks(tick);
        pcView.stop();
        tasksView.stop();
        super.onPause();
    }

    /** Draw the conversation. */
    void refresh() {
        List<String[]> lines;
        synchronized (LukasService.log) {
            lines = new ArrayList<>(LukasService.log);
        }
        boolean talk = false;
        for (String[] l : lines) if (!l[0].equals("SYS")) talk = true;
        if (!talk && lines.size() > 2) lines = lines.subList(lines.size() - 2, lines.size());

        messages.removeAllViews();
        int widest = Math.round(getResources().getDisplayMetrics().widthPixels * 0.82f);
        for (String[] l : lines) {
            boolean mine = l[0].equals("YOU"), system = l[0].equals("SYS");
            TextView t = Ui.text(this, l[1], system ? 12.5f : 15.5f, system ? Ui.DIM : Ui.TEXT, false);
            t.setMaxWidth(widest);
            if (system) {
                t.setGravity(Gravity.CENTER);
                t.setPadding(dp(10), dp(2), dp(10), dp(2));
            } else {
                t.setTextIsSelectable(true);
                t.setPadding(dp(15), dp(10), dp(15), dp(11));
                t.setBackground(Ui.box(this, mine ? Ui.MINE : Ui.CARD, 20, mine ? 0 : Ui.LINE));
            }
            LinearLayout.LayoutParams p = Ui.lp(-2, -2, 0);
            p.gravity = system ? Gravity.CENTER_HORIZONTAL : mine ? Gravity.END : Gravity.START;
            p.topMargin = dp(system ? 4 : 8);
            messages.addView(t, p);
        }
        if (talk != chatting) {
            chatting = talk;
            arrange();
        }
        scroll.post(() -> scroll.smoothScrollTo(0, messages.getHeight()));
    }

    // ── doing things ────────────────────────────────────────────────────────
    private void openSetup() {
        hideKeyboard();
        setup.refresh();
        setup.scrollTo(0, 0);
        setup.setVisibility(View.VISIBLE);
        home.setVisibility(View.INVISIBLE);       // both share the window's background
    }

    private void closeSetup() {
        setup.setVisibility(View.GONE);
        home.setVisibility(View.VISIBLE);
        refresh();
    }

    void openPcScreen() {
        hideKeyboard();
        setup.setVisibility(View.GONE);
        home.setVisibility(View.INVISIBLE);
        pcView.setVisibility(View.VISIBLE);
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_FULL_SENSOR);   // turn the phone for a wider view
        pcView.start();
    }

    private void openTasks() {
        tasksView.setVisibility(View.VISIBLE);
        tasksView.start();
    }

    private void closeTasks() {
        tasksView.stop();
        tasksView.setVisibility(View.GONE);
    }

    private void closePcScreen() {
        pcView.stop();
        tasksView.stop();
        pcView.setVisibility(View.GONE);
        home.setVisibility(View.VISIBLE);
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
        refresh();
    }

    private void hideKeyboard() {
        android.view.inputmethod.InputMethodManager m = getSystemService(android.view.inputmethod.InputMethodManager.class);
        if (m != null) m.hideSoftInputFromWindow(input.getWindowToken(), 0);
    }

    @Override
    public void onBackPressed() {
        if (pcView.getVisibility() == View.VISIBLE) closePcScreen();
        else if (tasksView.getVisibility() == View.VISIBLE) closeTasks();
        else if (setup.getVisibility() == View.VISIBLE) closeSetup();
        else super.onBackPressed();
    }

    private void tapCore() {
        LukasService s = LukasService.instance;
        if (s != null && s.state().equals("SPEAKING")) s.interrupt();
        else toggleMic();
    }

    private void toggleMic() {
        LukasService s = LukasService.instance;
        if (s == null) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
        else s.toggleTalk();
        showAction();
    }

    private void ask(String text) {
        if (LukasService.instance != null) LukasService.instance.sendText(text);
    }

    private void send() {
        String t = input.getText().toString().trim();
        if (t.isEmpty() || LukasService.instance == null) return;
        input.setText("");
        LukasService.instance.sendText(t);
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        for (int i = 0; i < results.length; i++) {
            // Android stops showing the question after two refusals: only app info can change it then.
            if (results[i] != PackageManager.PERMISSION_GRANTED && !shouldShowRequestPermissionRationale(permissions[i])) {
                Toast.makeText(this, "Android blocked a permission. Allow it in app info, under Permissions.",
                        Toast.LENGTH_LONG).show();
                if (setup.getVisibility() == View.VISIBLE) setup.open(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, true);
                break;
            }
        }
        if (setup.getVisibility() == View.VISIBLE) setup.refresh();
    }
}
