import { isIP } from "node:net";
export function sendJson(res, status, body, headers = {}) {
    const payload = JSON.stringify(body, null, 2);
    res.writeHead(status, {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": Buffer.byteLength(payload),
        ...headers,
    });
    res.end(payload);
}
export function sendError(res, error, headers = {}) {
    const extra = { ...headers };
    if (error.status === 429) {
        extra["Retry-After"] = "60";
    }
    sendJson(res, error.status, error.toBody(), extra);
}
export function sendText(res, status, body, contentType = "text/plain; charset=utf-8") {
    res.writeHead(status, {
        "Content-Type": contentType,
        "Content-Length": Buffer.byteLength(body),
    });
    res.end(body);
}
export function queryObject(url) {
    const out = {};
    for (const [key, value] of url.searchParams.entries()) {
        out[key] = value;
    }
    return out;
}
export function getClientIp(req, trustedProxyIps = []) {
    const remote = req.socket?.remoteAddress ?? "unknown";
    const normalize = (ip) => ip.startsWith("::ffff:") && isIP(ip.slice(7)) === 4 ? ip.slice(7) : ip;
    const trusted = new Set(trustedProxyIps.map(normalize));
    if (!trusted.has(normalize(remote)))
        return remote;
    const forwarded = req.headers["x-forwarded-for"];
    const hops = (Array.isArray(forwarded) ? forwarded.join(",") : forwarded ?? "")
        .split(",").map((ip) => ip.trim());
    if (hops.some((ip) => !isIP(ip)))
        return remote;
    for (let i = hops.length - 1; i >= 0; i--) {
        if (!trusted.has(normalize(hops[i])))
            return hops[i];
    }
    return hops[0] ?? remote;
}
export function corsHeaders(origin, reqOrigin) {
    const allowOrigin = origin === "*" ? "*" : reqOrigin ?? origin;
    const headers = {
        "Access-Control-Allow-Origin": allowOrigin,
        "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, X-API-Key, Authorization",
        "Access-Control-Max-Age": "86400",
    };
    if (origin !== "*") {
        headers.Vary = "Origin";
    }
    return headers;
}
export function isOriginAllowed(configured, reqOrigin) {
    if (configured === "*")
        return true;
    if (!reqOrigin)
        return true;
    const allowed = configured
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    return allowed.includes(reqOrigin);
}
//# sourceMappingURL=http.js.map