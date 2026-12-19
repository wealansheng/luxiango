import type { Menu, User } from '../types/auth';
export const registered = new Map([['Dashboard', '/dashboard'], ['Admins', '/admins'], ['Roles', '/roles'], ['Permissions', '/permissions'], ['Dictionaries', '/dictionaries'], ['Users', '/users'], ['Conversations', '/conversations'], ['Usage', '/usage'], ['Requests', '/requests'], ['Logs', '/logs'], ['Online', '/online'], ['Services', '/services'], ['ServiceManagement', '/service-management']]);
export interface MenuNode extends Menu { children: MenuNode[] }
export function menuTreeFor(user: User): MenuNode[] {
  const index = new Map(user.menus.map(menu => [menu.id, menu]));
  const nodes = new Map<string, MenuNode>(), routes = new Set<string>();
  const ordered = [...user.menus].sort((a, b) => a.sort_order - b.sort_order || a.id.localeCompare(b.id));
  for (const menu of ordered) {
    if (menu.kind === 'button' || menu.kind === 'directory' || menu.enabled === false || menu.enabled === 0 || registered.get(menu.component) !== menu.route || routes.has(menu.route)) continue;
    const chain: Menu[] = [menu], visited = new Set([menu.id]);
    let parent = menu.parent_id, valid = true;
    while (parent) {
      const directory = index.get(parent);
      if (!directory || directory.kind !== 'directory' || directory.enabled === false || directory.enabled === 0 || visited.has(parent)) { valid = false; break; }
      visited.add(parent); chain.push(directory); parent = directory.parent_id;
    }
    if (!valid) continue;
    routes.add(menu.route);
    for (const item of chain) if (!nodes.has(item.id)) nodes.set(item.id, { ...item, children: [] });
  }
  const roots: MenuNode[] = [];
  for (const node of nodes.values()) {
    if (node.parent_id) nodes.get(node.parent_id)!.children.push(node);
    else roots.push(node);
  }
  function sort(items: MenuNode[]) { items.sort((a, b) => a.sort_order - b.sort_order || a.id.localeCompare(b.id)); items.forEach(item => sort(item.children)); }
  sort(roots); return roots;
}
export function flattenMenus(nodes: MenuNode[]): Menu[] { return nodes.flatMap(node => node.kind === 'directory' ? flattenMenus(node.children) : [node]); }
export function menusFor(user: User) { return flattenMenus(menuTreeFor(user)); }
export function menuTrail(nodes: MenuNode[], path: string): MenuNode[] {
  for (const node of nodes) {
    if (node.kind !== 'directory' && node.route === path) return [node];
    const children = menuTrail(node.children, path); if (children.length) return [node, ...children];
  }
  return [];
}
export function can(user: User | null, permission: string) { return !!user && (user.super_admin || user.permissions.includes(permission)); }
