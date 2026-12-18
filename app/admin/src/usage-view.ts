export const toolNames: Record<string, string> = {
  list_cities: '城市查询', search_transit: '线路与站点查询', plan_transit_route: '交通路线规划',
  nearby_stops: '附近站点', line_detail: '线路详情', nearest_bus: '最近来车',
  plan_map_route: '地图路线规划', request_human_input: '用户信息确认',
};
export const tencentEndpoints: Record<string, string> = { place_search: '地点解析', transit: '公交路线规划' };
export function callDetails(stats: Record<string, unknown>) {
  return [['tool_counts', '工具', toolNames], ['tencent_api_counts', '腾讯 API', tencentEndpoints]].flatMap(([field, category, labels]) => {
    const values = stats[field as string];
    if (!values || typeof values !== 'object' || Array.isArray(values)) return [];
    return Object.entries(values).filter(([, count]) => typeof count === 'number' && Number.isInteger(count) && count >= 0)
      .map(([name, count]) => ({ category, name: (labels as Record<string, string>)[name] || name, count }));
  });
}
export const serviceStatusLabels: Record<string, string> = {
  ok: '最近调用正常', unavailable: '调用异常', quota_exceeded: '调用额度已用尽', not_checked: '尚无近期调用结果',
  disabled: '未启用', not_configured: '尚未配置', not_ready: '尚未就绪',
};
