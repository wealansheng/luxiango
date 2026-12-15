import type { IncomingMessage, ServerResponse } from "node:http";
export interface RequestContext {
    req: IncomingMessage;
    res: ServerResponse;
    url: URL;
    method: string;
    pathname: string;
    params: Record<string, string>;
    ip: string;
}
export type RouteHandler = (ctx: RequestContext) => Promise<void> | void;
export type MatchResult = {
    type: "matched";
    handler: RouteHandler;
    params: Record<string, string>;
} | {
    type: "method_not_allowed";
} | {
    type: "not_found";
};
export declare class Router {
    private readonly routes;
    add(method: string, path: string, handler: RouteHandler): void;
    get(path: string, handler: RouteHandler): void;
    match(method: string, pathname: string): MatchResult;
}
//# sourceMappingURL=router.d.ts.map