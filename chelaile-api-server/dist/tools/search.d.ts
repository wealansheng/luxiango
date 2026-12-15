import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { ResponseFormat } from "../format.js";
import type { SearchResponse } from "../types.js";
export declare const SearchInput: z.ZodObject<{
    city_id: z.ZodString;
    keyword: z.ZodString;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    keyword: string;
}, {
    city_id: string;
    keyword: string;
    response_format?: ResponseFormat | undefined;
}>;
export declare const SearchMoreInput: z.ZodObject<{
    city_id: z.ZodString;
    keyword: z.ZodString;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
} & {
    type: z.ZodDefault<z.ZodEnum<["1", "2", "3"]>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    type: "1" | "2" | "3";
    city_id: string;
    keyword: string;
}, {
    city_id: string;
    keyword: string;
    response_format?: ResponseFormat | undefined;
    type?: "1" | "2" | "3" | undefined;
}>;
interface LeanLineDirection {
    direction: number;
    lineId: string;
    startSn: string;
    endSn: string;
}
interface LeanLine {
    name: string;
    lineNo: string;
    isSubway: boolean;
    directions: LeanLineDirection[];
    lineId: string;
    direction: number;
    startSn: string;
    endSn: string;
    hint?: string;
}
interface LeanStation {
    sId: string;
    sn: string;
    lat: number;
    lng: number;
    gpsType: "wgs" | "gcj";
    physicalStId?: string;
    namesakeStId?: string;
    distance?: number;
    isSubway: boolean;
}
interface LeanPoi {
    name: string;
    address: string;
    tag: string;
    district: string;
    lat: number;
    lng: number;
    gpsType: "gcj";
}
interface LeanSearch {
    highlightKey: string;
    lines: LeanLine[];
    stations: LeanStation[];
    pois: LeanPoi[];
}
export declare function reshapeSearch(raw: SearchResponse): LeanSearch;
export declare function fetchSearch(cityId: string, keyword: string): Promise<LeanSearch>;
export declare function fetchSearchMore(cityId: string, keyword: string, type: "1" | "2" | "3"): Promise<LeanSearch>;
export declare function renderSearch(d: LeanSearch): string;
export declare function registerSearchTools(server: McpServer): void;
export {};
//# sourceMappingURL=search.d.ts.map