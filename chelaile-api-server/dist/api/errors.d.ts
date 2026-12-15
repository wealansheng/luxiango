import { z } from "zod";
export interface ApiErrorBody {
    error: {
        code: string;
        message: string;
        hint?: string;
        details?: unknown;
    };
}
export declare class ApiError extends Error {
    readonly status: number;
    readonly code: string;
    readonly hint?: string;
    readonly details?: unknown;
    constructor(status: number, code: string, message: string, options?: {
        hint?: string;
        details?: unknown;
    });
    toBody(): ApiErrorBody;
}
export declare function validationError(error: z.ZodError): ApiError;
export declare function notFound(pathname: string): ApiError;
export declare function methodNotAllowed(method: string, pathname: string): ApiError;
export declare function unauthorized(): ApiError;
export declare function rateLimited(retryAfterSeconds: number): ApiError;
export declare function toApiError(error: unknown): ApiError;
//# sourceMappingURL=errors.d.ts.map