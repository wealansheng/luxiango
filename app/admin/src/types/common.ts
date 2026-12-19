export interface Page<T = Record<string, any>> { items: T[]; total: number; page: number; size: number }
