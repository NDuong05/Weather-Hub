export const MAX_HOME_PINS = 3;
export const MAX_LIVE_SCHEDULES = 5;

export function pinStorageKey(userId: string | number | undefined) {
  return `weatherhub.pins.${userId ?? 'guest'}`;
}

export function readPinnedIds(key: string) {
  try {
    const value = JSON.parse(localStorage.getItem(key) || '[]');
    if (!Array.isArray(value)) return [];
    return [...new Set(value.filter((item: unknown): item is string => typeof item === 'string'))];
  } catch {
    return [];
  }
}

export function writePinnedIds(key: string, ids: string[]) {
  const normalized = [...new Set(ids)];
  try { localStorage.setItem(key, JSON.stringify(normalized)); } catch { /* Storage is optional. */ }
  window.dispatchEvent(new Event('weatherhub:pins-changed'));
  return normalized;
}
