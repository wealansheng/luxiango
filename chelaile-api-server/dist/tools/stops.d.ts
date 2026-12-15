import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { ResponseFormat } from "../format.js";
export declare const NearbyInput: z.ZodObject<{
    city_id: z.ZodString;
    lat: z.ZodString;
    lng: z.ZodString;
    limit: z.ZodDefault<z.ZodNumber>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    lat: string;
    lng: string;
    limit: number;
}, {
    city_id: string;
    lat: string;
    lng: string;
    response_format?: ResponseFormat | undefined;
    limit?: number | undefined;
}>;
export declare const StopDetailInput: z.ZodObject<{
    city_id: z.ZodString;
    physical_st_id: z.ZodString;
    namesake_st_id: z.ZodOptional<z.ZodString>;
    first_line_id: z.ZodOptional<z.ZodString>;
    lat: z.ZodOptional<z.ZodString>;
    lng: z.ZodOptional<z.ZodString>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    physical_st_id: string;
    lat?: string | undefined;
    lng?: string | undefined;
    namesake_st_id?: string | undefined;
    first_line_id?: string | undefined;
}, {
    city_id: string;
    physical_st_id: string;
    response_format?: ResponseFormat | undefined;
    lat?: string | undefined;
    lng?: string | undefined;
    namesake_st_id?: string | undefined;
    first_line_id?: string | undefined;
}>;
interface RawBus {
    busId?: string;
    order?: number;
    arrivalTime?: number;
    travelTime?: number;
    distanceToDest?: number;
    capacity?: number;
}
interface RawLineField {
    lineId?: string;
    name?: string;
    lineNo?: string;
    direction?: number;
    startSn?: string;
    endSn?: string;
    firstTime?: string;
    lastTime?: string;
    price?: string;
    stationsNum?: number;
    shortDesc?: string;
    nextOperationTimeDesc?: string;
    state?: number;
}
interface RawLineItem {
    line?: RawLineField;
    preArrivalTime?: string;
    targetStation?: {
        sId?: string;
        sn?: string;
        order?: number;
    };
    stnStates?: RawBus[];
}
interface RawSubwaySubline {
    destName?: string;
    firstTime?: string;
    lastTime?: string;
}
interface RawSubwayLine {
    line?: {
        lineName?: string;
        shortName?: string;
        bgColor?: string;
    };
    sublines?: RawSubwaySubline[];
}
interface RawNearStop {
    sId?: string;
    sn?: string;
    distance?: number;
    isSubway?: number;
    physicalStId?: string;
    namesakeStId?: string;
    firstLineId?: string;
    lines?: RawLineItem[];
    subwayV2Lines?: RawSubwayLine[];
}
interface RawNearbyResponse {
    nearSts?: RawNearStop[];
}
interface RawMetro {
    lineId?: string;
    fullName?: string;
    lineNo?: string;
    color?: string;
}
interface RawStation {
    sId?: string;
    sn?: string;
    lat?: number;
    lng?: number;
    distance?: number;
    lines?: RawLineItem[];
    metros?: RawMetro[];
}
interface RawStopDetailResponse {
    stationList?: RawStation[];
}
interface LeanBus {
    busId: string;
    order: number;
    arrivalTime: number;
    travelTime: number;
    distanceToDest?: number;
    capacity: number;
}
interface LeanNearbyLine {
    lineId: string;
    name: string;
    direction: number;
    endSn: string;
    status: string;
    preArrivalTime?: string;
    firstTime?: string;
    lastTime?: string;
    targetOrder?: number;
    targetStationId?: string;
    buses: LeanBus[];
}
interface LeanSubwayLine {
    name: string;
    shortName: string;
    color?: string;
    directions: Array<{
        destName: string;
        firstTime: string;
        lastTime: string;
    }>;
}
export interface LeanNearStop {
    sId: string;
    sn: string;
    distance?: number;
    isSubway: boolean;
    physicalStId?: string;
    namesakeStId?: string;
    firstLineId?: string;
    lines: LeanNearbyLine[];
    subwayLines: LeanSubwayLine[];
}
export interface LeanNearby {
    stops: LeanNearStop[];
}
interface LeanStopLine {
    lineId: string;
    name: string;
    direction: number;
    startSn: string;
    endSn: string;
    firstTime?: string;
    lastTime?: string;
    price?: string;
    targetOrder?: number;
    targetStationId?: string;
    buses: LeanBus[];
}
interface LeanMetro {
    name: string;
    lineNo: string;
    color?: string;
}
export interface LeanStation {
    sId: string;
    sn: string;
    lat: number;
    lng: number;
    distance?: number;
    lines: LeanStopLine[];
    metros: LeanMetro[];
}
export interface LeanStopDetail {
    stations: LeanStation[];
}
export declare function reshapeBus(b: RawBus): LeanBus;
export declare function reshapeNearby(raw: RawNearbyResponse, limit: number): LeanNearby;
export declare function reshapeStopDetail(raw: RawStopDetailResponse): LeanStopDetail;
export declare function fetchNearbyStops(cityId: string, lat: string, lng: string, limit: number): Promise<LeanNearby>;
export interface StopDetailArgs {
    cityId: string;
    physicalStId: string;
    namesakeStId?: string;
    firstLineId?: string;
    lat?: string;
    lng?: string;
}
export declare function fetchStopDetail(args: StopDetailArgs): Promise<LeanStopDetail>;
export declare function fmtEta(b: LeanBus): string;
export declare function renderNearby(d: LeanNearby): string;
export declare function renderStopDetail(d: LeanStopDetail): string;
export declare function registerStopTools(server: McpServer): void;
export {};
//# sourceMappingURL=stops.d.ts.map