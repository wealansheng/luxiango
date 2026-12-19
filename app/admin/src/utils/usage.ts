import { tencentEndpoints, toolNames } from '../constants/usage';

export function callDetails(stats: Record<string, unknown>) {
  return [['tool_counts', '工具', toolNames], ['tencent_api_counts', '腾讯 API', tencentEndpoints]].flatMap(([field, category, labels]) => {
    const values = stats[field as string];
    if (!values || typeof values !== 'object' || Array.isArray(values)) return [];
    return Object.entries(values).filter(([, count]) => typeof count === 'number' && Number.isInteger(count) && count >= 0)
      .map(([name, count]) => ({ category, name: (labels as Record<string, string>)[name] || name, count }));
  });
}
