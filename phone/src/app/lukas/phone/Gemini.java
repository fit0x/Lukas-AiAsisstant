package app.lukas.phone;

import java.net.URLEncoder;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** One Gemini Live conversation: voice and text in, voice and tool calls out. */
public final class Gemini {
    public interface Listener {
        void ready();
        void audio(byte[] pcm24k);
        void heard(String text);        // what the user said
        void said(String text);         // what Lukas is saying
        void turnDone(boolean interrupted);
        String tool(String name, Map<String, Object> args);
        void closed(String why);
    }

    private final Listener listener;
    private final ExecutorService sender = Executors.newSingleThreadExecutor();
    private final ExecutorService tools = Executors.newSingleThreadExecutor();
    private volatile WebSocket socket;
    private volatile boolean ready, closing;
    public volatile String resumeHandle;

    public Gemini(Listener listener) { this.listener = listener; }

    public boolean isReady() { return ready; }

    /** Connect on a new thread. declarations: the tools Lukas may call. */
    public void open(final String key, final String model, final String voice, final String system,
                     final List<Object> declarations, final String resume) {
        new Thread(() -> {
            String why = "";
            try {
                socket = new WebSocket("generativelanguage.googleapis.com",
                        "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key="
                                + URLEncoder.encode(key, "UTF-8"));
                socket.send(Json.write(Json.obj("setup", Json.obj(
                        "model", model,
                        "generationConfig", Json.obj(
                                "responseModalities", Json.arr("AUDIO"),
                                "speechConfig", Json.obj("voiceConfig", Json.obj("prebuiltVoiceConfig",
                                        Json.obj("voiceName", voice)))),
                        "systemInstruction", Json.obj("parts", Json.arr(Json.obj("text", system))),
                        "tools", Json.arr(Json.obj("functionDeclarations", declarations)),
                        "inputAudioTranscription", Json.obj(),
                        "outputAudioTranscription", Json.obj(),
                        "sessionResumption", Json.obj("handle", resume),
                        "contextWindowCompression", Json.obj("slidingWindow", Json.obj())))));
                String text;
                while ((text = socket.receive()) != null) handle(Json.map(Json.parse(text)));
                why = socket.closeReason;
            } catch (Exception e) {
                why = String.valueOf(e.getMessage());
            }
            ready = false;
            if (!closing) listener.closed(why.replace(key, "***"));
        }, "gemini").start();
    }

    private void handle(Map<String, Object> msg) {
        if (msg.containsKey("setupComplete")) {
            ready = true;
            listener.ready();
        }
        Map<String, Object> resume = Json.map(msg.get("sessionResumptionUpdate"));
        if (Json.bool(resume.get("resumable"))) resumeHandle = Json.str(resume.get("newHandle"));
        Map<String, Object> content = Json.map(msg.get("serverContent"));
        String heard = Json.str(Json.map(content.get("inputTranscription")).get("text"));
        if (!heard.isEmpty()) listener.heard(heard);
        String said = Json.str(Json.map(content.get("outputTranscription")).get("text"));
        if (!said.isEmpty()) listener.said(said);
        for (Object part : Json.list(Json.map(content.get("modelTurn")).get("parts"))) {
            String data = Json.str(Json.map(Json.map(part).get("inlineData")).get("data"));
            if (!data.isEmpty()) listener.audio(Base64.getDecoder().decode(data));
        }
        if (Json.bool(content.get("interrupted"))) listener.turnDone(true);
        else if (Json.bool(content.get("turnComplete"))) listener.turnDone(false);
        for (Object c : Json.list(Json.map(msg.get("toolCall")).get("functionCalls"))) {
            final Map<String, Object> call = Json.map(c);
            tools.execute(() -> {                   // off the reading thread: a confirmation can take a while
                String result;
                try {
                    result = listener.tool(Json.str(call.get("name")), Json.map(call.get("args")));
                } catch (Exception e) {
                    result = "Failed: " + e.getMessage();
                }
                send(Json.obj("toolResponse", Json.obj("functionResponses", Json.arr(Json.obj(
                        "id", call.get("id"), "name", call.get("name"), "response", Json.obj("result", result))))));
            });
        }
    }

    private void send(final Map<String, Object> msg) {
        if (sender.isShutdown()) return;
        sender.execute(() -> {
            try {
                WebSocket s = socket;
                if (s != null) s.send(Json.write(msg));
            } catch (Exception ignored) {
                // the reader notices a broken connection and reports it
            }
        });
    }

    public void sendText(String text) {
        send(Json.obj("realtimeInput", Json.obj("text", text)));
    }

    public void sendAudio(byte[] pcm16k, int length) {
        byte[] exact = new byte[length];
        System.arraycopy(pcm16k, 0, exact, 0, length);
        send(Json.obj("realtimeInput", Json.obj("audio", Json.obj(
                "data", Base64.getEncoder().encodeToString(exact), "mimeType", "audio/pcm;rate=16000"))));
    }

    public void audioEnd() {
        send(Json.obj("realtimeInput", Json.obj("audioStreamEnd", true)));
    }

    public void close() {
        closing = true;
        ready = false;
        sender.shutdownNow();
        tools.shutdownNow();
        WebSocket s = socket;
        if (s != null) s.close();
    }
}
