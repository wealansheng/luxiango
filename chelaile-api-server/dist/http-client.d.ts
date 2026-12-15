export { decompress, isCloudflareWorker } from "./upstream-http.js";
import { BASE_DOMAIN, BASE_URL, DEFAULT_PARAMS } from "./constants.js";
export { BASE_DOMAIN, BASE_URL, DEFAULT_PARAMS };
export declare function cryptoSign(params: Record<string, string>): string;
export declare function decryptResult(ciphertext: string): string;
export declare function parseEncryptedEnvelope(raw: string): unknown;
export declare function request<T = unknown>(url: string, params: Record<string, string>): Promise<T>;
export declare function requestPlain<T = unknown>(url: string, params: Record<string, string>): Promise<T>;
export declare function requestRaw<T = unknown>(url: string, params: Record<string, string>): Promise<T>;
//# sourceMappingURL=http-client.d.ts.map