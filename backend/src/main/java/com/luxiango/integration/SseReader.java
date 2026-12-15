package com.luxiango.integration;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;

/** Bounded SSE decoder. An unfinished event at EOF is deliberately not dispatched. */
public final class SseReader {
    public record Frame(String event, String data) {}
    @FunctionalInterface
    public interface Sink { void accept(Frame frame) throws InterruptedException; }

    public static void read(InputStream input, Sink sink) throws IOException, InterruptedException {
        var decoder = StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT);
        var reader = new BufferedReader(new InputStreamReader(input, decoder));
        StringBuilder line = new StringBuilder();
        StringBuilder data = new StringBuilder();
        String event = "";
        int size = 0;
        boolean previousCr = false;
        for (int ch; (ch = reader.read()) != -1;) {
            if (ch == '\n' && previousCr) { previousCr = false; continue; }
            previousCr = ch == '\r';
            if (++size > 131072) throw new IOException("Agent event exceeds size limit");
            if (ch != '\n' && ch != '\r') { line.append((char) ch); continue; }
            String value = line.toString();
            line.setLength(0);
            if (value.isEmpty()) {
                sink.accept(new Frame(event, data.length() == 0 ? "" : data.substring(0, data.length() - 1)));
                data.setLength(0);
                event = "";
                size = 0;
            } else if (!value.startsWith(":")) {
                int colon = value.indexOf(':');
                String field = colon < 0 ? value : value.substring(0, colon);
                String content = colon < 0 ? "" : value.substring(colon + 1);
                if (content.startsWith(" ")) content = content.substring(1);
                if (field.equals("event")) event = content;
                if (field.equals("data")) data.append(content).append('\n');
            }
        }
    }

    private SseReader() {}
}
