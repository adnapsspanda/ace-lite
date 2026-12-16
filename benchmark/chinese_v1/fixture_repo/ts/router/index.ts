/**
 * 路由器：把地址解析成路由表里的处理函数。
 */

export interface RouteEntry {
  pattern: string;
  handler: () => void;
}

export function buildRouter(entries: RouteEntry[]): RouteEntry[] {
  return entries.slice();
}
