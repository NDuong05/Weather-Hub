export type ToastTone = 'success' | 'error' | 'warning' | 'info';

export type ToastItem = {
  id: number;
  tone: ToastTone;
  title: string;
  message: string;
  duration: number;
  createdAt: number;
};

export const MAX_TOASTS = 4;
const DEDUPE_MS = 1200;
const DEFAULT_TITLES: Record<ToastTone, string> = {
  success: 'Thành công',
  error: 'Đã xảy ra lỗi',
  warning: 'Lưu ý',
  info: 'Thông báo',
};
const DEFAULT_DURATIONS: Record<ToastTone, number> = {
  success: 3600,
  info: 3800,
  warning: 4800,
  error: 5800,
};

let nextId = 1;
let items: ToastItem[] = [];
const listeners = new Set<(current: ToastItem[]) => void>();

function emit() {
  const snapshot = [...items];
  listeners.forEach(listener => listener(snapshot));
}

export function subscribeToasts(listener: (current: ToastItem[]) => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function pushToast(tone: ToastTone, message: string, options?: { title?: string; duration?: number }) {
  const cleanMessage = message.trim();
  if (!cleanMessage) return -1;
  const now = Date.now();
  const title = options?.title?.trim() || DEFAULT_TITLES[tone];
  const duplicate = items.find(
    item => item.tone === tone && item.message === cleanMessage && now - item.createdAt < DEDUPE_MS,
  );
  if (duplicate) return duplicate.id;

  const entry: ToastItem = {
    id: nextId++,
    tone,
    title,
    message: cleanMessage,
    duration: options?.duration ?? DEFAULT_DURATIONS[tone],
    createdAt: now,
  };
  items = [...items, entry].slice(-MAX_TOASTS);
  emit();
  return entry.id;
}

export function dismissToast(id: number) {
  const next = items.filter(item => item.id !== id);
  if (next.length === items.length) return;
  items = next;
  emit();
}

export function clearToasts() {
  if (!items.length) return;
  items = [];
  emit();
}

export function getToasts() {
  return [...items];
}

export const toast = {
  success: (message: string, title?: string) => pushToast('success', message, { title }),
  error: (message: string, title?: string) => pushToast('error', message, { title }),
  warning: (message: string, title?: string) => pushToast('warning', message, { title }),
  info: (message: string, title?: string) => pushToast('info', message, { title }),
  dismiss: dismissToast,
  clear: clearToasts,
};
