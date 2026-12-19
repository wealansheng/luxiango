export type Field = { key: string; label: string; type?: 'switch' | 'password' | 'roles' | 'permissions' | 'kind' | 'component' | 'parent' | 'number' | 'icon'; createOnly?: boolean; required?: boolean };
export type Column = { key: string; label: string; width?: number };
