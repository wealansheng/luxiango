import { type LeanCity } from "../tools/city.js";
import { type CityDataset, type CityOrigin, type ServedCities } from "./city-dataset.js";
export { filterCities, parseCityDataset, type CityDataset, type CityOrigin, type ServedCities } from "./city-dataset.js";
export interface CityStoreOptions {
    dataDir: string;
    dataBaseUrl: string | null;
    ttlMs: number;
    fetchImpl?: typeof fetch;
    fetchUpstream?: (hotOnly: boolean) => Promise<{
        cities: LeanCity[];
    } | LeanCity[]>;
    remoteTimeoutMs?: number;
}
export declare class CityStore {
    private readonly options;
    private cache;
    private pending;
    constructor(options: CityStoreOptions);
    private fromUpstream;
    private fromRemote;
    private fromFile;
    getEntry(options?: {
        live?: boolean;
    }): Promise<{
        dataset: CityDataset;
        origin: CityOrigin;
    }>;
    private loadEntry;
    servedCities(hotOnly: boolean, live?: boolean): Promise<ServedCities>;
}
//# sourceMappingURL=data.d.ts.map