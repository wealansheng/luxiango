import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { ResponseFormat } from "../format.js";
import type { ReverseGeoResponse } from "../types.js";
export declare const ReverseGeoInput: z.ZodObject<{
    lat: z.ZodString;
    lng: z.ZodString;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    lat: string;
    lng: string;
}, {
    lat: string;
    lng: string;
    response_format?: ResponseFormat | undefined;
}>;
export declare const MyLocationInput: z.ZodObject<{
    ip: z.ZodOptional<z.ZodString>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    ip?: string | undefined;
}, {
    response_format?: ResponseFormat | undefined;
    ip?: string | undefined;
}>;
export interface LeanIpLocation {
    lat: number;
    lng: number;
    gpsType: "wgs";
    city: string;
    region: string;
    country: string;
    ip: string;
    isp?: string;
    precision: string;
    warning?: string;
    inChina: boolean;
}
export declare function renderMyLocation(d: LeanIpLocation): string;
export interface LeanAddress {
    formatted: string;
    province: string;
    city: string;
    district: string;
    township: string;
    citycode: string;
    adcode: string;
}
export declare function reshapeReverseGeo(raw: ReverseGeoResponse): LeanAddress;
export declare function fetchReverseGeo(lat: string, lng: string): Promise<LeanAddress>;
export declare function fetchMyLocation(ip?: string): Promise<LeanIpLocation>;
export declare function renderReverseGeo(d: LeanAddress): string;
export declare function registerGeoTools(server: McpServer): void;
//# sourceMappingURL=geo.d.ts.map