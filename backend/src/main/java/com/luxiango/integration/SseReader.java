package com.luxiango.integration;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;

/** 有大小上限的 SSE 解码器；连接结束时，未由空行封闭的事件不会被投递。 */
public final class SseReader {
    public record Frame(String event, String data) {}
    @FunctionalInterface
    public interface Sink { void accept(Frame frame) throws InterruptedException; }

    public static void read(InputStream input, Sink sink) throws IOException, InterruptedException {
        // 解码器跨底层字节块处理 UTF-8；遇到非法编码直接报错，不用替代字符掩盖损坏。
        var decoder = StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT);
        var reader = new BufferedReader(new InputStreamReader(input, decoder));
        StringBuilder line = new StringBuilder();
        StringBuilder data = new StringBuilder();
        String event = "";
        int size = 0;
        boolean previousCr = false;
        for (int ch; (ch = reader.read()) != -1;) {
            // CRLF 作为一个换行处理，同时兼容只有 CR 或 LF 的上游。
            if (ch == '\n' && previousCr) { previousCr = false; continue; }
            previousCr = ch == '\r';
            if (++size > 131072) throw new IOException("Agent event exceeds size limit");
            if (ch != '\n' && ch != '\r') { line.append((char) ch); continue; }
            String value = line.toString();
            line.setLength(0);
            if (value.isEmpty()) {
                // 空行才表示完整帧；空帧可供控制器转发为注释心跳。
                sink.accept(new Frame(event, data.length() == 0 ? "" : data.substring(0, data.length() - 1)));
                data.setLength(0);
                event = "";
                size = 0;
            } else if (!value.startsWith(":")) {
                // 注释行不进入业务数据；多行 data 用换行连接，并保留字段内容。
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
