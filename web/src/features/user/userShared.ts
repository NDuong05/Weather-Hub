import { cleanPlaceName, formatCollectionTitle, formatShortDateRange } from './variableCatalog';

export type Entry = {
  id: string;
  created_at?: string;
  status: string;
  metadata: any;
  summary: any;
  variables: { variable: string }[];
  grids: { latitude: number; longitude: number }[];
};

export const base = '/api/v1/collections';

export const collectionStatus = (status: string) => ({
  complete: 'Hoàn tất',
  completed: 'Hoàn tất',
  running: 'Đang chạy',
  queued: 'Đang chờ',
  cancelling: 'Đang hủy',
  failed: 'Thất bại',
  cancelled: 'Đã hủy',
  partial: 'Thiếu dữ liệu',
  interrupted: 'Gián đoạn',
}[status] || status);

export const statusTone = (status: string) => (
  ['complete', 'completed'].includes(status) ? 'success'
    : ['failed', 'cancelled', 'interrupted'].includes(status) ? 'danger'
      : 'warning'
);

export const sourceLabel = (source?: string) => ({
  open_meteo: 'Open-Meteo',
  era5: 'ERA5',
  era5_land: 'ERA5-Land',
  mock: 'Dữ liệu giả lập',
}[source || ''] || source || 'Không rõ');

export const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
export const endpoint = (id: string) => `${base}/${encodeURIComponent(id)}`;
export const request = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
});
export const title = (e: Entry) => formatCollectionTitle(e);
export const jobTitle = (job: any) => {
  const place = cleanPlaceName(job.place_name) || cleanPlaceName(job.collection_name) || job.job_id;
  const range = formatShortDateRange(job.requested_start || job.start_date, job.requested_end || job.end_date);
  return range ? `${place} · ${range}` : place;
};
export const chartLink = (id: string) => `/charts?collection=${encodeURIComponent(id)}`;
