export const TABLE_PAGE_SIZES = [10, 20, 50, 100] as const;

export type PageItem = number | 'ellipsis';

export function clampPage(page: number, totalItems: number, pageSize: number): {
  totalPages: number;
  safePage: number;
  startIndex: number;
  endIndex: number;
} {
  const safeSize = Math.max(1, pageSize);
  const totalPages = Math.max(1, Math.ceil(Math.max(0, totalItems) / safeSize));
  const safePage = Math.min(Math.max(1, Math.trunc(page) || 1), totalPages);
  const startIndex = (safePage - 1) * safeSize;
  const endIndex = Math.min(Math.max(0, totalItems), startIndex + safeSize);
  return { totalPages, safePage, startIndex, endIndex };
}

export function buildPageItems(currentPage: number, totalPages: number): PageItem[] {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, index) => index + 1);
  }
  const items: PageItem[] = [1];
  const windowStart = Math.max(2, currentPage - 1);
  const windowEnd = Math.min(totalPages - 1, currentPage + 1);

  if (windowStart > 2) items.push('ellipsis');
  for (let p = windowStart; p <= windowEnd; p += 1) {
    items.push(p);
  }
  if (windowEnd < totalPages - 1) items.push('ellipsis');
  items.push(totalPages);
  return items;
}

export function formatTableCellNumber(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const rounded = Number(value.toFixed(4));
  return Object.is(rounded, -0) ? '0' : String(rounded);
}
