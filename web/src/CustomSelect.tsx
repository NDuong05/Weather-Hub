import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronDown, Search } from 'lucide-react';

export type SelectOption = {
  value: string;
  label: string;
  meta?: string;
  disabled?: boolean;
};

type CustomSelectProps = {
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  ariaLabel?: string;
  disabled?: boolean;
  compact?: boolean;
  searchable?: boolean;
  searchPlaceholder?: string;
  className?: string;
};

type PopoverPosition = {
  left: number;
  minWidth: number;
  maxWidth: number;
  top?: number;
  bottom?: number;
  placement: 'bottom' | 'top';
};

export default function CustomSelect({
  value,
  options,
  onChange,
  placeholder = 'Chọn…',
  ariaLabel,
  disabled = false,
  compact = false,
  searchable,
  searchPlaceholder = 'Tìm nhanh…',
  className,
}: CustomSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(-1);
  const [pos, setPos] = useState<PopoverPosition>({ left: 12, minWidth: 160, maxWidth: 360, top: 0, placement: 'bottom' });

  const listboxId = useId();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const selectedOption = useMemo(
    () => options.find(opt => opt.value === value),
    [options, value],
  );

  const showSearch = searchable ?? options.length >= 10;

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase();
    if (!q) return options;
    return options.filter(opt => `${opt.label} ${opt.meta ?? ''}`.toLocaleLowerCase().includes(q));
  }, [options, query]);

  const updatePosition = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const viewportW = window.innerWidth;
    const viewportH = window.innerHeight;
    const minWidth = Math.min(Math.max(rect.width, compact ? 84 : 180), viewportW - 24);
    const maxWidth = Math.min(Math.max(rect.width, compact ? 180 : 380), viewportW - 24);
    const left = Math.max(12, Math.min(rect.left, viewportW - minWidth - 12));
    const estHeight = (showSearch ? 48 : 0) + Math.min(Math.max(options.length, 1), 7) * 38 + 16;
    const spaceBelow = viewportH - rect.bottom - 12;
    const spaceAbove = rect.top - 12;
    const openUp = spaceBelow < estHeight && spaceAbove > spaceBelow;

    if (openUp) {
      setPos({ left, minWidth, maxWidth, bottom: viewportH - rect.top + 6, placement: 'top' });
    } else {
      setPos({ left, minWidth, maxWidth, top: rect.bottom + 6, placement: 'bottom' });
    }
  }, [compact, options.length, showSearch]);

  const closeMenu = useCallback((refocusTrigger = false) => {
    setOpen(false);
    setQuery('');
    if (refocusTrigger) triggerRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;
    updatePosition();
    const selectedIdx = filtered.findIndex(opt => opt.value === value && !opt.disabled);
    const firstEnabled = filtered.findIndex(opt => !opt.disabled);
    setActiveIndex(selectedIdx >= 0 ? selectedIdx : firstEnabled);

    const frame = window.requestAnimationFrame(() => {
      if (showSearch) {
        searchInputRef.current?.focus();
      }
      const activeEl = menuRef.current?.querySelector<HTMLElement>('[aria-selected="true"]');
      activeEl?.scrollIntoView({ block: 'nearest' });
    });

    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node | null;
      const parentLabel = triggerRef.current?.closest('label');
      if (
        triggerRef.current?.contains(target) ||
        menuRef.current?.contains(target) ||
        (parentLabel && parentLabel.contains(target))
      ) {
        return;
      }
      closeMenu(false);
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeMenu(true);
      }
    };

    const onViewportChange = (event: Event) => {
      if (event.type === 'scroll' && menuRef.current?.contains(event.target as Node | null)) return;
      updatePosition();
    };

    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', onViewportChange);
    window.addEventListener('scroll', onViewportChange, true);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('resize', onViewportChange);
      window.removeEventListener('scroll', onViewportChange, true);
    };
  }, [open, updatePosition, closeMenu, showSearch]);

  useEffect(() => {
    if (!open) return;
    const nextEnabled = filtered.findIndex(opt => !opt.disabled);
    setActiveIndex(prev => (prev >= 0 && prev < filtered.length && !filtered[prev]?.disabled ? prev : nextEnabled));
  }, [filtered, open]);

  const moveActive = (delta: 1 | -1) => {
    if (!filtered.length) return;
    let idx = activeIndex;
    for (let step = 0; step < filtered.length; step++) {
      idx = (idx + delta + filtered.length) % filtered.length;
      if (!filtered[idx]?.disabled) {
        setActiveIndex(idx);
        const optionEl = menuRef.current?.querySelectorAll<HTMLElement>('[role="option"]')[idx];
        optionEl?.scrollIntoView({ block: 'nearest' });
        return;
      }
    }
  };

  const selectOption = (opt: SelectOption) => {
    if (opt.disabled) return;
    onChange(opt.value);
    closeMenu(true);
  };

  const handleKeyNavigation = (event: React.KeyboardEvent) => {
    if (disabled) return;
    if (!open) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key)) {
        event.preventDefault();
        setQuery('');
        setOpen(true);
      }
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      moveActive(1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      moveActive(-1);
    } else if (event.key === 'Home') {
      event.preventDefault();
      const first = filtered.findIndex(opt => !opt.disabled);
      if (first >= 0) setActiveIndex(first);
    } else if (event.key === 'End') {
      event.preventDefault();
      for (let i = filtered.length - 1; i >= 0; i--) {
        if (!filtered[i]?.disabled) {
          setActiveIndex(i);
          break;
        }
      }
    } else if (event.key === 'Enter' || (event.key === ' ' && !showSearch)) {
      event.preventDefault();
      const chosen = filtered[activeIndex];
      if (chosen && !chosen.disabled) selectOption(chosen);
    } else if (event.key === 'Tab') {
      closeMenu(false);
    }
  };

  const displayLabel = selectedOption?.label ?? placeholder;
  const isPlaceholder = !selectedOption;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        className={`custom-select-trigger${compact ? ' compact' : ''}${open ? ' open' : ''}${isPlaceholder ? ' is-placeholder' : ''}${className ? ` ${className}` : ''}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listboxId : undefined}
        aria-label={ariaLabel}
        title={selectedOption?.label}
        onClick={() => {
          if (disabled) return;
          setQuery('');
          setOpen(prev => !prev);
        }}
        onKeyDown={handleKeyNavigation}
      >
        <span className="custom-select-value">{displayLabel}</span>
        <ChevronDown size={compact ? 14 : 16} className={`custom-select-chevron${open ? ' open' : ''}`} aria-hidden="true" />
      </button>

      {open && createPortal(
        <div
          ref={menuRef}
          className={`custom-select-popover${compact ? ' compact' : ''} placement-${pos.placement}`}
          style={{
            left: `${pos.left}px`,
            minWidth: `${pos.minWidth}px`,
            maxWidth: `${pos.maxWidth}px`,
            ...(pos.top !== undefined ? { top: `${pos.top}px` } : { bottom: `${pos.bottom}px` }),
          }}
          onClick={event => event.stopPropagation()}
          onKeyDown={handleKeyNavigation}
        >
          {showSearch && (
            <div className="custom-select-search">
              <Search size={14} aria-hidden="true" />
              <input
                ref={searchInputRef}
                type="search"
                value={query}
                placeholder={searchPlaceholder}
                aria-label={searchPlaceholder}
                onChange={event => setQuery(event.target.value)}
              />
            </div>
          )}
          <div id={listboxId} className="custom-select-list" role="listbox" aria-label={ariaLabel}>
            {filtered.length ? filtered.map((opt, idx) => {
              const selected = opt.value === value;
              const active = idx === activeIndex;
              return (
                <button
                  key={`${opt.value}-${idx}`}
                  type="button"
                  role="option"
                  disabled={opt.disabled}
                  aria-selected={selected}
                  className={`custom-select-option${selected ? ' selected' : ''}${active ? ' active' : ''}`}
                  onMouseEnter={() => { if (!opt.disabled) setActiveIndex(idx); }}
                  onClick={() => selectOption(opt)}
                >
                  <span className="custom-select-option-label">{opt.label}</span>
                  {(opt.meta || selected) && (
                    <span className="custom-select-option-meta">
                      {opt.meta && <span className="custom-select-badge">{opt.meta}</span>}
                      {selected && <Check size={14} className="custom-select-check" aria-hidden="true" />}
                    </span>
                  )}
                </button>
              );
            }) : (
              <p className="custom-select-empty">Không có lựa chọn phù hợp.</p>
            )}
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
