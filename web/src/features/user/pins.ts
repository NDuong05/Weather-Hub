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

export function prioritizeCollectionIds(pins: string[], activeLiveIds: Iterable<string>): string[] {
  const liveSet = new Set(activeLiveIds);
  const pinOrder = new Map(pins.map((id, idx) => [id, idx]));
  const allIds = [...new Set([...pins, ...liveSet])];
  return allIds.sort((a, b) => {
    const liveDiff = Number(liveSet.has(b)) - Number(liveSet.has(a));
    if (liveDiff !== 0) return liveDiff;
    const aPin = pinOrder.has(a) ? pinOrder.get(a)! : Number.MAX_SAFE_INTEGER;
    const bPin = pinOrder.has(b) ? pinOrder.get(b)! : Number.MAX_SAFE_INTEGER;
    return aPin - bPin;
  });
}

export function sortCollectionsByPriority<T extends { id: string }>(
  entries: T[],
  pins: string[],
  activeLiveIds: Iterable<string>,
): T[] {
  const liveSet = new Set(activeLiveIds);
  const pinOrder = new Map(pins.map((id, idx) => [id, idx]));
  return entries
    .map((entry, index) => ({ entry, index }))
    .sort((a, b) => {
      const liveDiff = Number(liveSet.has(b.entry.id)) - Number(liveSet.has(a.entry.id));
      if (liveDiff !== 0) return liveDiff;
      const aPinned = pinOrder.has(a.entry.id);
      const bPinned = pinOrder.has(b.entry.id);
      if (aPinned !== bPinned) return Number(bPinned) - Number(aPinned);
      if (aPinned && bPinned) return pinOrder.get(a.entry.id)! - pinOrder.get(b.entry.id)!;
      return a.index - b.index;
    })
    .map(item => item.entry);
}
