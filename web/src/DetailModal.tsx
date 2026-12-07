import { useEffect, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';

type DetailModalProps = {
  open: boolean;
  onClose: () => void;
  header: ReactNode;
  children: ReactNode;
  ariaLabel: string;
  closeLabel?: string;
  size?: 'md' | 'lg' | 'xl';
  disabledClose?: boolean;
};

export default function DetailModal({
  open,
  onClose,
  header,
  children,
  ariaLabel,
  closeLabel = 'Đóng chi tiết',
  size = 'md',
  disabledClose = false,
}: DetailModalProps) {
  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || disabledClose) return;
      if (document.querySelector('.custom-select-popover, .confirm-backdrop')) return;
      event.preventDefault();
      onClose();
    };

    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose, disabledClose]);

  if (!open) return null;

  return createPortal(
    <div
      className="form-modal-backdrop detail-modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !disabledClose) onClose();
      }}
    >
      <section
        className={`detail-modal size-${size}`}
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel}
      >
        <div className="detail-modal-head">
          <div className="detail-modal-title-wrap">{header}</div>
          <button
            type="button"
            className="icon-button detail-modal-close"
            aria-label={closeLabel}
            disabled={disabledClose}
            onClick={onClose}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <div className="detail-modal-body">{children}</div>
      </section>
    </div>,
    document.body,
  );
}
