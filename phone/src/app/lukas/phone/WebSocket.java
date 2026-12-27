package app.lukas.phone;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Base64;

import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;

/** A small secure WebSocket client (RFC 6455), enough for the Gemini Live service. */
public final class WebSocket {
    private static final int MAX = 16_000_000;
    private final SecureRandom random = new SecureRandom();
    private final SSLSocket socket;
    private final DataInputStream in;
    private final OutputStream out;
    public String closeReason = "";

    public WebSocket(String host, String path) throws IOException {
        Socket plain = new Socket();
        plain.connect(new InetSocketAddress(host, 443), 10_000);
        socket = (SSLSocket) ((SSLSocketFactory) SSLSocketFactory.getDefault()).createSocket(plain, host, 443, true);
        SSLParameters p = socket.getSSLParameters();
        p.setEndpointIdentificationAlgorithm("HTTPS");      // check the certificate really is for this host
        socket.setSSLParameters(p);
        socket.setSoTimeout(20_000);
        socket.startHandshake();
        in = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
        out = socket.getOutputStream();
        byte[] nonce = new byte[16];
        random.nextBytes(nonce);
        String request = "GET " + path + " HTTP/1.1\r\nHost: " + host + "\r\nUpgrade: websocket\r\n"
                + "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: "
                + Base64.getEncoder().encodeToString(nonce) + "\r\n\r\n";
        out.write(request.getBytes(StandardCharsets.US_ASCII));
        out.flush();
        String status = line();
        while (!line().isEmpty()) {
            // skip the response headers
        }
        if (!status.contains(" 101")) throw new IOException("Server refused: " + status);
        socket.setSoTimeout(0);
    }

    private String line() throws IOException {
        StringBuilder b = new StringBuilder();
        int c;
        while ((c = in.read()) >= 0 && c != '\n') {
            if (c != '\r') b.append((char) c);
            if (b.length() > 8000) break;
        }
        return b.toString();
    }

    public void send(String text) throws IOException {
        frame(1, text.getBytes(StandardCharsets.UTF_8));
    }

    private synchronized void frame(int opcode, byte[] data) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream(data.length + 14);
        b.write(0x80 | opcode);
        if (data.length < 126) {
            b.write(0x80 | data.length);
        } else if (data.length < 65536) {
            b.write(0x80 | 126);
            b.write(data.length >> 8);
            b.write(data.length & 255);
        } else {
            b.write(0x80 | 127);
            for (int s = 56; s >= 0; s -= 8) b.write((int) (((long) data.length >> s) & 255));
        }
        byte[] mask = new byte[4];
        random.nextBytes(mask);
        b.write(mask, 0, 4);
        for (int i = 0; i < data.length; i++) b.write(data[i] ^ mask[i & 3]);
        out.write(b.toByteArray());
        out.flush();
    }

    /** The next whole message, or null when the connection closes. */
    public String receive() throws IOException {
        ByteArrayOutputStream message = new ByteArrayOutputStream();
        while (true) {
            int first = in.read();
            if (first < 0) return null;
            int second = in.readUnsignedByte();
            long length = second & 127;
            if (length == 126) length = in.readUnsignedShort();
            else if (length == 127) length = in.readLong();
            if (length < 0 || length + message.size() > MAX) throw new IOException("message too large");
            byte[] mask = null;
            if ((second & 128) != 0) {
                mask = new byte[4];
                in.readFully(mask);
            }
            byte[] data = new byte[(int) length];
            in.readFully(data);
            if (mask != null) for (int i = 0; i < data.length; i++) data[i] ^= mask[i & 3];
            int opcode = first & 15;
            if (opcode == 8) {
                if (data.length > 2) closeReason = new String(data, 2, data.length - 2, StandardCharsets.UTF_8);
                return null;
            }
            if (opcode == 9) {
                frame(10, data);
                continue;
            }
            if (opcode == 10) continue;
            message.write(data, 0, data.length);
            if ((first & 128) != 0) return new String(message.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    public void close() {
        try { socket.close(); } catch (IOException ignored) { }
    }
}
