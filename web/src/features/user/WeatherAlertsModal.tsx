import { useEffect, useState } from 'react';
import { BellRing, Play, Plus, Power, Trash2 } from 'lucide-react';
import { api } from '../../api';
import { confirmDialog } from '../../ConfirmDialog';
import CustomSelect from '../../CustomSelect';
import DetailModal from '../../DetailModal';
import { toast } from '../../Toast';
import { message, request, title, type Entry } from './userShared';

export type AlertRule = {
  id: number;
  collection_id: string;
  place_name: string;
  variable: string;
  operator: '>' | '>=' | '<' | '<=';
  threshold: number;
  enabled: boolean;
  cooldown_minutes: number;
  last_triggered_at?: number | null;
  last_triggered_value?: number | null;
};

const ALERT_VARIABLES = [
  { value: 'temperature_2m', label: 'Nhiệt độ 2m (°C)', unit: '°C', defaultThreshold: '35' },
  { value: 'precipitation', label: 'Lượng mưa (mm)', unit: 'mm', defaultThreshold: '10' },
  { value: 'wind_speed_10m', label: 'Tốc độ gió 10m (m/s)', unit: 'm/s', defaultThreshold: '12' },
  { value: 'relative_humidity_2m', label: 'Độ ẩm tương đối (%)', unit: '%', defaultThreshold: '85' },
  { value: 'surface_pressure', label: 'Áp suất mặt đất (hPa)', unit: 'hPa', defaultThreshold: '1005' },
  { value: 'shortwave_radiation', label: 'Bức xạ sóng ngắn (MJ/m²)', unit: 'MJ/m²', defaultThreshold: '2.5' },
] as const;

const OPERATORS = [
  { value: '>=', label: 'Lớn hơn hoặc bằng (≥)' },
  { value: '>', label: 'Lớn hơn (>)' },
  { value: '<=', label: 'Nhỏ hơn hoặc bằng (≤)' },
  { value: '<', label: 'Nhỏ hơn (<)' },
] as const;

const COOLDOWNS = [
  { value: '60', label: '1 giờ' },
  { value: '180', label: '3 giờ' },
  { value: '360', label: '6 giờ' },
  { value: '720', label: '12 giờ' },
  { value: '1440', label: '24 giờ' },
] as const;

function variableMetaShort(code: string) {
  return ALERT_VARIABLES.find(v => v.value === code) ?? { value: code, label: code, unit: '' };
}

function formatTs(epoch?: number | null) {
  if (!epoch) return 'Chưa kích hoạt';
  return new Date(epoch * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
}

type WeatherAlertsModalProps = {
  open: boolean;
  onClose: () => void;
  entries: Entry[];
  alerts: AlertRule[];
  initialCollectionId?: string;
  onReload: () => Promise<void>;
};

export default function WeatherAlertsModal({
  open,
  onClose,
  entries,
  alerts,
  initialCollectionId,
  onReload,
}: WeatherAlertsModalProps) {
  const [collectionId, setCollectionId] = useState(initialCollectionId || entries[0]?.id || '');
  const [variable, setVariable] = useState<string>('temperature_2m');
  const [operator, setOperator] = useState<string>('>=');
  const [threshold, setThreshold] = useState('35');
  const [cooldown, setCooldown] = useState('180');
  const [busy, setBusy] = useState(false);
  const [checkingId, setCheckingId] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    if (initialCollectionId) {
      setCollectionId(initialCollectionId);
    } else if (!entries.some(e => e.id === collectionId)) {
      setCollectionId(entries[0]?.id || '');
    }
  }, [open, initialCollectionId, entries]);

  async function createRule(event: React.FormEvent) {
    event.preventDefault();
    const num = Number(threshold);
    if (!collectionId) {
      toast.warning('Hãy chọn bộ dữ liệu cần theo dõi.');
      return;
    }
    if (!Number.isFinite(num)) {
      toast.warning('Giá trị ngưỡng không hợp lệ.');
      return;
    }
    setBusy(true);
    try {
      await api('/api/v1/alerts', request('POST', {
        collection_id: collectionId,
        variable,
        operator,
        threshold: num,
        cooldown_minutes: Number(cooldown),
        enabled: true,
      }));
      toast.success('Đã tạo luật cảnh báo thời tiết. Hệ thống sẽ tự báo vào chuông thông báo khi vượt ngưỡng.');
      await onReload();
    } catch (e) {
      toast.error(message(e));
    } finally {
      setBusy(false);
    }
  }

  async function toggleRule(rule: AlertRule) {
    setBusy(true);
    try {
      await api(`/api/v1/alerts/${rule.id}`, request('PATCH', { enabled: !rule.enabled }));
      toast.info(rule.enabled ? 'Đã tạm tắt luật cảnh báo.' : 'Đã bật lại luật cảnh báo.');
      await onReload();
    } catch (e) {
      toast.error(message(e));
    } finally {
      setBusy(false);
    }
  }

  async function removeRule(rule: AlertRule) {
    if (!(await confirmDialog({
      title: 'Xóa luật cảnh báo',
      message: `Xóa luật cảnh báo ${variableMetaShort(rule.variable).label} ${rule.operator} ${rule.threshold}?`,
      confirmLabel: 'Xóa luật',
      tone: 'danger',
    }))) return;
    setBusy(true);
    try {
      await api(`/api/v1/alerts/${rule.id}`, { method: 'DELETE' });
      toast.success('Đã xóa luật cảnh báo.');
      await onReload();
    } catch (e) {
      toast.error(message(e));
    } finally {
      setBusy(false);
    }
  }

  async function checkNow(targetCollectionId: string) {
    setCheckingId(targetCollectionId);
    try {
      const res = await api<{ checked: number; triggered: any[] }>(
        `/api/v1/alerts/check/${encodeURIComponent(targetCollectionId)}`,
        request('POST'),
      );
      if (res.triggered.length > 0) {
        toast.warning(`Phát hiện ${res.triggered.length} ngưỡng vượt mức! Đã gửi thông báo vào chuông của bạn.`);
      } else {
        toast.success('Đã kiểm tra dữ liệu mới nhất: chưa có ngưỡng nào bị vượt.');
      }
      await onReload();
    } catch (e) {
      toast.error(message(e));
    } finally {
      setCheckingId(null);
    }
  }

  const entryMap = new Map(entries.map(e => [e.id, e]));

  return (
    <DetailModal
      open={open}
      onClose={onClose}
      size="lg"
      ariaLabel="Cảnh báo ngưỡng thời tiết cá nhân"
      closeLabel="Đóng cài đặt cảnh báo"
      header={(
        <div className="admin-user-title">
          <span className="confirm-icon tone-warning" aria-hidden="true"><BellRing size={19} /></span>
          <div>
            <h2>Cảnh báo ngưỡng thời tiết cá nhân</h2>
            <p className="muted">Tự động đối chiếu mỗi khi chế độ Tự động cập nhật tải dữ liệu mới và gửi cảnh báo vào mục Thông báo của bạn.</p>
          </div>
        </div>
      )}
    >
      <div className="stack">
        <form className="inset alert-form-grid" onSubmit={createRule}>
          <label className="field full-width">
            Bộ dữ liệu theo dõi
            <CustomSelect
              ariaLabel="Bộ dữ liệu theo dõi cảnh báo"
              value={collectionId}
              placeholder="Chọn bộ dữ liệu…"
              options={entries.map(e => ({ value: e.id, label: title(e) }))}
              onChange={setCollectionId}
            />
          </label>
          <label className="field">
            Biến khí hậu
            <CustomSelect
              ariaLabel="Biến khí hậu cảnh báo"
              value={variable}
              options={ALERT_VARIABLES.map(v => ({ value: v.value, label: v.label }))}
              onChange={next => {
                setVariable(next);
                const found = ALERT_VARIABLES.find(v => v.value === next);
                if (found) setThreshold(found.defaultThreshold);
              }}
            />
          </label>
          <label className="field">
            Điều kiện
            <CustomSelect
              ariaLabel="Điều kiện so sánh"
              value={operator}
              options={OPERATORS.map(o => ({ value: o.value, label: o.label }))}
              onChange={setOperator}
            />
          </label>
          <label className="field">
            Ngưỡng ({variableMetaShort(variable).unit || 'giá trị'})
            <input
              type="number"
              step="any"
              required
              value={threshold}
              onChange={e => setThreshold(e.target.value)}
            />
          </label>
          <label className="field">
            Nghỉ giữa 2 lần báo
            <CustomSelect
              ariaLabel="Thời gian nghỉ lặp báo"
              value={cooldown}
              options={COOLDOWNS.map(c => ({ value: c.value, label: c.label }))}
              onChange={setCooldown}
            />
          </label>
          <div className="toolbar full-width">
            <button className="button" type="submit" disabled={busy || !entries.length}>
              <Plus size={15} aria-hidden="true" />
              <span>{busy ? 'Đang lưu…' : 'Thêm luật cảnh báo'}</span>
            </button>
          </div>
        </form>

        <div>
          <div className="section-heading">
            <h3>Danh sách luật đang theo dõi ({alerts.length}/20)</h3>
          </div>
          {!alerts.length ? (
            <p className="empty">Chưa có luật cảnh báo nào. Thêm luật phía trên để nhận thông báo tự động khi thời tiết vượt ngưỡng.</p>
          ) : (
            <div className="stack">
              {alerts.map(rule => {
                const meta = variableMetaShort(rule.variable);
                const col = entryMap.get(rule.collection_id);
                const labelName = col ? title(col) : (rule.place_name || rule.collection_id);
                return (
                  <article className="inset alert-rule-card" key={rule.id}>
                    <div className="alert-rule-main">
                      <div className="detail-badges">
                        <span className={`status-badge ${rule.enabled ? 'success' : 'muted'}`}>
                          {rule.enabled ? 'Đang bật' : 'Đang tắt'}
                        </span>
                        <strong>{meta.label} {rule.operator} {rule.threshold}{meta.unit ? ` ${meta.unit}` : ''}</strong>
                      </div>
                      <p className="muted alert-rule-meta">
                        {labelName} · Nghỉ báo {Math.round(rule.cooldown_minutes / 60)} giờ · Lần báo cuối: {formatTs(rule.last_triggered_at)}
                        {rule.last_triggered_value != null ? ` (${rule.last_triggered_value.toFixed(1)}${meta.unit ? ` ${meta.unit}` : ''})` : ''}
                      </p>
                    </div>
                    <div className="toolbar">
                      <button
                        type="button"
                        className="button secondary"
                        disabled={busy || checkingId === rule.collection_id || !rule.enabled}
                        title="Đối chiếu ngay với dữ liệu mới nhất trong kho"
                        onClick={() => void checkNow(rule.collection_id)}
                      >
                        <Play size={14} aria-hidden="true" />
                        <span>{checkingId === rule.collection_id ? 'Đang kiểm…' : 'Kiểm tra ngay'}</span>
                      </button>
                      <button
                        type="button"
                        className="button secondary"
                        disabled={busy}
                        onClick={() => void toggleRule(rule)}
                      >
                        <Power size={14} aria-hidden="true" />
                        <span>{rule.enabled ? 'Tắt' : 'Bật'}</span>
                      </button>
                      <button
                        type="button"
                        className="button danger"
                        disabled={busy}
                        aria-label="Xóa luật cảnh báo"
                        onClick={() => void removeRule(rule)}
                      >
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </DetailModal>
  );
}
