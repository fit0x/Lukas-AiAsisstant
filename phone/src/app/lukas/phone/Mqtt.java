package app.lukas.phone;

import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;

import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;

/** Just enough MQTT 3.1.1 to pass the PC link through a public relay. Matches app/core/mqtt.py. */
final class Mqtt {
    private static final int MAX = 2_000_000;
    private final Socket socket;
    private final DataInputStream in;
    private final OutputStream out;

    Mqtt(String host, int port, boolean tls) throws IOException {
        Socket plain = new Socket();
        plain.connect(new InetSocketAddress(host, port), 10_000);
        plain.setSoTimeout(12_000);
        if (tls) {
            SSLSocket s = (SSLSocket) ((SSLSocketFactory) SSLSocketFactory.getDefault()).createSocket(plain, host, port, true);
            SSLParameters p = s.getSSLParameters();
            p.setEndpointIdentificationAlgorithm("HTTPS");      // check the certificate really is for this host
            s.setSSLParameters(p);
            s.startHandshake();
            socket = s;
        } else {
            socket = plain;
        }
        in = new DataInputStream(socket.getInputStream());
        out = socket.getOutputStream();
        byte[] id = new byte[8];
        new SecureRandom().nextBytes(id);
        StringBuilder name = new StringBuilder("lk");
        for (byte b : id) name.append(String.format("%02x", b & 255));
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        text(body, "MQTT");
        body.write(4);                  // protocol level
        body.write(2);                  // clean session
        body.write(0);                  // keep-alive 0: a sleeping phone is not thrown off
        body.write(0);
        text(body, name.toString());
        send(0x10, body.toByteArray());
        int head = in.readUnsignedByte();
        byte[] ack = body(in);
        if ((head & 0xF0) != 0x20 || ack.length < 2 || ack[1] != 0) throw new IOException("the relay refused the connection");
    }

    private static void text(ByteArrayOutputStream to, String s) {
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        to.write(b.length >> 8);
        to.write(b.length & 255);
        to.write(b, 0, b.length);
    }

    private synchronized void send(int head, byte[] body) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream(body.length + 5);
        b.write(head);
        int n = body.length;
        do {
            int digit = n & 127;
            n >>= 7;
            b.write(n > 0 ? digit | 128 : digit);
        } while (n > 0);
        b.write(body, 0, body.length);
        out.write(b.toByteArray());
        out.flush();
    }

    private static byte[] body(DataInputStream in) throws IOException {
        int size = 0, shift = 0, b;
        do {
            b = in.readUnsignedByte();
            size |= (b & 127) << shift;
            shift += 7;
            if (shift > 28) throw new IOException("bad packet");
        } while ((b & 128) != 0);
        if (size > MAX) throw new IOException("packet too large");
        byte[] data = new byte[size];
        in.readFully(data);
        return data;
    }

    void subscribe(String topic) throws IOException {
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        body.write(0);
        body.write(1);                  // packet id
        text(body, topic);
        body.write(0);                  // at most once
        send(0x82, body.toByteArray());
        int head = in.readUnsignedByte();
        byte[] ack = body(in);
        if ((head & 0xF0) != 0x90 || ack.length < 3 || ack[2] == (byte) 0x80) throw new IOException("subscription refused");
    }

    void publish(String topic, byte[] payload) throws IOException {
        ByteArrayOutputStream body = new ByteArrayOutputStream(payload.length + 64);
        text(body, topic);
        body.write(payload, 0, payload.length);
        send(0x30, body.toByteArray());
    }

    void ping() throws IOException { send(0xC0, new byte[0]); }

    /** The next published payload; null for anything else, or after `waitMs` of silence (0 = wait for ever). */
    byte[] receive(int waitMs) throws IOException {
        int head;
        socket.setSoTimeout(waitMs);
        try {
            head = in.readUnsignedByte();
        } catch (SocketTimeoutException quiet) {
            return null;
        }
        socket.setSoTimeout(30_000);    // the rest of a packet follows at once
        byte[] data = body(in);
        if ((head & 0xF0) != 0x30 || data.length < 2) return null;
        int n = 2 + ((data[0] & 255) << 8 | (data[1] & 255));
        if (n > data.length) throw new IOException("bad packet");
        byte[] payload = new byte[data.length - n];
        System.arraycopy(data, n, payload, 0, payload.length);
        return payload;
    }

    void close() {
        try { socket.close(); } catch (IOException ignored) { }
    }
}
