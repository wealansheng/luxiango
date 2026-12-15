import { CHARACTER_LIMIT } from "./constants.js";
import { z } from "zod";
export var ResponseFormat;
(function (ResponseFormat) {
    ResponseFormat["MARKDOWN"] = "markdown";
    ResponseFormat["JSON"] = "json";
})(ResponseFormat || (ResponseFormat = {}));
export const ResponseFormatSchema = z
    .nativeEnum(ResponseFormat)
    .default(ResponseFormat.MARKDOWN)
    .describe("Output format: 'markdown' for human-readable text, 'json' for full structured data");
export function truncate(text, note) {
    if (text.length <= CHARACTER_LIMIT)
        return text;
    const suffix = `\n\n…[Response truncated at ${CHARACTER_LIMIT} chars${note ? `; ${note}` : ""}]`;
    return text.slice(0, CHARACTER_LIMIT - suffix.length) + suffix;
}
export function ok(text, structured) {
    return {
        content: [{ type: "text", text: truncate(text) }],
        ...(structured ? { structuredContent: structured } : {}),
    };
}
export function failure(message, hint) {
    const text = hint ? `Error: ${message}\nHint: ${hint}` : `Error: ${message}`;
    return { content: [{ type: "text", text }], isError: true };
}
export function toUpstreamError(error) {
    if (error instanceof Error) {
        if (error.message.includes("timed out")) {
            return failure(error.message, "Upstream is slow; retry or reduce scope.");
        }
        return failure(error.message);
    }
    return failure(String(error));
}
// JSON mode exposes structuredContent so programmatic callers can consume the
// raw data without re-parsing the text payload. Markdown mode intentionally
// omits structuredContent — some clients (notably Claude Code) render
// structuredContent in place of the text content, which defeats the purpose
// of asking for human-readable output.
// Upstream returns ~13_000_000m when the caller's lat/lng is missing — that's
// the distance from (0,0) to the stop. Treat anything over 5_000_000m (5000km,
// well beyond any plausible bus query) as "unknown".
export function sanitizeDistance(d) {
    if (d == null || d < 0 || d > 5_000_000)
        return undefined;
    return d;
}
// Round a coordinate to 6 decimal places (~11cm precision). Eliminates the
// `31.233206000000006` floating-point tails that come straight from upstream.
export function roundCoord(n) {
    if (n == null || !Number.isFinite(n))
        return 0;
    return Math.round(n * 1_000_000) / 1_000_000;
}
export function pickFormat(format, markdown, data) {
    if (format === ResponseFormat.JSON) {
        return ok(JSON.stringify(data, null, 2), {
            data: data,
        });
    }
    return ok(markdown());
}
//# sourceMappingURL=format.js.map