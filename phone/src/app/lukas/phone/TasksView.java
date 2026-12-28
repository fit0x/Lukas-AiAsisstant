package app.lukas.phone;

import android.content.Context;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.List;
import java.util.Map;

/** The PC's background tasks: how each is going, with pause, resume and stop. */
final class TasksView extends FrameLayout {
    private final LinearLayout list;
    private final TextView status;
    private volatile int run;               // each start gets a number; an old thread sees it changed and ends
    private Thread thread;

    TasksView(Context c, Runnable close) {
        super(c);
        setBackgroundColor(Ui.BG);
        setClickable(true);
        LinearLayout page = Ui.column(c), top = Ui.row(c);
        int m = Ui.dp(c, 12);
        top.setPadding(m, m, m, m);
        top.addView(Ui.round(c, R.drawable.ic_back, Ui.TEXT, Ui.CARD, Ui.LINE, "Back", v -> close.run()),
                Ui.lp(Ui.dp(c, 46), Ui.dp(c, 46), 0));
        TextView title = Ui.text(c, "Tasks on your PC", 19, Ui.TEXT, true);
        title.setPadding(m, 0, 0, 0);
        top.addView(title);
        page.addView(top);
        status = Ui.text(c, "", 15, Ui.DIM, false);
        status.setPadding(m * 2, m, m * 2, m);
        page.addView(status);
        list = Ui.column(c);
        list.setPadding(m, 0, m, m);
        ScrollView scroll = new ScrollView(c);
        scroll.addView(list);
        page.addView(scroll, Ui.lp(-1, 0, 1));
        addView(page, new LayoutParams(-1, -1));
    }

    void start() {
        stop();
        final int mine = run;
        status.setText("Asking your PC…");
        status.setVisibility(VISIBLE);
        thread = new Thread(() -> {
            while (run == mine) {
                load(mine, "list", "");
                try {
                    Thread.sleep(4000);
                } catch (InterruptedException e) {
                    return;
                }
            }
        }, "pc-tasks");
        thread.start();
    }

    void stop() {
        run++;
        if (thread != null) thread.interrupt();
        thread = null;
    }

    /** Do one thing on the PC; its answer is always the list as it now stands. */
    private void load(int mine, String action, String id) {
        try {
            LukasService s = LukasService.instance;
            if (s == null || !s.linked()) throw new IllegalStateException("Your PC is not linked.");
            final List<Object> tasks = Json.list(Json.parse(s.pcTasks(action, id)));
            post(() -> { if (run == mine) show(tasks); });
        } catch (Exception e) {
            final String why = e.getMessage() == null ? "No answer from your PC." : e.getMessage();
            post(() -> {
                if (run != mine) return;
                status.setText(why.contains("cannot do that") ? "Close Lukas on the PC and start it again." : why);
                status.setVisibility(VISIBLE);
            });
        }
    }

    private void show(List<Object> tasks) {
        Context c = getContext();
        status.setText("No tasks yet. Ask Lukas to research something in the background.");
        status.setVisibility(tasks.isEmpty() ? VISIBLE : GONE);
        list.removeAllViews();
        for (Object o : tasks) {
            Map<String, Object> t = Json.map(o);
            String id = Json.str(t.get("id")), state = Json.str(t.get("status"));
            LinearLayout card = Ui.column(c);
            int m = Ui.dp(c, 14);
            card.setPadding(m, m, m, m);
            card.setBackground(Ui.box(c, Ui.CARD, 16, Ui.LINE));
            card.addView(Ui.text(c, Json.str(t.get("title")), 16, Ui.TEXT, true));
            card.addView(Ui.text(c, state.replace('_', ' ') + " · " + Json.str(t.get("used")), 13,
                    state.equals("done") ? Ui.GREEN : state.equals("failed") ? Ui.RED : Ui.CYAN, false));
            String last = Json.str(t.get("last"));
            if (!last.isEmpty()) card.addView(Ui.text(c, last, 13, Ui.DIM, false));
            if (Json.bool(t.get("active"))) {
                LinearLayout row = Ui.row(c);
                row.setGravity(Gravity.END);
                row.setPadding(0, Ui.dp(c, 10), 0, 0);
                String toggle = state.equals("paused") ? "resume" : "pause";
                row.addView(Ui.button(c, toggle.equals("pause") ? "Pause" : "Resume", Ui.CYAN, Ui.CARD, Ui.LINE, v -> act(toggle, id)));
                LinearLayout.LayoutParams p = Ui.lp(-2, -2, 0);
                p.leftMargin = Ui.dp(c, 8);
                row.addView(Ui.button(c, "Stop", Ui.RED, Ui.CARD, Ui.LINE, v -> new android.app.AlertDialog.Builder(c)
                        .setMessage("Stop this task? Its work is not written up.")
                        .setPositiveButton("Stop", (d, w) -> act("cancel", id)).setNegativeButton("Keep", null).show()), p);
                card.addView(row);
            }
            LinearLayout.LayoutParams p = Ui.lp(-1, -2, 0);
            p.bottomMargin = Ui.dp(c, 10);
            list.addView(card, p);
        }
    }

    private void act(String action, String id) {
        final int mine = run;
        new Thread(() -> load(mine, action, id), "pc-task-" + action).start();
    }
}
