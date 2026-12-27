package app.lukas.phone;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;

/** Colours, type and the few shapes every screen is made of. */
final class Ui {
    static final int BG = 0xff020912, BG_TOP = 0xff08192b, CARD = 0xff0b1a2a, LINE = 0xff17364f,
            CYAN = 0xff00d4ff, TEXT = 0xffe8f6ff, DIM = 0xff7597b1, GREEN = 0xff22e39a, AMBER = 0xffffb547,
            RED = 0xffff5d73, MINE = 0xff0f5f9e;

    private static Typeface plain, strong;

    static Typeface font(boolean bold) {
        if (plain == null) {
            // the system's own font file, so a decorative phone theme font does not reach this app
            File roboto = new File("/system/fonts/Roboto-Regular.ttf");
            try {
                plain = roboto.canRead() ? Typeface.createFromFile(roboto) : Typeface.SANS_SERIF;
            } catch (RuntimeException e) {
                plain = Typeface.SANS_SERIF;
            }
            strong = Typeface.create(plain, 600, false);
        }
        return bold ? strong : plain;
    }

    static int dp(Context c, float v) { return Math.round(v * c.getResources().getDisplayMetrics().density); }

    static TextView text(Context c, CharSequence s, float sp, int colour, boolean bold) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(colour);
        t.setTypeface(font(bold));
        t.setLineSpacing(0, 1.12f);
        return t;
    }

    static GradientDrawable box(Context c, int fill, float radius, int stroke) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(c, radius));
        if (stroke != 0) g.setStroke(dp(c, 1), stroke);
        return g;
    }

    /** The same shape, with a ripple when pressed. */
    static Drawable pressable(Context c, int fill, float radius, int stroke) {
        return new RippleDrawable(ColorStateList.valueOf(0x4400d4ff), box(c, fill, radius, stroke), box(c, 0xffffffff, radius, 0));
    }

    static TextView button(Context c, String label, int colour, int fill, int stroke, View.OnClickListener click) {
        TextView b = text(c, label, 14, colour, true);
        b.setGravity(Gravity.CENTER);
        b.setBackground(pressable(c, fill, 22, stroke));
        b.setPadding(dp(c, 18), dp(c, 10), dp(c, 18), dp(c, 10));
        b.setMinHeight(dp(c, 44));
        b.setClickable(true);
        b.setFocusable(true);
        b.setOnClickListener(click);
        return b;
    }

    static ImageButton round(Context c, int icon, int tint, int fill, int stroke, String name, View.OnClickListener click) {
        ImageButton b = new ImageButton(c);
        b.setImageResource(icon);
        b.setImageTintList(ColorStateList.valueOf(tint));
        b.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        b.setBackground(pressable(c, fill, 100, stroke));
        int p = dp(c, 12);
        b.setPadding(p, p, p, p);
        b.setContentDescription(name);
        b.setOnClickListener(click);
        return b;
    }

    static LinearLayout column(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    static LinearLayout row(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    static LinearLayout.LayoutParams lp(int width, int height, float weight) {
        return new LinearLayout.LayoutParams(width, height, weight);
    }
}
