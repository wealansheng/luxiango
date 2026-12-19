export interface Menu { id: string; name: string; route: string; component: string; sort_order: number; kind?: 'directory' | 'menu' | 'button'; parent_id?: string; icon?: string; enabled?: boolean | number }
export interface User { id: string; username: string; display_name: string; must_change_password: boolean; permissions: string[]; super_admin: boolean; menus: Menu[] }
