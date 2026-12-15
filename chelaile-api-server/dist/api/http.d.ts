import type { IncomingMessage, ServerResponse } from "node:http";
import { ApiError } from "./errors.js";
export interface ResponseHeaders {
    [name: string]: string;
}
export declare function sendJson(res: ServerResponse, status: number, body: unknown, headers?: ResponseHeaders): void;
export declare function sendError(res: ServerResponse, error: ApiError, headers?: ResponseHeaders): void;
export declare function sendText(res: ServerResponse, status: number, body: string, contentType?: string): void;
export declare function queryObject(url: URL): Record<string, string>;
export declare function getClientIp(req: IncomingMessage, trustedProxyIps?: string[]): string;
export declare function corsHeaders(origin: string, reqOrigin?: string): ResponseHeaders;
export declare function isOriginAllowed(configured: string, reqOrigin?: string): boolean;
//# sourceMappingURL=http.d.ts.map