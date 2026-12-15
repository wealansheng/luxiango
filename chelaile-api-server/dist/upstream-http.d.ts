import { Buffer } from "node:buffer";
export declare const MAX_UPSTREAM_BODY_BYTES: number;
export declare function decompress(buffer: Buffer, encoding: string | undefined): Buffer;
export declare function isCloudflareWorker(): boolean;
export declare function readResponseText(res: Response): Promise<string>;
interface RequestOptions {
    headers: Record<string, string>;
    timeoutMs: number;
    fetchTimeoutMs?: number;
    fetchAttempts?: number;
}
export declare function requestText(url: URL, options: RequestOptions): Promise<string>;
export {};
//# sourceMappingURL=upstream-http.d.ts.map