export type ChartKind = 'line' | 'bar' | 'direction';
export type VariableMeta = { label: string; shortLabel: string; unit: string; chart: ChartKind; group?: 'temperature' | 'precipitation' | 'cloud' | 'other' };

export const VARIABLE_CATALOG: Record<string, VariableMeta> = {
  '2m_temperature': { label: 'Nhiệt độ ở độ cao 2 m', shortLabel: 'Nhiệt độ', unit: '°C', chart: 'line', group: 'temperature' },
  temperature: { label: 'Nhiệt độ', shortLabel: 'Nhiệt độ', unit: '°C', chart: 'line', group: 'temperature' },
  total_precipitation: { label: 'Lượng mưa', shortLabel: 'Lượng mưa', unit: 'mm', chart: 'bar', group: 'precipitation' },
  precipitation: { label: 'Lượng mưa', shortLabel: 'Lượng mưa', unit: 'mm', chart: 'bar', group: 'precipitation' },
  '2m_dewpoint_temperature': { label: 'Điểm sương ở độ cao 2 m', shortLabel: 'Điểm sương', unit: '°C', chart: 'line', group: 'other' },
  dewpoint: { label: 'Điểm sương', shortLabel: 'Điểm sương', unit: '°C', chart: 'line', group: 'other' },
  surface_solar_radiation_downwards: { label: 'Bức xạ sóng ngắn', shortLabel: 'Bức xạ mặt trời', unit: 'MJ/m²', chart: 'line', group: 'other' },
  solar_radiation: { label: 'Bức xạ mặt trời', shortLabel: 'Bức xạ mặt trời', unit: 'MJ/m²', chart: 'line', group: 'other' },
  wind_speed: { label: 'Tốc độ gió ở độ cao 10 m', shortLabel: 'Tốc độ gió', unit: 'm/s', chart: 'line', group: 'other' },
  wind_direction: { label: 'Hướng gió ở độ cao 10 m', shortLabel: 'Hướng gió', unit: '°', chart: 'direction', group: 'other' },
  relative_humidity_2m: { label: 'Độ ẩm tương đối ở độ cao 2 m', shortLabel: 'Độ ẩm', unit: '%', chart: 'line', group: 'other' },
  pressure_msl: { label: 'Áp suất mực nước biển', shortLabel: 'Áp suất', unit: 'hPa', chart: 'line', group: 'other' },
  cloud_cover: { label: 'Độ che phủ mây', shortLabel: 'Độ che phủ mây', unit: '%', chart: 'line', group: 'cloud' },
  cloud_cover_low: { label: 'Mây tầng thấp', shortLabel: 'Mây tầng thấp', unit: '%', chart: 'line', group: 'cloud' },
  cloud_cover_mid: { label: 'Mây tầng trung', shortLabel: 'Mây tầng trung', unit: '%', chart: 'line', group: 'cloud' },
  cloud_cover_high: { label: 'Mây tầng cao', shortLabel: 'Mây tầng cao', unit: '%', chart: 'line', group: 'cloud' },
  showers: { label: 'Mưa rào', shortLabel: 'Mưa rào', unit: 'mm', chart: 'bar', group: 'precipitation' },
  snow_depth: { label: 'Độ sâu tuyết', shortLabel: 'Độ sâu tuyết', unit: 'm', chart: 'line', group: 'other' },
  visibility: { label: 'Tầm nhìn', shortLabel: 'Tầm nhìn', unit: 'm', chart: 'line', group: 'other' },
  wind_speed_80m: { label: 'Tốc độ gió ở độ cao 80 m', shortLabel: 'Gió 80 m', unit: 'm/s', chart: 'line', group: 'other' },
  wind_direction_80m: { label: 'Hướng gió ở độ cao 80 m', shortLabel: 'Hướng gió 80 m', unit: '°', chart: 'direction', group: 'other' },
  wind_gusts_10m: { label: 'Gió giật ở độ cao 10 m', shortLabel: 'Gió giật', unit: 'm/s', chart: 'line', group: 'other' },
  wind_u: { label: 'Thành phần gió Đông–Tây ở độ cao 10 m', shortLabel: 'Gió Đông–Tây', unit: 'm/s', chart: 'line', group: 'other' },
  u10: { label: 'Thành phần gió Đông–Tây ở độ cao 10 m', shortLabel: 'Gió Đông–Tây', unit: 'm/s', chart: 'line', group: 'other' },
  '10m_u_component_of_wind': { label: 'Thành phần gió Đông–Tây ở độ cao 10 m', shortLabel: 'Gió Đông–Tây', unit: 'm/s', chart: 'line', group: 'other' },
  wind_v: { label: 'Thành phần gió Bắc–Nam ở độ cao 10 m', shortLabel: 'Gió Bắc–Nam', unit: 'm/s', chart: 'line', group: 'other' },
  v10: { label: 'Thành phần gió Bắc–Nam ở độ cao 10 m', shortLabel: 'Gió Bắc–Nam', unit: 'm/s', chart: 'line', group: 'other' },
  '10m_v_component_of_wind': { label: 'Thành phần gió Bắc–Nam ở độ cao 10 m', shortLabel: 'Gió Bắc–Nam', unit: 'm/s', chart: 'line', group: 'other' },
};

export function variableMeta(variable: string, remote?: Record<string, VariableMeta>) {
  return remote?.[variable] || VARIABLE_CATALOG[variable] || { label: variable, shortLabel: variable, unit: '', chart: 'line' as ChartKind, group: 'other' as const };
}

export function uniqueVariables(entry: { variables?: { variable: string }[]; metadata?: { primary_variable?: string } }) {
  const available = new Set([...(entry.variables || []).map(item => item.variable), entry.metadata?.primary_variable].filter((value): value is string => Boolean(value)));
  if ([...available].some(value => ['wind_u', 'u10', '10m_u_component_of_wind'].includes(value)) && [...available].some(value => ['wind_v', 'v10', '10m_v_component_of_wind'].includes(value))) {
    available.add('wind_speed'); available.add('wind_direction');
  }
  return [...available];
}

export function hasNumericData(data: { value: unknown }[] | undefined) {
  return (data || []).some(point => typeof point.value === 'number' && Number.isFinite(point.value));
}

export function localTime(value: string) {
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? new Date(parsed + 7 * 3600000).toISOString().slice(0, 19) : value;
}

export type DisplayFrequency = 'hourly' | 'daily' | 'monthly';

export function formatByFrequency(value: string | undefined, frequency: DisplayFrequency) {
  if (!value || !Number.isFinite(Date.parse(value))) return '—';
  const options: Intl.DateTimeFormatOptions = frequency === 'hourly'
    ? { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }
    : frequency === 'daily'
      ? { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', year: 'numeric' }
      : { timeZone: 'Asia/Ho_Chi_Minh', month: '2-digit', year: 'numeric' };
  return new Intl.DateTimeFormat('vi-VN', options).format(new Date(value));
}


export function formatPlotTime(value: string | undefined, frequency: DisplayFrequency = 'hourly') {
  const formatted = formatByFrequency(value, frequency);
  return formatted === '—' ? formatted : formatted;
}
export function formatUtc7(value: string | undefined) {
  return formatByFrequency(value, 'hourly');
}

export function splitDirectionJumps<T extends { value: number | null }>(data: T[]) {
  return data.map((point, index) => {
    if (index === 0) return point;
    const previous = data[index - 1].value;
    return previous != null && point.value != null && Math.abs(point.value - previous) > 180
      ? { ...point, value: null }
      : point;
  });
}

export function buildAxisTicks(data: { time: string }[], frequency: DisplayFrequency, maxTicks = 7) {
  if (!data.length) return { values: [] as string[], text: [] as string[] };
  const limit = Math.max(2, maxTicks);

  if (frequency === 'hourly') {
    const parsed = data.map(point => {
      const date = new Date(point.time);
      const parts = new Intl.DateTimeFormat('en-GB', {
        timeZone: 'Asia/Ho_Chi_Minh',
        hour: '2-digit',
        day: '2-digit',
        month: '2-digit',
        hourCycle: 'h23',
      }).formatToParts(date);
      const part = (type: string) => parts.find(item => item.type === type)?.value || '';
      const hour = Number(part('hour'));
      const dayMonth = `${part('day')}/${part('month')}`;
      return { value: formatPlotTime(point.time, 'hourly'), hour, dayMonth };
    });

    const hourStep = data.length <= 28 ? 3 : data.length <= 60 ? 6 : data.length <= 108 ? 12 : 24;
    let candidates = parsed
      .filter(item => item.hour % hourStep === 0)
      .map(item => ({
        value: item.value,
        text: hourStep >= 24
          ? item.dayMonth
          : item.hour === 0
            ? `${item.hour}:00<br>${item.dayMonth}`
            : `${item.hour}:00`,
      }));

    if (!candidates.length) {
      candidates = parsed.map(item => ({ value: item.value, text: `${item.hour}:00<br>${item.dayMonth}` }));
    }
    if (candidates.length > limit) {
      const stride = Math.ceil(candidates.length / limit);
      candidates = candidates.filter((_, index) => index % stride === 0);
    }
    return { values: candidates.map(item => item.value), text: candidates.map(item => item.text) };
  }

  const all = data.map(point => {
    const formatted = formatPlotTime(point.time, frequency);
    const date = new Date(point.time);
    if (!Number.isFinite(date.getTime())) return { value: formatted, text: formatted };
    const parts = new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Ho_Chi_Minh',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    }).formatToParts(date);
    const part = (type: string) => parts.find(item => item.type === type)?.value || '';
    const shortText = frequency === 'daily'
      ? `${part('day')}/${part('month')}`
      : `${part('month')}/${part('year')}`;
    return { value: formatted, text: shortText };
  });

  const stride = Math.max(1, Math.ceil(all.length / limit));
  const picked = all.filter((_, index) => index % stride === 0);
  return { values: picked.map(item => item.value), text: picked.map(item => item.text) };
}

export function cleanPlaceName(value: string | undefined) {
  if (!value) return '';
  let text = value.trim();
  // Strip legacy "Biến — Địa điểm — ngày đến ngày (UTC+7)" pattern if present
  text = text.replace(/\s*\(UTC[+-]\d+\)\s*$/i, '');
  const parts = text.split(/\s+—\s+/);
  if (parts.length >= 3) {
    text = parts[1].trim();
  }
  // Remove trailing coordinate suffix "(10.8230, 106.6296)" when a real place name precedes it
  const withoutCoords = text.replace(/\s*\(-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\)\s*$/, '').trim();
  return withoutCoords || text;
}

export function formatShortDateRange(start?: string, end?: string) {
  if (!start || !end || !Number.isFinite(Date.parse(start)) || !Number.isFinite(Date.parse(end))) return '';
  const readParts = (iso: string) => {
    const parts = new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Ho_Chi_Minh',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    }).formatToParts(new Date(iso));
    const get = (t: string) => parts.find(p => p.type === t)?.value || '';
    return { day: get('day'), month: get('month'), year: get('year') };
  };
  const a = readParts(start);
  const b = readParts(end);
  const s = a.year === b.year ? `${a.day}/${a.month}` : `${a.day}/${a.month}/${a.year}`;
  const e = `${b.day}/${b.month}/${b.year}`;
  return `${a.day}/${a.month}/${a.year}` === e ? e : `${s} – ${e}`;
}

export function formatCollectionTitle(
  entry: { id: string; metadata?: { place_name?: string; name?: string; requested_start?: string; requested_end?: string }; grids?: { latitude: number; longitude: number }[] },
  options: { withDates?: boolean } = {},
) {
  const m = entry.metadata || {};
  const place = cleanPlaceName(m.place_name) || cleanPlaceName(m.name)
    || (entry.grids?.[0] ? `${entry.grids[0].latitude.toFixed(4)}, ${entry.grids[0].longitude.toFixed(4)}` : entry.id);
  if (!options.withDates) return place;
  const range = formatShortDateRange(m.requested_start, m.requested_end);
  return range ? `${place} · ${range}` : place;
}

export function isDataValue(value: unknown) { return typeof value === 'number' && Number.isFinite(value); }

export type TimeRange = { start: string; end: string };

export type ComparableCollection<T> = {
  entry: T;
  overlap: TimeRange;
};

type CollectionLike = {
  id: string;
  status?: string;
  metadata?: { requested_start?: string; requested_end?: string; primary_variable?: string };
  variables?: { variable: string }[];
  grids?: { latitude: number; longitude: number }[];
};

const HOUR_MS = 3_600_000;

function normalizeUtc7Timestamp(value: string | undefined): string {
  if (!value) return '';
  return /(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}:00+07:00`;
}

function hasHourlyObservation(startMs: number, endMs: number): boolean {
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || startMs > endMs) return false;
  return Math.ceil(startMs / HOUR_MS) * HOUR_MS <= endMs;
}

export function resolveCollectionWindow(
  entry: Pick<CollectionLike, 'metadata'> | undefined,
  filterStart?: string,
  filterEnd?: string,
): TimeRange | null {
  const reqStart = normalizeUtc7Timestamp(entry?.metadata?.requested_start);
  const reqEnd = normalizeUtc7Timestamp(entry?.metadata?.requested_end);
  const reqStartMs = Date.parse(reqStart);
  const reqEndMs = Date.parse(reqEnd);
  if (!Number.isFinite(reqStartMs) || !Number.isFinite(reqEndMs) || reqStartMs > reqEndMs) return null;

  let start = reqStart;
  let startMs = reqStartMs;
  const fStart = normalizeUtc7Timestamp(filterStart);
  const fStartMs = Date.parse(fStart);
  if (fStart && Number.isFinite(fStartMs) && fStartMs > startMs) {
    start = fStart;
    startMs = fStartMs;
  }

  let end = reqEnd;
  let endMs = reqEndMs;
  const fEnd = normalizeUtc7Timestamp(filterEnd);
  const fEndMs = Date.parse(fEnd);
  if (fEnd && Number.isFinite(fEndMs) && fEndMs < endMs) {
    end = fEnd;
    endMs = fEndMs;
  }

  return hasHourlyObservation(startMs, endMs) ? { start, end } : null;
}

export function intersectTimeRanges(a: TimeRange | null, b: TimeRange | null): TimeRange | null {
  if (!a || !b) return null;
  const aStartMs = Date.parse(a.start);
  const aEndMs = Date.parse(a.end);
  const bStartMs = Date.parse(b.start);
  const bEndMs = Date.parse(b.end);
  if (![aStartMs, aEndMs, bStartMs, bEndMs].every(Number.isFinite)) return null;

  const start = aStartMs >= bStartMs ? a.start : b.start;
  const startMs = Math.max(aStartMs, bStartMs);
  const end = aEndMs <= bEndMs ? a.end : b.end;
  const endMs = Math.min(aEndMs, bEndMs);

  return hasHourlyObservation(startMs, endMs) ? { start, end } : null;
}

export function filterComparableCollections<T extends CollectionLike>(
  entries: T[],
  baseEntry: T | undefined,
  options: { variable?: string; filterStart?: string; filterEnd?: string } = {},
): ComparableCollection<T>[] {
  if (!baseEntry) return [];
  const baseWindow = resolveCollectionWindow(baseEntry, options.filterStart, options.filterEnd);
  if (!baseWindow) return [];

  const result: ComparableCollection<T>[] = [];
  for (const candidate of entries) {
    if (candidate.id === baseEntry.id) continue;
    if (candidate.status === 'failed' || candidate.status === 'cancelled') continue;
    if (!candidate.grids?.length) continue;
    if (options.variable && !uniqueVariables(candidate).includes(options.variable)) continue;
    const overlap = intersectTimeRanges(baseWindow, resolveCollectionWindow(candidate));
    if (overlap) {
      result.push({ entry: candidate, overlap });
    }
  }
  return result;
}
