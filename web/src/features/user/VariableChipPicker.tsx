import { useMemo, useState } from 'react';
import { Check, Search, X } from 'lucide-react';

type VariableChipPickerProps = {
  options: string[];
  selected: string[];
  getLabel: (variable: string) => string;
  onChange: (next: string[]) => void;
};

export default function VariableChipPicker({ options, selected, getLabel, onChange }: VariableChipPickerProps) {
  const [query, setQuery] = useState('');
  const selectedSet = useMemo(() => new Set(selected), [selected]);
  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase('vi-VN');
    if (!q) return options;
    return options.filter(v => getLabel(v).toLocaleLowerCase('vi-VN').includes(q) || v.toLocaleLowerCase('vi-VN').includes(q));
  }, [options, query, getLabel]);

  function toggle(variable: string) {
    const exists = selectedSet.has(variable);
    onChange(options.filter(item => (item === variable ? !exists : selectedSet.has(item))));
  }

  return (
    <div className="var-picker" role="group" aria-label="Chọn biến khí hậu">
      <div className="var-picker-head">
        <div className="var-picker-title">
          <span>Biến khí hậu</span>
          <span className={`var-picker-count${selected.length ? ' active' : ''}`}>
            {selected.length}/{options.length}
          </span>
        </div>
        <div className="var-picker-tools">
          {options.length > 8 && (
            <div className="var-picker-search">
              <Search size={13} aria-hidden="true" />
              <input
                type="text"
                value={query}
                onChange={e => setQuery(e.target.value)}
                placeholder="Tìm biến…"
                aria-label="Lọc nhanh biến khí hậu"
              />
              {query && (
                <button type="button" className="var-picker-clear" aria-label="Xóa từ khóa lọc biến" onClick={() => setQuery('')}>
                  <X size={12} aria-hidden="true" />
                </button>
              )}
            </div>
          )}
          <div className="var-picker-actions">
            <button
              type="button"
              className="var-action-pill"
              disabled={!options.length || selected.length === options.length}
              onClick={() => onChange([...options])}
            >
              Chọn tất cả
            </button>
            <button
              type="button"
              className="var-action-pill"
              disabled={!selected.length}
              onClick={() => onChange([])}
            >
              Bỏ chọn
            </button>
          </div>
        </div>
      </div>

      {!options.length ? (
        <p className="muted var-picker-empty">Chưa có biến khí hậu khả dụng.</p>
      ) : !filtered.length ? (
        <p className="muted var-picker-empty">Không tìm thấy biến phù hợp với “{query}”.</p>
      ) : (
        <div className="var-chip-grid">
          {filtered.map(variable => {
            const active = selectedSet.has(variable);
            return (
              <button
                key={variable}
                type="button"
                className={`var-chip${active ? ' active' : ''}`}
                aria-pressed={active}
                onClick={() => toggle(variable)}
              >
                {active && <Check size={13} strokeWidth={2.5} aria-hidden="true" />}
                <span>{getLabel(variable)}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
