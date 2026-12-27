import app.lukas.phone.Gemini;
import app.lukas.phone.Json;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** One typed request with a made-up tool, over the app's own Gemini code. Key in GEMINI_KEY. */
public class GeminiTest {
    public static void main(String[] a) throws Exception {
        final CountDownLatch done = new CountDownLatch(1);
        final Gemini[] g = new Gemini[1];
        final StringBuilder said = new StringBuilder();
        final int[] audio = {0};
        final boolean[] called = {false};
        g[0] = new Gemini(new Gemini.Listener() {
            public void ready() { System.out.println("ready"); g[0].sendText("Use your tool to check the battery, then tell me."); }
            public void audio(byte[] p) { audio[0] += p.length; }
            public void heard(String t) { }
            public void said(String t) { said.append(t); }
            public void turnDone(boolean i) { if (called[0] && audio[0] > 0) done.countDown(); }
            public String tool(String n, Map<String, Object> args) { called[0] = true; System.out.println("tool " + n); return "Battery 73%"; }
            public void closed(String why) { System.out.println("closed: " + why); done.countDown(); }
        });
        java.lang.reflect.Method m = Class.forName("app.lukas.phone.Tools").getDeclaredMethod("declarations", boolean.class);
        m.setAccessible(true);
        @SuppressWarnings("unchecked")
        List<Object> decls = (List<Object>) m.invoke(null, true);
        System.out.println("declarations: " + decls.size());
        g[0].open(System.getenv("GEMINI_KEY"), "models/gemini-3.1-flash-live-preview", "Charon",
                "You are Lukas. Be brief.", decls, null);
        System.out.println(done.await(45, TimeUnit.SECONDS) ? "finished" : "timeout");
        System.out.println("tool called: " + called[0] + " | audio bytes: " + audio[0] + " | said: " + said);
        g[0].close();
        System.exit(0);
    }
}
