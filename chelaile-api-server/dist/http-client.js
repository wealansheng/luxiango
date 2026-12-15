import { createHash, createDecipheriv } from "node:crypto";
import { requestText } from "./upstream-http.js";
export { decompress, isCloudflareWorker } from "./upstream-http.js";
import { AES_KEY, BASE_DOMAIN, BASE_URL, DEFAULT_PARAMS, REQUEST_HEADERS, REQUEST_TIMEOUT_MS, SIGN_SALT, } from "./constants.js";
export { BASE_DOMAIN, BASE_URL, DEFAULT_PARAMS };
export function cryptoSign(params) {
    const str = Object.entries(params)
        .map(([k, v]) => `"${k}"="${v}"`)
        .join("&") + SIGN_SALT;
    return createHash("md5").update(str).digest("hex");
}
export function decryptResult(ciphertext) {
    const key = Buffer.from(AES_KEY, "utf8");
    // ECB has no IV. Node accepts `null`; Workers' node:crypto requires a
    // non-null value, so pass an empty buffer (valid for ECB in both runtimes).
    const decipher = createDecipheriv("aes-256-ecb", key, Buffer.alloc(0));
    let decrypted = decipher.update(ciphertext, "base64", "utf8");
    decrypted += decipher.final("utf8");
    return decrypted;
}
export function parseEncryptedEnvelope(raw) {
    const jsonStart = raw.indexOf("{");
    if (jsonStart < 0)
        throw new Error("Upstream response is not JSON");
    let depth = 0;
    let jsonEnd = jsonStart;
    for (let i = jsonStart; i < raw.length; i++) {
        if (raw[i] === "{")
            depth++;
        else if (raw[i] === "}")
            depth--;
        if (depth === 0) {
            jsonEnd = i + 1;
            break;
        }
    }
    const envelope = JSON.parse(raw.substring(jsonStart, jsonEnd));
    const data = envelope.jsonr?.data;
    if (!data)
        throw new Error("Upstream response missing jsonr.data");
    if (data.encryptResult) {
        return JSON.parse(decryptResult(data.encryptResult));
    }
    return data;
}
function rawGet(url) {
    return requestText(url, {
        headers: REQUEST_HEADERS,
        timeoutMs: REQUEST_TIMEOUT_MS,
        fetchTimeoutMs: 20_000,
        fetchAttempts: 2,
    }).then((body) => ({ body }));
}
export async function request(url, params) {
    const signed = { ...params, cryptoSign: cryptoSign(params) };
    const u = new URL(url);
    u.search = new URLSearchParams(signed).toString();
    const { body } = await rawGet(u);
    return parseEncryptedEnvelope(body);
}
export async function requestPlain(url, params) {
    const u = new URL(url);
    u.search = new URLSearchParams(params).toString();
    const { body } = await rawGet(u);
    const json = JSON.parse(body);
    if (!json.data)
        throw new Error("Upstream plain response missing data");
    return json.data;
}
// For endpoints that return plain JSON with no encryption envelope (e.g. the
// geocoder, which proxies an upstream map service). Signs the params and
// parses the entire response body as JSON.
export async function requestRaw(url, params) {
    const signed = { ...params, cryptoSign: cryptoSign(params) };
    const u = new URL(url);
    u.search = new URLSearchParams(signed).toString();
    const { body } = await rawGet(u);
    return JSON.parse(body);
}
//# sourceMappingURL=http-client.js.map