interface WindowInsets { statusBarHeight?: number; safeAreaInsets?: { top?: number } }
interface MenuBounds { top: number; bottom: number; height: number }

/** Place the custom header below both the status bar and WeChat's native menu. */
export function wechatTopInset(window: WindowInsets, menu?: MenuBounds): number {
  const positive = (value?: number) => typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : 0;
  const status = Math.max(positive(window.statusBarHeight), positive(window.safeAreaInsets?.top), 20);
  if (menu && menu.top >= status && menu.height > 0 && Number.isFinite(menu.bottom) && menu.bottom > menu.top) {
    return menu.bottom + Math.max(8, menu.top - status);
  }
  return status + 44;
}
