import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  Activity,
  BookOpen,
  Cpu,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  ToggleLeft,
  ToggleRight,
  Trash2,
} from 'lucide-react';
import { api } from '../../api';
import { confirmDialog } from '../../ConfirmDialog';
import DetailModal from '../../DetailModal';
import { toast } from '../../Toast';
import TablePagination from '../user/TablePagination';
import Metrics from './Metrics';
import { date } from './DashboardWidgets';

export type EraKnowledgeCard = {
  id: string;
  title: string;
  keywords: string;
  summary: string;
  is_active: boolean;
  is_builtin: boolean;
  updated_at: number;
};

type EraStatus = {
  ml_ready: boolean;
  ml_models?: {
    anomaly_model_loaded?: boolean;
    forecast_model_loaded?: boolean;
  };
  llm_ready: boolean;
  llm_model: string;
  mode: string;
  knowledge_cards_count: number;
};

type EraUsageLog = {
  id?: number;
  user_id?: number | null;
  username?: string | null;
  user_name?: string | null;
  ok?: boolean;
  status?: string;
  latency_ms: number;
  error_note?: string | null;
  error?: string | null;
  created_at: number | string;
};

type EraUsage = {
  days: number;
  total_requests: number;
  success_count: number;
  error_count: number;
  success_rate_pct: number;
  avg_latency_ms: number;
  recent_logs: EraUsageLog[];
};

type CardForm = { title: string; keywords: string; summary: string; is_active: boolean };
type CardFilter = 'all' | 'active' | 'hidden' | 'builtin' | 'custom';

const emptyForm: CardForm = { title: '', keywords: '', summary: '', is_active: true };
const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : 'Không thể hoàn tất yêu cầu. Vui lòng thử lại.';
const userLabel = (log: EraUsageLog) =>
  log.user_name || (log.username ? `@${log.username}` : log.user_id != null ? `User #${log.user_id}` : '—');
const isLogOk = (log: EraUsageLog) =>
  typeof log.ok === 'boolean' ? log.ok : String(log.status || '').toLowerCase() === 'success';

export function EraAdminPage() {
  const [status, setStatus] = useState<EraStatus | null>(null);
  const [usage, setUsage] = useState<EraUsage | null>(null);
  const [cards, setCards] = useState<EraKnowledgeCard[]>([]);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<CardFilter>('all');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(12);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState<EraKnowledgeCard | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState<CardForm>(emptyForm);

  async function load() {
    setLoading(true);
    setError('');
    try {
      const [s, c, u] = await Promise.all([
        api<EraStatus>('/api/v1/era/status'),
        api<{ cards: EraKnowledgeCard[] }>('/api/v1/admin/era/knowledge-cards'),
        api<EraUsage>('/api/v1/admin/era/usage?days=7'),
      ]);
      setStatus(s);
      setCards(c.cards || []);
      setUsage(u);
    } catch (err) {
      setError(messageOf(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const counts = useMemo(() => {
    let active = 0;
    let hidden = 0;
    let builtin = 0;
    let custom = 0;
    for (const c of cards) {
      if (c.is_active) active++;
      else hidden++;
      if (c.is_builtin) builtin++;
      else custom++;
    }
    return { all: cards.length, active, hidden, builtin, custom };
  }, [cards]);

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase('vi-VN');
    return cards.filter(c => {
      if (filter === 'active' && !c.is_active) return false;
      if (filter === 'hidden' && c.is_active) return false;
      if (filter === 'builtin' && !c.is_builtin) return false;
      if (filter === 'custom' && c.is_builtin) return false;
      if (!q) return true;
      return `${c.title} ${c.keywords} ${c.summary}`.toLocaleLowerCase('vi-VN').includes(q);
    });
  }, [cards, filter, query]);

  useEffect(() => {
    setPage(1);
  }, [query, filter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const visibleCards = filtered.slice((safePage - 1) * pageSize, safePage * pageSize);

  const openCreate = () => {
    setEditing(null);
    setForm(emptyForm);
    setModalOpen(true);
  };

  const openEdit = (card: EraKnowledgeCard) => {
    setEditing(card);
    setForm({
      title: card.title,
      keywords: card.keywords,
      summary: card.summary,
      is_active: card.is_active,
    });
    setModalOpen(true);
  };

  async function saveCard(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!form.title.trim() || !form.summary.trim()) {
      toast.warning('Vui lòng nhập tiêu đề và tóm tắt thẻ tri thức.');
      return;
    }
    setBusy(true);
    const payload = {
      ...form,
      title: form.title.trim(),
      keywords: form.keywords.trim(),
      summary: form.summary.trim(),
    };
    try {
      if (editing) {
        await api<{ card: EraKnowledgeCard }>(
          `/api/v1/admin/era/knowledge-cards/${encodeURIComponent(editing.id)}`,
          { method: 'PUT', body: JSON.stringify({ ...payload, is_builtin: editing.is_builtin }) },
        );
        toast.success('Đã cập nhật thẻ tri thức.');
      } else {
        await api<{ card: EraKnowledgeCard }>('/api/v1/admin/era/knowledge-cards', {
          method: 'POST',
          body: JSON.stringify({ ...payload, is_builtin: false }),
        });
        toast.success('Đã thêm thẻ tri thức mới.');
      }
      setModalOpen(false);
      await load();
    } catch (err) {
      toast.error(messageOf(err));
    } finally {
      setBusy(false);
    }
  }

  async function toggleCard(card: EraKnowledgeCard) {
    setBusy(true);
    try {
      await api<{ card: EraKnowledgeCard }>(
        `/api/v1/admin/era/knowledge-cards/${encodeURIComponent(card.id)}`,
        {
          method: 'PUT',
          body: JSON.stringify({
            title: card.title,
            keywords: card.keywords,
            summary: card.summary,
            is_active: !card.is_active,
            is_builtin: card.is_builtin,
          }),
        },
      );
      toast.success(card.is_active ? 'Đã ẩn thẻ tri thức.' : 'Đã bật thẻ tri thức.');
      await load();
    } catch (err) {
      toast.error(messageOf(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeCard(card: EraKnowledgeCard) {
    if (
      !(await confirmDialog({
        title: 'Xóa thẻ tri thức',
        message: `Bạn có chắc muốn xóa “${card.title}” không?`,
        confirmLabel: 'Xóa thẻ',
        tone: 'danger',
      }))
    ) {
      return;
    }
    setBusy(true);
    try {
      await api<void>(`/api/v1/admin/era/knowledge-cards/${encodeURIComponent(card.id)}`, {
        method: 'DELETE',
      });
      toast.success('Đã xóa thẻ tri thức.');
      await load();
    } catch (err) {
      toast.error(messageOf(err));
    } finally {
      setBusy(false);
    }
  }

  const isHybrid = status?.mode === 'hybrid';
  const metrics: [string, string][] = [
    ['Chế độ ERA', isHybrid ? 'ERA-3B cục bộ' : 'ERA ML Core'],
    ['Lượt dùng 7 ngày', usage?.total_requests.toLocaleString('vi-VN') ?? '—'],
    ['Tỷ lệ thành công', usage ? `${usage.success_rate_pct.toLocaleString('vi-VN')}%` : '—'],
    ['Độ trễ trung bình', usage ? `${usage.avg_latency_ms.toLocaleString('vi-VN')} ms` : '—'],
  ];

  const filterTabs: { id: CardFilter; label: string; count: number }[] = [
    { id: 'all', label: 'Tất cả', count: counts.all },
    { id: 'active', label: 'Đang bật', count: counts.active },
    { id: 'hidden', label: 'Đang ẩn', count: counts.hidden },
    { id: 'builtin', label: 'Mặc định', count: counts.builtin },
    { id: 'custom', label: 'Tùy chỉnh', count: counts.custom },
  ];

  return (
    <div className="era-admin-page">
      <section className="panel era-admin-health" aria-label="Tình trạng hạ tầng ERA">
        <div className="era-health-card">
          <span className="era-health-label"><Cpu size={14} aria-hidden="true" /> Tầng 1 · ML Core (CPU)</span>
          <span className={`status-badge ${status?.ml_ready ? 'success' : 'danger'}`}>
            {status?.ml_ready ? '● Sẵn sàng' : '● Chưa tải'}
          </span>
          <small className="muted">
            Anomaly: {status?.ml_models?.anomaly_model_loaded ? 'OK' : '—'} · Forecast 24h: {status?.ml_models?.forecast_model_loaded ? 'OK' : '—'}
          </small>
        </div>
        <div className="era-health-card">
          <span className="era-health-label"><Sparkles size={14} aria-hidden="true" /> Tầng 2 · LLM Cục bộ</span>
          <span className={`status-badge ${isHybrid ? 'success' : 'warning'}`}>
            {isHybrid ? '● Hybrid GPU' : '● ML Fallback'}
          </span>
          <small className="muted">Mô hình: {status?.llm_model || 'weatherhub-era'}</small>
        </div>
        <div className="era-health-card">
          <span className="era-health-label"><BookOpen size={14} aria-hidden="true" /> Kho tri thức RAG</span>
          <strong>{counts.active.toLocaleString('vi-VN')} / {counts.all.toLocaleString('vi-VN')} thẻ đang bật</strong>
          <small className="muted">{counts.builtin} mặc định · {counts.custom} tùy chỉnh</small>
        </div>
        <div className="era-health-actions">
          <button type="button" className="button secondary" onClick={() => void load()} disabled={loading || busy}>
            <RefreshCw size={15} className={loading ? 'spin-icon' : undefined} aria-hidden="true" />
            <span>Làm mới</span>
          </button>
          <button type="button" className="button" onClick={openCreate}>
            <Plus size={15} aria-hidden="true" />
            <span>Thêm thẻ</span>
          </button>
        </div>
      </section>

      <Metrics items={metrics} />
      {error && <p className="error" role="alert">{error}</p>}

      <section className="panel">
        <div className="section-heading">
          <div>
            <h2>Kho thẻ tri thức ERA</h2>
            <p className="muted">
              Hiển thị {filtered.length.toLocaleString('vi-VN')} thẻ phù hợp — ERA tự động truy xuất khi người dùng đặt câu hỏi.
            </p>
          </div>
          <div className="section-actions">
            <label className="search-field">
              <Search size={15} aria-hidden="true" />
              <input
                value={query}
                onChange={e => setQuery(e.target.value)}
                placeholder="Tìm tiêu đề, từ khóa, nội dung…"
                aria-label="Tìm thẻ tri thức"
              />
            </label>
          </div>
        </div>

        <div className="era-filter-pills" role="tablist" aria-label="Lọc thẻ tri thức">
          {filterTabs.map(tab => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={filter === tab.id}
              className={`era-filter-pill${filter === tab.id ? ' active' : ''}`}
              onClick={() => setFilter(tab.id)}
            >
              <span>{tab.label}</span>
              <span className="era-filter-count">{tab.count}</span>
            </button>
          ))}
        </div>

        {loading ? (
          <p className="muted">Đang tải danh sách thẻ tri thức…</p>
        ) : visibleCards.length === 0 ? (
          <p className="empty">Không có thẻ tri thức nào khớp bộ lọc hiện tại.</p>
        ) : (
          <>
            <div className="card-list">
              {visibleCards.map(card => (
                <article className="card-list-item" key={card.id}>
                  <div className="card-list-main">
                    <div className="card-list-title-row">
                      <h3>{card.title}</h3>
                      <span className="status-badge">{card.is_builtin ? 'Mặc định' : 'Tùy chỉnh'}</span>
                      <span className={`status-badge ${card.is_active ? 'success' : 'danger'}`}>
                        {card.is_active ? 'Đang bật' : 'Đang ẩn'}
                      </span>
                    </div>
                    <p className="muted">{card.summary}</p>
                    {card.keywords && (
                      <div className="era-kw-chips">
                        {card.keywords.split(/\s+/).filter(Boolean).slice(0, 6).map((kw, idx) => (
                          <span className="era-kw-chip" key={`${card.id}-kw-${idx}`}>{kw}</span>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="card-list-actions">
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => void toggleCard(card)}
                      disabled={busy}
                      title={card.is_active ? 'Ẩn thẻ này' : 'Bật thẻ này'}
                    >
                      {card.is_active ? <ToggleLeft size={15} /> : <ToggleRight size={15} />}
                      <span>{card.is_active ? 'Ẩn' : 'Bật'}</span>
                    </button>
                    <button
                      type="button"
                      className="icon-button"
                      onClick={() => openEdit(card)}
                      aria-label={`Sửa ${card.title}`}
                      title="Sửa thẻ"
                      disabled={busy}
                    >
                      <Pencil size={15} />
                    </button>
                    <button
                      type="button"
                      className="icon-button danger"
                      onClick={() => void removeCard(card)}
                      aria-label={`Xóa ${card.title}`}
                      title="Xóa thẻ"
                      disabled={busy}
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                </article>
              ))}
            </div>

            <TablePagination
              totalItems={filtered.length}
              page={safePage}
              pageSize={pageSize}
              onPageChange={setPage}
              onPageSizeChange={size => {
                setPageSize(size);
                setPage(1);
              }}
              ariaLabel="Phân trang thẻ tri thức ERA"
            />
          </>
        )}
      </section>

      <section className="panel">
        <div className="section-heading">
          <div>
            <h2><Activity size={16} aria-hidden="true" style={{ verticalAlign: '-2px', marginRight: 6 }} />Nhật ký sử dụng ERA gần đây</h2>
            <p className="muted">25 yêu cầu gần nhất trong {usage?.days ?? 7} ngày qua</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Người dùng</th>
                <th>Trạng thái</th>
                <th className="table-num-cell">Độ trễ (ms)</th>
                <th>Ghi chú lỗi</th>
                <th>Thời gian (UTC+7)</th>
              </tr>
            </thead>
            <tbody>
              {(usage?.recent_logs ?? []).map((log, i) => {
                const ok = isLogOk(log);
                return (
                  <tr key={log.id ?? `${log.created_at}-${i}`}>
                    <td>{userLabel(log)}</td>
                    <td>
                      <span className={`status-badge ${ok ? 'success' : 'danger'}`}>
                        {ok ? 'Thành công' : 'Lỗi'}
                      </span>
                    </td>
                    <td className="table-num-cell">{log.latency_ms.toLocaleString('vi-VN')}</td>
                    <td>{log.error_note || log.error || '—'}</td>
                    <td className="table-time-cell">{date(log.created_at)}</td>
                  </tr>
                );
              })}
              {(usage?.recent_logs ?? []).length === 0 && (
                <tr>
                  <td colSpan={5} className="muted">Chưa có nhật ký sử dụng trong 7 ngày qua.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <DetailModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        header={
          <>
            <h2>{editing ? 'Sửa thẻ tri thức ERA' : 'Thêm thẻ tri thức ERA'}</h2>
            <p className="muted">Nội dung này được ERA ưu tiên trích dẫn khi trả lời người dùng.</p>
          </>
        }
        ariaLabel="Biểu mẫu thẻ tri thức ERA"
        size="lg"
      >
        <form className="era-card-form" onSubmit={saveCard}>
          <label>
            Tiêu đề
            <input
              required
              placeholder="Ví dụ: Cách đọc độ phủ dữ liệu"
              value={form.title}
              onChange={e => setForm({ ...form, title: e.target.value })}
            />
          </label>
          <label>
            Từ khóa tìm kiếm (không dấu, cách nhau bằng dấu cách)
            <input
              placeholder="do phu coverage hang tin cay"
              value={form.keywords}
              onChange={e => setForm({ ...form, keywords: e.target.value })}
            />
          </label>
          <label className="full-width">
            Nội dung tóm tắt
            <textarea
              required
              rows={5}
              placeholder="Viết ngắn gọn 2–3 câu chính xác về tính năng hoặc kiến thức khí tượng…"
              value={form.summary}
              onChange={e => setForm({ ...form, summary: e.target.value })}
            />
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={e => setForm({ ...form, is_active: e.target.checked })}
            />
            <span>Kích hoạt ngay (ERA được phép trích dẫn thẻ này)</span>
          </label>
          <div className="form-actions">
            <button type="button" className="button secondary" onClick={() => setModalOpen(false)}>
              Hủy
            </button>
            <button type="submit" className="button" disabled={busy}>
              {busy ? 'Đang lưu…' : 'Lưu thẻ'}
            </button>
          </div>
        </form>
      </DetailModal>
    </div>
  );
}

export default EraAdminPage;
