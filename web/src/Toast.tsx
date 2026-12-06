import { useEffect, useState } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from 'lucide-react';
import { dismissToast, getToasts, subscribeToasts, toast, type ToastItem, type ToastTone } from './toastStore';

export { toast, type ToastItem, type ToastTone };

function ToastIcon({ tone }: { tone: ToastTone }) {
  if (tone === 'success') return <CheckCircle2 size={18} aria-hidden="true" />;
  if (tone === 'error') return <AlertCircle size={18} aria-hidden="true" />;
  if (tone === 'warning') return <AlertTriangle size={18} aria-hidden="true" />;
  return <Info size={18} aria-hidden="true" />;
}

function ToastCard({ item }: { item: ToastItem }) {
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (paused || item.duration <= 0) return;
    const timer = window.setTimeout(() => dismissToast(item.id), item.duration);
    return () => window.clearTimeout(timer);
  }, [item.id, item.duration, paused]);

  return (
    <div
      className={`toast-card toast-${item.tone}${paused ? ' toast-paused' : ''}`}
      role={item.tone === 'error' ? 'alert' : 'status'}
      aria-live={item.tone === 'error' ? 'assertive' : 'polite'}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
    >
      <span className="toast-icon"><ToastIcon tone={item.tone} /></span>
      <div className="toast-body">
        <strong className="toast-title">{item.title}</strong>
        <p className="toast-message">{item.message}</p>
      </div>
      <button
        type="button"
        className="icon-button toast-close"
        aria-label="Đóng thông báo"
        onClick={() => dismissToast(item.id)}
      >
        <X size={15} />
      </button>
      {item.duration > 0 && (
        <span
          className="toast-progress"
          style={{ animationDuration: `${item.duration}ms` }}
          aria-hidden="true"
        />
      )}
    </div>
  );
}

export function ToastViewport() {
  const [current, setCurrent] = useState<ToastItem[]>(() => getToasts());

  useEffect(() => subscribeToasts(setCurrent), []);

  if (!current.length) return null;

  return (
    <div className="toast-viewport" aria-label="Thông báo trạng thái">
      {current.map(item => <ToastCard key={item.id} item={item} />)}
    </div>
  );
}

export default ToastViewport;
