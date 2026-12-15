import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { ResponseFormat } from "../format.js";
import type { CityConfigResponse, CityListResponse } from "../types.js";
export declare const CityListInput: z.ZodObject<{
    hot_only: z.ZodDefault<z.ZodBoolean>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    hot_only: boolean;
    response_format: ResponseFormat;
}, {
    hot_only?: boolean | undefined;
    response_format?: ResponseFormat | undefined;
}>;
export declare const CityConfigInput: z.ZodObject<{
    city_id: z.ZodString;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
}, {
    city_id: string;
    response_format?: ResponseFormat | undefined;
}>;
export interface LeanCity {
    cityId: string;
    cityName: string;
    pinyin?: string;
    supportSubway: boolean;
    hot: boolean;
}
export interface LeanCityList {
    cities: LeanCity[];
}
export type LeanCityConfig = Pick<CityConfigResponse, "maxInterval" | "arrivingStationLimitSeconds" | "busDisplayConfig">;
export declare function fetchCityList(hotOnly: boolean): Promise<LeanCityList>;
export declare function fetchCityConfig(cityId: string): Promise<LeanCityConfig>;
export declare function reshapeCityList(raw: CityListResponse, hotOnly: boolean): LeanCityList;
export declare function renderCityList(data: LeanCityList): string;
export declare function renderCityConfig(cityId: string, c: CityConfigResponse): string;
export declare function registerCityTools(server: McpServer): void;
//# sourceMappingURL=city.d.ts.map