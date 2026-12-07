import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertCircle, AlertTriangle, HelpCircle, X } from 'lucide-react';

export type ConfirmTone = 'danger' | 'warning' | 'primary';

export type ConfirmOptions = {
  title?: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: ConfirmTone;
};

type PendingConfirm = Required<ConfirmOptions> & {
  resolve: (accepted: boolean) => void;
};

type Listener = (current: PendingConfirm | null) => void;

const queue: PendingConfirm[] = [];
let activeConfirm: PendingConfirm | null = null;
const listeners = new Set<Listener>();

function emit() {
  for (const listener of listeners) listener(activeConfirm);
}

function advanceQueue() {
  activeConfirm = queue.shift() ?? null;
  emit();
}

function settle(accepted: boolean) {
  const current = activeConfirm;
  if (!current) return;
  activeConfirm = null;
  current.resolve(accepted);
  advanceQueue();
}

export function confirmDialog(input: string | ConfirmOptions): Promise<boolean> {
  const opts: ConfirmOptions = typeof input === 'string' ? { message: input } : input;
  const tone: ConfirmTone = opts.tone ?? 'warning';
  const defaultTitle =
    tone === 'danger' ? 'Xác nhận thao tác nguy hiểm' : tone === 'warning' ? 'Xác nhận thao tác' : 'Xác nhận';
  const defaultConfirmLabel =
    tone === 'danger' ? 'Xác nhận xóa' : 'Xác nhận';

  return new Promise<boolean>((resolve) => {
    const entry: PendingConfirm = {
      title: opts.title ?? defaultTitle,
      message: opts.message,
      confirmLabel: opts.confirmLabel ?? defaultConfirmLabel,
      cancelLabel: opts.cancelLabel ?? 'Hủy',
      tone,
      resolve,
    };
    if (!activeConfirm) {
      activeConfirm = entry;
      emit();
    } else {
      queue.push(entry);
    }
  });
}

export default function ConfirmDialogHost() {
  const [current, setCurrent] = useState<PendingConfirm | null>(activeConfirm);
  const cancelBtnRef = useRef<HTMLButtonElement | null>(null);
  const confirmBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    listeners.add(setCurrent);
    setCurrent(activeConfirm);
    return () => {
      listeners.delete(setCurrent);
    };
  }, []);

  useEffect(() => {
    if (!current) return;
    const prevActive = document.activeElement as HTMLElement | null;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const frame = window.requestAnimationFrame(() => {
      if (current.tone === 'danger') cancelBtnRef.current?.focus();
      else confirmBtnRef.current?.focus();
    });

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        settle(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = prevOverflow;
      prevActive?.focus?.();
    };
  }, [current]);

  if (!current) return null;

  const Icon = current.tone === 'danger' ? AlertTriangle : current.tone === 'warning' ? AlertCircle : HelpCircle;

  return createPortal(
    <div
      className="confirm-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) settle(false);
      }}
    >
      <div
        className={`confirm-modal tone-${current.tone}`}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        aria-describedby="confirm-dialog-message"
      >
        <div className="confirm-modal-head">
          <span className={`confirm-icon tone-${current.tone}`} aria-hidden="true">
            <Icon size={20} />
          </span>
          <div className="confirm-copy">
            <h2 id="confirm-dialog-title">{current.title}</h2>
            <p id="confirm-dialog-message">{current.message}</p>
          </div>
          <button
            type="button"
            className="icon-button confirm-close"
            aria-label="Đóng hộp thoại xác nhận"
            onClick={() => settle(false)}
          >
            <X size={17} aria-hidden="true" />
          </button>
        </div>
        <div className="confirm-modal-actions">
          <button
            ref={cancelBtnRef}
            type="button"
            className="button secondary"
            onClick={() => settle(false)}
          >
            {current.cancelLabel}
          </button>
          <button
            ref={confirmBtnRef}
            type="button"
            className={current.tone === 'danger' ? 'button danger-solid' : 'button'}
            onClick={() => settle(true)}
          >
            {current.confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
