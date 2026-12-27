package app.lukas.phone;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.SecretKey;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

/** The phone end of the link to the PC, direct or through a relay. Matches app/core/phone_link.py. */
public final class PcLink {
    public static final int PORT = 8766;
    private static final String ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
    private static final int MAX_FRAME = 2_000_000;
    private static final long SILENCE = 100_000;            // no word from the PC while connecting: give up

    public interface Handler {
        /** The PC accepted us; msg holds what the phone needs to run by itself. */
        void welcome(Map<String, Object> msg);

        /** The PC asks the phone to do something; return the answer. */
        String run(String tool, Map<String, Object> args) throws Exception;

        void closed();
    }

    /** One encrypted connection, however it travels. */
    private interface Wire {
        void write(byte[] plain) throws Exception;

        byte[] read() throws Exception;         // the next message from the PC

        void keepAlive() throws IOException;

        void close();
    }

    private final Handler handler;
    private final Map<Long, Object[]> waiting = new ConcurrentHashMap<>();
    private volatile Wire wire;
    private volatile boolean ready, relayed;
    private volatile Socket socket;
    private volatile long heard, pinged;
    private long next;

    public PcLink(Handler handler) { this.handler = handler; }

    public boolean connected() { return ready; }

    /** True when the current link goes through the relay. */
    public boolean relayed() { return relayed; }

    public static String normalise(String code) {
        StringBuilder b = new StringBuilder();
        for (char c : code.toUpperCase(java.util.Locale.ROOT).toCharArray()) if (ALPHABET.indexOf(c) >= 0) b.append(c);
        return b.toString();
    }

    public static byte[] masterKey(String code) throws GeneralSecurityException {
        PBEKeySpec spec = new PBEKeySpec(normalise(code).toCharArray(),
                "lukas-phone-link-v1".getBytes(StandardCharsets.UTF_8), 100_000, 256);
        return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();
    }

    private static byte[] hmac(byte[] key, byte[]... parts) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        for (byte[] p : parts) mac.update(p);
        return mac.doFinal();
    }

    private static byte[] direction(byte[] master, String label, byte[] c, byte[] s) throws GeneralSecurityException {
        return hmac(master, label.getBytes(StandardCharsets.UTF_8), c, s);
    }

    static String relayTopic(byte[] master) throws GeneralSecurityException {
        byte[] h = hmac(master, "topic".getBytes(StandardCharsets.UTF_8));
        StringBuilder b = new StringBuilder("lukas/");
        for (int i = 0; i < 16; i++) b.append(String.format("%02x", h[i] & 255));
        return b.toString();
    }

    private static byte[] gcm(int mode, byte[] key, long counter, byte[] data, int from) throws GeneralSecurityException {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        SecretKey k = new SecretKeySpec(key, "AES");
        byte[] nonce = ByteBuffer.allocate(12).putInt(0).putLong(counter).array();
        cipher.init(mode, k, new GCMParameterSpec(128, nonce));
        return cipher.doFinal(data, from, data.length - from);
    }

    private static byte[] random16() {
        byte[] b = new byte[16];
        new SecureRandom().nextBytes(b);
        return b;
    }

    private static byte[] join(byte[]... parts) {
        int n = 0;
        for (byte[] p : parts) n += p.length;
        ByteBuffer b = ByteBuffer.allocate(n);
        for (byte[] p : parts) b.put(p);
        return b.array();
    }

    /** Ask every network this phone is on (Wi-Fi, its own hotspot) where the PC is. */
    public static String find() {
        Set<InetAddress> targets = new LinkedHashSet<>();
        try {
            for (NetworkInterface n : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!n.isUp() || n.isLoopback()) continue;
                for (InterfaceAddress a : n.getInterfaceAddresses()) if (a.getBroadcast() != null) targets.add(a.getBroadcast());
            }
            targets.add(InetAddress.getByName("255.255.255.255"));
        } catch (IOException ignored) {
            // no network list: the saved address is still tried
        }
        try (DatagramSocket u = new DatagramSocket()) {
            u.setBroadcast(true);
            u.setSoTimeout(1500);
            byte[] q = "LUKAS?".getBytes(StandardCharsets.UTF_8);
            for (InetAddress to : targets) {
                try {
                    u.send(new DatagramPacket(q, q.length, to, PORT));
                } catch (IOException ignored) {
                    // that network does not allow it
                }
            }
            byte[] buf = new byte[16];
            DatagramPacket p = new DatagramPacket(buf, buf.length);
            u.receive(p);
            if (new String(buf, 0, p.getLength(), StandardCharsets.UTF_8).equals("LUKAS!")) {
                return p.getAddress().getHostAddress();
            }
        } catch (IOException ignored) {
            // no answer: not on the same network, or the PC is off
        }
        return "";
    }

    /** Connect straight to the PC and serve until the link drops. Blocks. */
    public void run(String host, int port, String code, String deviceName) throws Exception {
        final byte[] master = masterKey(code);
        final Socket s = new Socket();
        socket = s;
        try {
            s.connect(new InetSocketAddress(host, port), 5000);
            s.setSoTimeout((int) SILENCE);          // until the PC has answered
            final OutputStream out = s.getOutputStream();
            final DataInputStream in = new DataInputStream(s.getInputStream());
            byte[] mine = random16(), theirs = new byte[16];
            out.write(join("LKS1".getBytes(StandardCharsets.UTF_8), mine));
            out.flush();
            in.readFully(theirs);
            final byte[] tx = direction(master, "c2p", mine, theirs), rx = direction(master, "p2c", mine, theirs);
            serve(new Wire() {
                private long sent, got;

                public void write(byte[] plain) throws Exception {
                    byte[] box = gcm(Cipher.ENCRYPT_MODE, tx, sent++, plain, 0);
                    out.write(ByteBuffer.allocate(4 + box.length).putInt(box.length).put(box).array());
                    out.flush();
                }

                public byte[] read() throws Exception {
                    int n = in.readInt();
                    if (n < 16 || n > MAX_FRAME) throw new IOException("bad frame");
                    byte[] box = new byte[n];
                    in.readFully(box);
                    return gcm(Cipher.DECRYPT_MODE, rx, got++, box, 0);
                }

                public void keepAlive() { }

                public void close() {
                    try { s.close(); } catch (IOException ignored) { }
                }
            }, false, deviceName);
        } finally {
            socket = null;
            s.close();
        }
    }

    /** Connect through a relay and serve until the link drops. Blocks. */
    public void runRelay(String host, int port, boolean tls, String code, String deviceName) throws Exception {
        final byte[] master = masterKey(code);
        final String topic = relayTopic(master);
        final Mqtt mq = new Mqtt(host, port, tls);
        try {
            mq.subscribe(topic + "/down");
            final byte[] mine = random16();
            mq.publish(topic + "/up", join(new byte[]{'H'}, mine));
            byte[] theirs = null;
            long until = System.currentTimeMillis() + 8000;
            while (theirs == null) {
                long left = until - System.currentTimeMillis();
                if (left <= 0) throw new SocketTimeoutException("the PC did not answer");
                byte[] m = mq.receive((int) left);
                if (m != null && m.length == 33 && m[0] == 'S' && Arrays.equals(Arrays.copyOfRange(m, 1, 17), mine))
                    theirs = Arrays.copyOfRange(m, 17, 33);
            }
            final byte[] tx = direction(master, "c2p", mine, theirs), rx = direction(master, "p2c", mine, theirs);
            serve(new Wire() {
                private long sent, got = -1;

                public void write(byte[] plain) throws Exception {
                    long n = sent++;
                    mq.publish(topic + "/up", join(new byte[]{'F'}, mine, ByteBuffer.allocate(8).putLong(n).array(),
                            gcm(Cipher.ENCRYPT_MODE, tx, n, plain, 0)));
                }

                public byte[] read() throws Exception {
                    while (true) {
                        byte[] m = mq.receive(0);
                        // skip anything that is not a new, genuine frame of this session
                        if (m == null || m.length < 41 || m[0] != 'F'
                                || !Arrays.equals(Arrays.copyOfRange(m, 1, 17), mine)) continue;
                        long n = ByteBuffer.wrap(m, 17, 8).getLong();
                        if (n <= got) continue;
                        try {
                            byte[] plain = gcm(Cipher.DECRYPT_MODE, rx, n, m, 25);
                            got = n;
                            return plain;
                        } catch (GeneralSecurityException forged) {
                            // ignore it
                        }
                    }
                }

                public void keepAlive() throws IOException { mq.ping(); }

                public void close() { mq.close(); }
            }, true, deviceName);
        } finally {
            mq.close();
        }
    }

    private void serve(Wire w, boolean throughRelay, String deviceName) throws Exception {
        synchronized (this) { wire = w; }
        relayed = throughRelay;
        heard = System.currentTimeMillis();
        pinged = 0;
        try {
            send(Json.obj("type", "hello", "name", deviceName));
            while (wire == w) {
                byte[] data = w.read();
                heard = System.currentTimeMillis();
                handle(Json.map(Json.parse(new String(data, StandardCharsets.UTF_8))));
            }
        } finally {
            ready = false;
            synchronized (this) { wire = null; }
            for (Object[] slot : waiting.values()) ((CountDownLatch) slot[0]).countDown();
            handler.closed();
        }
    }

    private void handle(final Map<String, Object> msg) {
        String type = Json.str(msg.get("type"));
        if (type.equals("welcome")) {
            if (socket != null) {
                try { socket.setSoTimeout(0); } catch (IOException ignored) { }
            }
            ready = true;
            handler.welcome(msg);
        } else if (type.equals("res")) {
            Object[] slot = waiting.get(Json.num(msg.get("id"), -1));
            if (slot != null) {
                slot[1] = Json.str(msg.get("result"));
                slot[2] = Json.bool(msg.get("ok"));
                ((CountDownLatch) slot[0]).countDown();
            }
        } else if (type.equals("req")) {
            new Thread(() -> {
                String result;
                boolean ok = true;
                try {
                    result = handler.run(Json.str(msg.get("tool")), Json.map(msg.get("args")));
                } catch (Exception e) {
                    ok = false;
                    result = String.valueOf(e.getMessage());
                }
                try {
                    send(Json.obj("type", "res", "id", msg.get("id"), "ok", ok, "result", result));
                } catch (Exception ignored) {
                    // the link dropped while we worked
                }
            }, "pc-request").start();
        }
    }

    private synchronized void send(Map<String, Object> msg) throws Exception {
        if (wire == null) throw new IOException("not connected");
        wire.write(Json.write(msg).getBytes(StandardCharsets.UTF_8));
    }

    /** Call every half minute: keeps the link open and drops it if the last ping was never answered. */
    public void ping() {
        try {
            if (!ready) return;
            long now = System.currentTimeMillis();
            if (pinged > 0 && heard < pinged && now - pinged > 15_000) {
                close();
                return;
            }
            pinged = now;
            send(Json.obj("type", "ping"));
            Wire w = wire;
            if (w != null) w.keepAlive();
        } catch (Exception e) {
            close();
        }
    }

    /** Ping and wait for the answer; drop the link if none comes. */
    public void check(int waitMs) {
        if (!ready) return;
        pinged = 0;
        long sent = System.currentTimeMillis();
        ping();
        try {
            Thread.sleep(waitMs);
        } catch (InterruptedException e) {
            return;
        }
        if (ready && heard < sent) close();
    }

    /** Ask the PC to do something and wait for its answer. */
    public String ask(String text, int seconds) {
        try {
            return request("ask_pc", Json.obj("text", text), seconds);
        } catch (IOException e) {
            return e.getMessage();
        }
    }

    /** One request to the PC. Throws, with the reason, if it did not work. */
    public String request(String tool, Map<String, Object> args, int seconds) throws IOException {
        if (!ready) throw new IOException("The PC is not connected.");
        long id;
        synchronized (this) { id = ++next; }
        Object[] slot = {new CountDownLatch(1), "The PC did not answer in time.", Boolean.FALSE};
        waiting.put(id, slot);
        try {
            send(Json.obj("type", "req", "id", id, "tool", tool, "args", args));
            ((CountDownLatch) slot[0]).await(seconds, TimeUnit.SECONDS);
        } catch (Exception e) {
            throw new IOException("The PC link failed: " + e.getMessage());
        } finally {
            waiting.remove(id);
        }
        if (!(Boolean) slot[2]) throw new IOException(Json.str(slot[1]));
        return Json.str(slot[1]);
    }

    public void close() {
        Wire w = wire;
        if (w != null) w.close();
    }
}
