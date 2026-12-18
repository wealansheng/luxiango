import type { RequestLocation } from '../types/chat';

export function freshLocation(value: RequestLocation, now = Date.now() / 1000): boolean {
  return value.coordinate_system === 'wgs84' && Number.isFinite(value.latitude) && Math.abs(value.latitude) <= 90
    && Number.isFinite(value.longitude) && Math.abs(value.longitude) <= 180
    && Number.isFinite(value.accuracy_meters) && value.accuracy_meters >= 0 && value.accuracy_meters <= 100000
    && Number.isFinite(value.captured_at) && now - value.captured_at >= -30 && now - value.captured_at <= 300;
}

/** One explicit user action, one location. Never fall back to server IP. */
export function currentLocation(): Promise<RequestLocation> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('定位超时，请输入城市和地点。')), 12000);
    try { uni.getLocation({
      type: 'wgs84',
      success(result) {
        clearTimeout(timer);
        const location: RequestLocation = { latitude: result.latitude, longitude: result.longitude,
          coordinate_system: 'wgs84', accuracy_meters: result.accuracy, captured_at: Date.now() / 1000 };
        if (!freshLocation(location)) reject(new Error('定位结果无效，请输入城市和地点。'));
        else resolve(location);
      },
      fail() { clearTimeout(timer); reject(new Error('暂时无法获取位置，请输入城市和地点。')); },
    }); } catch {
      clearTimeout(timer);
      reject(new Error('当前平台无法定位，请输入城市和地点。'));
    }
  });
}
