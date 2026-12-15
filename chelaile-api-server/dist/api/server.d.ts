#!/usr/bin/env node
import http from "node:http";
import { type ApiConfig } from "./config.js";
import { CityStore } from "./data.js";
export interface AppOptions {
    config: ApiConfig;
    cityStore?: CityStore;
    now?: () => number;
}
export declare function createApp(options: AppOptions): http.Server;
export declare function start(): Promise<http.Server>;
//# sourceMappingURL=server.d.ts.map