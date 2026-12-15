import { z } from "zod";
export declare const coordinate: z.ZodString;
export declare const cityId: z.ZodString;
export declare const intString: z.ZodString;
export declare const boolParam: (defaultValue: boolean) => z.ZodEffects<z.ZodDefault<z.ZodUnion<[z.ZodBoolean, z.ZodEnum<["true", "false", "1", "0"]>]>>, boolean, boolean | "1" | "0" | "true" | "false" | undefined>;
export declare function parseParams<T extends z.ZodTypeAny>(schema: T, raw: Record<string, string>): z.infer<T>;
export declare const citiesQuery: z.ZodObject<{
    hot_only: z.ZodEffects<z.ZodDefault<z.ZodUnion<[z.ZodBoolean, z.ZodEnum<["true", "false", "1", "0"]>]>>, boolean, boolean | "1" | "0" | "true" | "false" | undefined>;
    live: z.ZodEffects<z.ZodDefault<z.ZodUnion<[z.ZodBoolean, z.ZodEnum<["true", "false", "1", "0"]>]>>, boolean, boolean | "1" | "0" | "true" | "false" | undefined>;
}, "strip", z.ZodTypeAny, {
    hot_only: boolean;
    live: boolean;
}, {
    hot_only?: boolean | "1" | "0" | "true" | "false" | undefined;
    live?: boolean | "1" | "0" | "true" | "false" | undefined;
}>;
export declare const cityConfigQuery: z.ZodObject<{
    city_id: z.ZodString;
}, "strip", z.ZodTypeAny, {
    city_id: string;
}, {
    city_id: string;
}>;
export declare const reverseGeoQuery: z.ZodObject<{
    lat: z.ZodString;
    lng: z.ZodString;
}, "strip", z.ZodTypeAny, {
    lat: string;
    lng: string;
}, {
    lat: string;
    lng: string;
}>;
export declare const myLocationQuery: z.ZodObject<{
    ip: z.ZodOptional<z.ZodString>;
}, "strip", z.ZodTypeAny, {
    ip?: string | undefined;
}, {
    ip?: string | undefined;
}>;
export declare const searchQuery: z.ZodObject<{
    city_id: z.ZodString;
    keyword: z.ZodString;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    keyword: string;
}, {
    city_id: string;
    keyword: string;
}>;
export declare const searchMoreQuery: z.ZodObject<{
    city_id: z.ZodString;
    keyword: z.ZodString;
} & {
    type: z.ZodDefault<z.ZodEnum<["1", "2", "3"]>>;
}, "strip", z.ZodTypeAny, {
    type: "1" | "2" | "3";
    city_id: string;
    keyword: string;
}, {
    city_id: string;
    keyword: string;
    type?: "1" | "2" | "3" | undefined;
}>;
export declare const nearbyQuery: z.ZodObject<{
    city_id: z.ZodString;
    lat: z.ZodString;
    lng: z.ZodString;
    limit: z.ZodDefault<z.ZodNumber>;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    lat: string;
    lng: string;
    limit: number;
}, {
    city_id: string;
    lat: string;
    lng: string;
    limit?: number | undefined;
}>;
export declare const stopDetailQuery: z.ZodObject<{
    city_id: z.ZodString;
    physical_st_id: z.ZodString;
    namesake_st_id: z.ZodOptional<z.ZodString>;
    first_line_id: z.ZodOptional<z.ZodString>;
    lat: z.ZodOptional<z.ZodString>;
    lng: z.ZodOptional<z.ZodString>;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    physical_st_id: string;
    lat?: string | undefined;
    lng?: string | undefined;
    namesake_st_id?: string | undefined;
    first_line_id?: string | undefined;
}, {
    city_id: string;
    physical_st_id: string;
    lat?: string | undefined;
    lng?: string | undefined;
    namesake_st_id?: string | undefined;
    first_line_id?: string | undefined;
}>;
export declare const lineDetailQuery: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    lat: z.ZodOptional<z.ZodString>;
    lng: z.ZodOptional<z.ZodString>;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    line_id: string;
    lat?: string | undefined;
    lng?: string | undefined;
}, {
    city_id: string;
    line_id: string;
    lat?: string | undefined;
    lng?: string | undefined;
}>;
export declare const lineRouteQuery: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    include_shape: z.ZodEffects<z.ZodDefault<z.ZodUnion<[z.ZodBoolean, z.ZodEnum<["true", "false", "1", "0"]>]>>, boolean, boolean | "1" | "0" | "true" | "false" | undefined>;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    line_id: string;
    include_shape: boolean;
}, {
    city_id: string;
    line_id: string;
    include_shape?: boolean | "1" | "0" | "true" | "false" | undefined;
}>;
export declare const lineRealtimeQuery: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    target_order: z.ZodString;
    station_id: z.ZodString;
    lat: z.ZodString;
    lng: z.ZodString;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    lat: string;
    lng: string;
    line_id: string;
    target_order: string;
    station_id: string;
}, {
    city_id: string;
    lat: string;
    lng: string;
    line_id: string;
    target_order: string;
    station_id: string;
}>;
export declare const lineBusesQuery: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    target_order: z.ZodString;
    station_name: z.ZodString;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    line_id: string;
    target_order: string;
    station_name: string;
}, {
    city_id: string;
    line_id: string;
    target_order: string;
    station_name: string;
}>;
export declare const timetableQuery: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    line_no: z.ZodString;
    direction: z.ZodEnum<["0", "1"]>;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    line_id: string;
    line_no: string;
    direction: "1" | "0";
}, {
    city_id: string;
    line_id: string;
    line_no: string;
    direction: "1" | "0";
}>;
export declare const refreshQuery: z.ZodObject<{
    city_id: z.ZodString;
    line_stn: z.ZodString;
}, "strip", z.ZodTypeAny, {
    city_id: string;
    line_stn: string;
}, {
    city_id: string;
    line_stn: string;
}>;
export declare const transitQuery: z.ZodObject<{
    city_id: z.ZodString;
    origin_name: z.ZodString;
    origin_lat: z.ZodString;
    origin_lng: z.ZodString;
    dest_name: z.ZodString;
    dest_lat: z.ZodString;
    dest_lng: z.ZodString;
    strategy: z.ZodDefault<z.ZodEnum<["0", "1", "2", "3"]>>;
}, "strip", z.ZodTypeAny, {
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
    strategy?: "1" | "2" | "0" | "3" | undefined;
}>;
//# sourceMappingURL=schemas.d.ts.map