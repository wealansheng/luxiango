import { z } from "zod";
import type { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { ResponseFormat } from "../format.js";
export declare const LineDetailInput: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    lat: z.ZodOptional<z.ZodString>;
    lng: z.ZodOptional<z.ZodString>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    line_id: string;
    lat?: string | undefined;
    lng?: string | undefined;
}, {
    city_id: string;
    line_id: string;
    response_format?: ResponseFormat | undefined;
    lat?: string | undefined;
    lng?: string | undefined;
}>;
export declare const LineRouteInput: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    include_shape: z.ZodDefault<z.ZodBoolean>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    line_id: string;
    include_shape: boolean;
}, {
    city_id: string;
    line_id: string;
    response_format?: ResponseFormat | undefined;
    include_shape?: boolean | undefined;
}>;
export declare const LineRealtimeInput: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    target_order: z.ZodString;
    station_id: z.ZodString;
    lat: z.ZodString;
    lng: z.ZodString;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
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
    response_format?: ResponseFormat | undefined;
}>;
export declare const LineBusListInput: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    target_order: z.ZodString;
    station_name: z.ZodString;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    line_id: string;
    target_order: string;
    station_name: string;
}, {
    city_id: string;
    line_id: string;
    target_order: string;
    station_name: string;
    response_format?: ResponseFormat | undefined;
}>;
export declare const TimetableInput: z.ZodObject<{
    city_id: z.ZodString;
    line_id: z.ZodString;
    line_no: z.ZodString;
    direction: z.ZodEnum<["0", "1"]>;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    line_id: string;
    line_no: string;
    direction: "1" | "0";
}, {
    city_id: string;
    line_id: string;
    line_no: string;
    direction: "1" | "0";
    response_format?: ResponseFormat | undefined;
}>;
export declare const RefreshInput: z.ZodObject<{
    city_id: z.ZodString;
    line_stn: z.ZodString;
    response_format: z.ZodDefault<z.ZodNativeEnum<typeof ResponseFormat>>;
}, "strict", z.ZodTypeAny, {
    response_format: ResponseFormat;
    city_id: string;
    line_stn: string;
}, {
    city_id: string;
    line_stn: string;
    response_format?: ResponseFormat | undefined;
}>;
interface RawTravel {
    order?: number;
    travelTime?: number;
    arrivalTime?: number;
    recommTip?: string;
}
interface RawBus {
    busId?: string;
    licence?: string;
    order?: number;
    lat?: number;
    lng?: number;
    speed?: number;
    capacity?: number;
    distanceToWaitStn?: number;
    distanceToDest?: number;
    distanceToTgt?: number;
    nextStationName?: string;
    travelTime?: number;
    arrivalTime?: number;
    travels?: RawTravel[];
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
}
interface RawMetro {
    lineId?: string;
    fullName?: string;
    lineNo?: string;
    color?: string;
}
interface RawStation {
    order?: number;
    sId?: string;
    sn?: string;
    wgsLat?: number;
    wgsLng?: number;
    physicalStId?: string;
    namesakeStId?: string;
    metros?: RawMetro[];
}
interface RawOtherLine {
    lineId?: string;
    startSn?: string;
    endSn?: string;
    firstTime?: string;
    lastTime?: string;
    price?: string;
}
interface RawLineDetailResponse {
    line?: RawLineField;
    stations?: RawStation[];
    buses?: RawBus[];
    otherlines?: RawOtherLine[];
    depDesc?: string;
    preArrivalTime?: string;
    targetOrder?: number;
}
interface RawBusDetailResponse {
    buses?: RawBus[];
    line?: RawLineField;
    targetOrder?: number;
    realData?: boolean;
}
interface RawBusListResponse {
    targetOrder?: number;
    buses?: RawBus[];
}
interface RawLineRouteResponse {
    route?: Array<{
        lat: number;
        lng: number;
        stopOrder?: number;
    }>;
}
interface RawTimetableResponse {
    line?: RawLineField;
    timeTableType?: number;
    timetable?: unknown;
    scheduleTags?: unknown[];
}
interface RawRefreshResponse {
    lines?: Array<{
        line?: RawLineField;
        buses?: RawBus[];
        depDesc?: string;
    }>;
}
interface LeanEta {
    travelTime: number;
    arrivalTime: number;
    displayTime?: string;
}
interface LeanBusLine {
    busId: string;
    order: number;
    lat: number;
    lng: number;
    speed: number;
    capacity: number;
    distanceToWaitStn?: number;
}
interface LeanRealtimeBus extends LeanBusLine {
    licence?: string;
    eta: LeanEta | null;
}
interface LeanLineBus extends LeanBusLine {
    licence?: string;
    nextStop?: string;
    eta: LeanEta | null;
}
interface LeanLine {
    lineId: string;
    name: string;
    lineNo: string;
    direction: number;
    startSn: string;
    endSn: string;
    firstTime?: string;
    lastTime?: string;
    price?: string;
    stationsNum?: number;
}
interface LeanStation {
    order: number;
    sId: string;
    sn: string;
    wgsLat: number;
    wgsLng: number;
    physicalStId?: string;
    namesakeStId?: string;
    metros: Array<{
        name: string;
        lineNo: string;
        color?: string;
    }>;
}
export interface LeanLineDetail {
    line: LeanLine;
    stations: LeanStation[];
    buses: LeanBusLine[];
    reverseDirection: {
        lineId: string;
        startSn: string;
        endSn: string;
        firstTime?: string;
        lastTime?: string;
        price?: string;
    } | null;
    depDesc?: string;
    preArrivalTime?: string;
    targetOrder?: number;
    empty?: boolean;
    hint?: string;
}
export interface LeanLineRealtime {
    line: Pick<LeanLine, "lineId" | "name" | "direction" | "endSn">;
    targetOrder: number;
    realData: boolean;
    buses: LeanRealtimeBus[];
    note: string;
}
export interface LeanLineBuses {
    targetOrder: number;
    buses: LeanLineBus[];
}
export interface LeanLineRoute {
    pointCount: number;
    stopCount: number;
    points: Array<{
        lat: number;
        lng: number;
        stopOrder?: number;
    }>;
}
export interface LeanTimetable {
    line: Pick<LeanLine, "lineId" | "name" | "direction" | "startSn" | "endSn">;
    timeTableType: number;
    mode: "scheduled" | "interval" | "special" | "unknown";
    timetable: unknown[] | null;
    note?: string;
}
export interface LeanRefresh {
    lines: Array<{
        line: Pick<LeanLine, "lineId" | "name" | "direction" | "endSn">;
        depDesc?: string;
        buses: Array<{
            busId: string;
            order: number;
            capacity: number;
            distanceToDest?: number;
            eta: LeanEta | null;
        }>;
    }>;
}
export declare function leanLine(l: RawLineField | undefined): LeanLine;
export declare function leanEta(travels: RawTravel[] | undefined): LeanEta | null;
export declare function leanBusLine(b: RawBus): LeanBusLine;
export declare function fmtEta(eta: LeanEta | null): string;
export declare function reshapeLineDetail(raw: RawLineDetailResponse): LeanLineDetail;
export declare function reshapeLineRealtime(raw: RawBusDetailResponse): LeanLineRealtime;
export declare function reshapeLineBuses(raw: RawBusListResponse): LeanLineBuses;
export declare function reshapeLineRoute(raw: RawLineRouteResponse, includeShape: boolean): LeanLineRoute;
export declare function reshapeTimetable(raw: RawTimetableResponse): LeanTimetable;
export declare function reshapeRefresh(raw: RawRefreshResponse): LeanRefresh;
export declare function fetchLineDetail(cityId: string, lineId: string, lat?: string, lng?: string): Promise<LeanLineDetail>;
export declare function fetchLineRoute(cityId: string, lineId: string, includeShape: boolean): Promise<LeanLineRoute>;
export interface LineRealtimeArgs {
    cityId: string;
    lineId: string;
    targetOrder: string;
    stationId: string;
    lat: string;
    lng: string;
}
export declare function fetchLineRealtime(args: LineRealtimeArgs): Promise<LeanLineRealtime>;
export interface LineBusesArgs {
    cityId: string;
    lineId: string;
    targetOrder: string;
    stationName: string;
}
export declare function fetchLineBuses(args: LineBusesArgs): Promise<LeanLineBuses>;
export interface TimetableArgs {
    cityId: string;
    lineId: string;
    lineNo: string;
    direction: "0" | "1";
}
export declare function fetchTimetable(args: TimetableArgs): Promise<LeanTimetable>;
export declare function fetchRefresh(cityId: string, lineStn: string): Promise<LeanRefresh>;
export declare function renderLineDetail(d: LeanLineDetail): string;
export declare function renderLineRealtime(d: LeanLineRealtime): string;
export declare function renderLineBuses(d: LeanLineBuses): string;
export declare function renderLineRoute(d: LeanLineRoute): string;
export declare function renderTimetable(d: LeanTimetable): string;
export declare function renderRefresh(d: LeanRefresh): string;
export declare function registerLineTools(server: McpServer): void;
export {};
//# sourceMappingURL=lines.d.ts.map