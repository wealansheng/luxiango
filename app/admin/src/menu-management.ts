export type PermissionRow = Record<string, any> & { id: string; parent_id?: string };
export type PermissionRowNode = PermissionRow & { children: PermissionRowNode[] };

export function permissionPath(rows: PermissionRow[], row: PermissionRow): string {
  const index = new Map(rows.map(item => [item.id, item])), names: string[] = [], visited = new Set<string>();
  let current: PermissionRow | undefined = row;
  while (current && !visited.has(current.id)) { visited.add(current.id); names.unshift(current.name); current = index.get(current.parent_id || ''); }
  return names.join(' / ');
}

export function parentOptions(rows: PermissionRow[], kind: string, editingId?: string) {
  const index = new Map(rows.map(item => [item.id, item]));
  return rows.filter(row => {
    if (row.kind !== (kind === 'button' ? 'menu' : 'directory')) return false;
    const visited = new Set<string>(); let current: PermissionRow | undefined = row;
    while (current) {
      if (current.id === editingId || visited.has(current.id)) return false;
      visited.add(current.id); current = index.get(current.parent_id || '');
    }
    return true;
  }).map(row => ({ ...row, path: permissionPath(rows, row) }));
}

export function permissionTreeRows(rows: PermissionRow[], query = ''): PermissionRowNode[] {
  const index = new Map(rows.map(row => [row.id, row])), visible = new Set<string>();
  const keyword = query.trim().toLocaleLowerCase();
  for (const row of rows) {
    if (keyword && !`${row.name} ${row.id}`.toLocaleLowerCase().includes(keyword)) continue;
    const visited = new Set<string>(); let current: PermissionRow | undefined = row;
    while (current && !visited.has(current.id)) { visited.add(current.id); visible.add(current.id); current = index.get(current.parent_id || ''); }
  }
  const nodes = new Map<string, PermissionRowNode>();
  for (const row of rows) if (visible.has(row.id)) nodes.set(row.id, { ...row, children: [] });
  const roots: PermissionRowNode[] = [];
  for (const node of nodes.values()) {
    const visited = new Set([node.id]); let parent = index.get(node.parent_id || ''), valid = true;
    while (parent) { if (visited.has(parent.id)) { valid = false; break; } visited.add(parent.id); parent = index.get(parent.parent_id || ''); }
    const target = nodes.get(node.parent_id || '');
    if (target && valid) target.children.push(node); else roots.push(node);
  }
  function sort(items: PermissionRowNode[]) { items.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || a.id.localeCompare(b.id)); items.forEach(row => sort(row.children)); }
  sort(roots); return roots;
}
