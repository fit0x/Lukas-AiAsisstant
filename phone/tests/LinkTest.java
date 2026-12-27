import app.lukas.phone.PcLink;
import java.util.Map;

/** The phone's link code against the real PC server: java LinkTest <port> <code> [relay host] */
public class LinkTest {
    static PcLink link;

    public static void main(String[] a) throws Exception {
        final int port = Integer.parseInt(a[0]);
        link = new PcLink(new PcLink.Handler() {
            public void welcome(Map<String, Object> m) {
                System.out.println("welcome assistant=" + m.get("assistant") + " key=" + m.get("gemini_key"));
                new Thread(() -> {
                    System.out.println("pc answered: " + link.ask("what time is it — مرحبا", 20));
                    try {
                        String jpg = link.request("pc_frame", app.lukas.phone.Json.obj("max", 640, "q", 40), 20);
                        System.out.println("pc screen bytes: " + java.util.Base64.getDecoder().decode(jpg).length);
                    } catch (Exception e) {
                        System.out.println("pc screen failed: " + e.getMessage());
                    }
                    link.ping();
                }).start();
            }
            public String run(String tool, Map<String, Object> args) {
                System.out.println("phone ran " + tool + " " + args);
                if (tool.equals("view_frame")) {
                    byte[] frame = new byte[((Number) args.get("size")).intValue()];
                    java.util.Arrays.fill(frame, (byte) 7);
                    return java.util.Base64.getEncoder().encodeToString(frame);
                }
                if (tool.equals("view_input")) throw new IllegalStateException("Stopped on the phone.");
                if (tool.equals("phone_ring")) new Thread(() -> {
                    try { Thread.sleep(500); } catch (InterruptedException ignored) { }
                    link.close();
                }).start();
                if (tool.equals("confirm")) return String.valueOf(args.get("text").equals("yes please"));
                return "battery 80% ✓";
            }
            public void closed() { System.out.println("closed"); }
        });
        try {
            if (a.length > 2) link.runRelay(a[2], 8883, true, a[1], "Test phone");
            else link.run("127.0.0.1", port, a[1], "Test phone");
        } catch (Exception e) {
            System.out.println("ended: " + e.getClass().getSimpleName());
        }
        System.exit(0);
    }
}
