import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { ResponseFormat } from "../format.js";
import type { RawTransitResponse, TransitPlanResult } from "../types.js";
export declare const TransitInput: z.ZodObject<{
    city_id: z.ZodString;
    origin_name: z.ZodString;
    origin_lat: z.ZodString;
    origin_lng: z.ZodString;
    dest_name: z.ZodString;
    dest_lat: z.ZodString;
    dest_lng: z.ZodString;
    strategy: z.ZodDefault<z.ZodEnum<["0", "1", "2", "3"]>>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    origin_name: string;
    origin_lat: string;
    origin_lng: string;
    dest_name: string;
    dest_lat: string;
    dest_lng: string;
    strategy: "1" | "2" | "0" | "3";
}, {
    city_id: string;
    origin_name: string;
    origin_lat: string;
    origin_lng: string;
    dest_name: string;
    dest_lat: string;
    dest_lng: string;
    response_format?: ResponseFormat | undefined;
    strategy?: "1" | "2" | "0" | "3" | undefined;
}>;
export declare function fmtHHMM(t?: string): string;
export declare function reshape(raw: RawTransitResponse, strategy?: "0" | "1" | "2" | "3"): TransitPlanResult;
export interface TransitPlanArgs {
    cityId: string;
    originName: string;
    originLat: string;
    originLng: string;
    destName: string;
    destLat: string;
    destLng: string;
    strategy: "0" | "1" | "2" | "3";
}
export declare function fetchTransitPlan(args: TransitPlanArgs): Promise<TransitPlanResult>;
export declare function renderPlan(d: TransitPlanResult): string;
export declare function registerTransitTools(server: McpServer): void;
//# sourceMappingURL=transit.d.ts.map