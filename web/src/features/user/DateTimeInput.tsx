import { X } from 'lucide-react';

type Props = {
  value: string;
  onChange: (next: string) => void;
  ariaLabel?: string;
  disabled?: boolean;
  defaultHour?: string;
};

const HOURS = Array.from({ length: 24 }, (_, i) => `${String(i).padStart(2, '0')}:00`);

export default function DateTimeInput({
  value,
  onChange,
  ariaLabel,
  disabled = false,
  defaultHour = '00:00',
}: Props) {
  const [datePart, rawTime] = value ? value.split('T') : ['', ''];
  const hourPart = rawTime ? `${rawTime.slice(0, 2)}:00` : defaultHour;

  const handleDateChange = (nextDate: string) => {
    if (!nextDate) {
      onChange('');
      return;
    }
    onChange(`${nextDate}T${hourPart}`);
  };

  const handleHourChange = (nextHour: string) => {
    if (!datePart) return;
    onChange(`${datePart}T${nextHour}`);
  };

  return (
    <div className="dt-input-group">
      <input
        type="date"
        className="dt-date-part"
        aria-label={ariaLabel ? `${ariaLabel} (ngày)` : 'Chọn ngày'}
        disabled={disabled}
        value={datePart}
        onChange={e => handleDateChange(e.target.value)}
      />
      <select
        className="dt-hour-part"
        aria-label={ariaLabel ? `${ariaLabel} (giờ)` : 'Chọn giờ'}
        disabled={disabled || !datePart}
        value={hourPart}
        onChange={e => handleHourChange(e.target.value)}
      >
        {HOURS.map(h => (
          <option key={h} value={h}>{h}</option>
        ))}
      </select>
      {datePart && !disabled && (
        <button
          type="button"
          className="dt-clear-btn"
          aria-label="Xóa thời điểm"
          title="Xóa thời điểm"
          onClick={() => onChange('')}
        >
          <X size={13} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
