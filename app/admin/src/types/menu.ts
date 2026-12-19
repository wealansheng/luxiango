export type PermissionRow = Record<string, any> & { id: string; parent_id?: string };
export type PermissionRowNode = PermissionRow & { children: PermissionRowNode[] };
