export interface ApiConfig {
    host: string;
    port: number;
    corsOrigin: string;
    apiKey: string | null;
    rateLimitPerMinute: number;
    dataDir: string;
    dataBaseUrl: string | null;
    citiesCacheTtlMs: number;
    logRequests: boolean;
    trustedProxyIps?: string[];
}
export declare const DEFAULTS: {
    readonly HOST: "0.0.0.0";
    readonly PORT: 8787;
    readonly CORS_ORIGIN: "*";
    readonly RATE_LIMIT_PER_MINUTE: 0;
    readonly DATA_DIR: "./data";
    readonly CITIES_CACHE_TTL_MS: number;
};
export declare function loadConfig(env?: NodeJS.ProcessEnv): ApiConfig;
//# sourceMappingURL=config.d.ts.map