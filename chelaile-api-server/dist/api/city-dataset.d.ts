import type { LeanCity } from "../tools/city.js";
export interface CityDataset {
    updatedAt: string;
    source: string;
    cities: LeanCity[];
}
export type CityOrigin = "github" | "file" | "upstream";
export interface ServedCities {
    origin: CityOrigin;
    updatedAt: string;
    hotOnly: boolean;
    count: number;
    total: number;
    cities: LeanCity[];
}
export declare function filterCities(cities: LeanCity[], hotOnly: boolean): LeanCity[];
export declare function parseCityDataset(raw: unknown): CityDataset | null;
//# sourceMappingURL=city-dataset.d.ts.map