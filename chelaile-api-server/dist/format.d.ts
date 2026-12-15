import { z } from "zod";
export declare enum ResponseFormat {
    MARKDOWN = "markdown",
    JSON = "json"
}
export declare const ResponseFormatSchema: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
export type ToolResult = {
    content: {
        type: "text";
        text: string;
    }[];
    structuredContent?: Record<string, unknown>;
    isError?: boolean;
};
export declare function truncate(text: string, note?: string): string;
export declare function ok(text: string, structured?: Record<string, unknown>): ToolResult;
export declare function failure(message: string, hint?: string): ToolResult;
export declare function toUpstreamError(error: unknown): ToolResult;
export declare function sanitizeDistance(d?: number): number | undefined;
export declare function roundCoord(n: number | undefined): number;
export declare function pickFormat<T>(format: ResponseFormat, markdown: () => string, data: T): ToolResult;
//# sourceMappingURL=format.d.ts.map