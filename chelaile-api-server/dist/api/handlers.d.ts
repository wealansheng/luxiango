import type { CityStore } from "./data.js";
import type { RequestContext } from "./router.js";
export interface EndpointDoc {
    method: "GET";
    path: string;
    description: string;
}
export declare const ENDPOINT_INDEX: EndpointDoc[];
export interface HandlerDeps {
    cityStore: CityStore;
    startedAt?: number;
}
export type Handlers = ReturnType<typeof createHandlers>;
export declare function createHandlers(deps: HandlerDeps): {
    root(ctx: RequestContext): void;
    health(ctx: RequestContext): void;
    listCities(ctx: RequestContext): Promise<void>;
    cityConfig(ctx: RequestContext): Promise<void>;
    reverseGeo(ctx: RequestContext): Promise<void>;
    myLocation(ctx: RequestContext): Promise<void>;
    search(ctx: RequestContext): Promise<void>;
    searchMore(ctx: RequestContext): Promise<void>;
    nearbyStops(ctx: RequestContext): Promise<void>;
    stopDetail(ctx: RequestContext): Promise<void>;
    lineDetail(ctx: RequestContext): Promise<void>;
    lineRoute(ctx: RequestContext): Promise<void>;
    lineRealtime(ctx: RequestContext): Promise<void>;
    lineBuses(ctx: RequestContext): Promise<void>;
    timetable(ctx: RequestContext): Promise<void>;
    refresh(ctx: RequestContext): Promise<void>;
    transitPlan(ctx: RequestContext): Promise<void>;
};
//# sourceMappingURL=handlers.d.ts.map