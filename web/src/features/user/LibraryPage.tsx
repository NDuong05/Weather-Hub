import { useEffect, useRef, useState } from 'react';
import { ChevronDown, Pin, PinOff, RefreshCw } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import { api } from '../../api';
import { useAuth } from '../../auth';
import { confirmDialog } from '../../ConfirmDialog';
import CustomSelect from '../../CustomSelect';
import { CardListSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import CollectionDetail from './CollectionDetail';
import { MAX_HOME_PINS, MAX_LIVE_SCHEDULES, pinStorageKey, readPinnedIds, writePinnedIds } from './pins';
import { base, chartLink, endpoint, message, request, title, type Entry } from './userShared';

const ErrorMessage = ({ error }: { error: string }) => (error ? <p className="error" role="alert">{error}</p> : null);

export default function LibraryPage() {
  const location = useLocation();
  const { user } = useAuth();
  const pinKey = pinStorageKey(user?.id);
  const [pins, setPins] = useState<string[]>(() => readPinnedIds(pinKey));
  const [libraryTab, setLibraryTab] = useState<'recent' | 'pinned'>('recent');
  const [draft, setDraft] = useState('');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [selected, setSelected] = useState<Entry | null>(null);
  const [quality, setQuality] = useState<any>(null);
  const [schedule, setSchedule] = useState<any>(null);
  const [interval, setIntervalHours] = useState(3);
  const [error, setError] = useState('');
  const [schedules, setSchedules] = useState<Record<string, any>>({});
  const [disclosure, setDisclosure] = useState<string | null>(null);
  const disclosureRoot = useRef<HTMLDivElement>(null);
  const scheduleVersion = useRef(0);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState('');
  const [opening, setOpening] = useState(false);
  const [refreshingId, setRefreshingId] = useState<string | null>(null);
  const [detailRequested, setDetailRequested] = useState(false);
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const listVersion = useRef(0);
  const openVersion = useRef(0);

  const load = () => {
    const version = ++listVersion.current;
    setListLoading(true); setListError('');
    const p = new URLSearchParams({ search, limit: '500', offset: '0' });
    return api<{ collections: Entry[] }>(`${base}?${p}`)
      .then(r => { if (version === listVersion.current) setEntries(r.collections); })
      .catch(e => { if (version === listVersion.current) setListError(message(e)); })
      .finally(() => { if (version === listVersion.current) setListLoading(false); });
  };

  const loadSchedules = () => api<{ schedules: any[] }>(`${base}/live`, { passive: true }).then(r => {
    const map = Object.fromEntries(r.schedules.map(s => [s.collection_id, s]));
    setSchedules(map);
    const activeIds = r.schedules.filter(s => s.enabled).map(s => s.collection_id);
    if (activeIds.length) {
      setPins(current => {
        const missing = activeIds.filter(id => !current.includes(id));
        return missing.length ? writePinnedIds(pinKey, [...current, ...missing]) : current;
      });
    }
  }).catch(e => setListError(message(e)));

  useEffect(() => { setPins(readPinnedIds(pinKey)); }, [pinKey]);
  useEffect(() => { void load(); void loadSchedules(); return () => { listVersion.current++; }; }, [search]);
  useEffect(() => {
    if (!disclosure) return;
    const outside = (event: PointerEvent) => { if (!disclosureRoot.current?.contains(event.target as Node)) { scheduleVersion.current++; setDisclosure(null); } };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') { scheduleVersion.current++; setDisclosure(null); } };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape); };
  }, [disclosure]);

  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const term = q.get('search') || '';
    setDraft(term); setSearch(term); setOffset(0);
    let id = q.get('collection');
    try { const saved = JSON.parse(q.get('stored_applied') || 'null'); if (!id && Array.isArray(saved) && typeof saved[0] === 'string') id = saved[0]; } catch { /* Ignore invalid state. */ }
    if (id) void open(id); else { openVersion.current++; setOpening(false); setDetailRequested(false); setSelected(null); setQuality(null); setSchedule(null); }
    return () => { openVersion.current++; };
  }, [location.search]);

  const activeLiveCount = Object.values(schedules).filter(s => s?.enabled).length;
  function pinEntry(id: string) {
    setPins(current => (current.includes(id) ? current : writePinnedIds(pinKey, [...current, id])));
  }

  async function togglePin(id: string) {
    setError('');
    if (pins.includes(id)) {
      const live = schedules[id];
      if (live?.enabled) {
        try {
          const result = await api<any>(`${endpoint(id)}/live`, request('PUT', { enabled: false, interval_hours: live.requested_interval_hours || interval }));
          if (disclosure === id) setSchedule(result);
          await loadSchedules();
        } catch (err) {
          setError(message(err));
          return;
        }
      }
      setPins(current => writePinnedIds(pinKey, current.filter(item => item !== id)));
      setDisclosure(null);
      toast.info(live?.enabled ? 'Đã bỏ ghim và tắt tự động cập nhật.' : 'Đã bỏ ghim, chuyển về mục Dữ liệu vừa thu thập.');
      return;
    }
    pinEntry(id);
    setDisclosure(null);
    toast.success('Đã ghim sang mục Dữ liệu đã ghim.');
  }

  async function toggleLive(id: string, enabled: boolean) {
    setError('');
    const alreadyEnabled = !!schedules[id]?.enabled;
    if (enabled && !alreadyEnabled && activeLiveCount >= MAX_LIVE_SCHEDULES) {
      toast.warning(`Chỉ có thể bật tự động cập nhật tối đa ${MAX_LIVE_SCHEDULES} bộ dữ liệu.`, 'Đã đạt giới hạn 5/5');
      return;
    }
    try {
      const result = await api<any>(`${endpoint(id)}/live`, request('PUT', { enabled, interval_hours: interval }));
      if (disclosure === id) setSchedule(result);
      await loadSchedules();
      if (enabled) {
        const wasPinned = pins.includes(id);
        pinEntry(id);
        if (!wasPinned && libraryTab === 'recent') setDisclosure(null);
        toast.success(wasPinned ? `Đã bật tự động cập nhật (${interval} giờ).` : `Đã bật tự động cập nhật (${interval} giờ) và tự động ghim.`);
      } else {
        toast.info('Đã tắt tự động cập nhật (vẫn giữ trạng thái ghim).');
      }
    } catch (err) {
      toast.error(message(err));
    }
  }

  const pinOrder = new Map(pins.map((id, idx) => [id, idx]));
  const pinnedEntries = entries.filter(e => pinOrder.has(e.id)).sort((a, b) => (pinOrder.get(a.id) ?? 0) - (pinOrder.get(b.id) ?? 0));
  const recentEntries = entries.filter(e => !pinOrder.has(e.id));
  const tabEntries = libraryTab === 'pinned' ? pinnedEntries : recentEntries;
  const pageSize = 8;
  const safeOffset = tabEntries.length === 0 ? 0 : Math.min(offset, Math.floor((tabEntries.length - 1) / pageSize) * pageSize);
  const visibleEntries = tabEntries.slice(safeOffset, safeOffset + pageSize);

  async function open(id: string, focus = false) {
    const version = ++openVersion.current;
    setOpening(true); setDetailRequested(true); setError(''); setSelected(null); setQuality(null); setSchedule(null);
    try {
      const entry = await api<Entry>(endpoint(id));
      if (version !== openVersion.current) return;
      setSelected(entry);
      setOpening(false);
      if (focus) requestAnimationFrame(() => { if (version === openVersion.current) detailHeading.current?.focus(); });
    } catch (e) { if (version === openVersion.current) setError(message(e)); }
    finally { if (version === openVersion.current) setOpening(false); }
  }

  async function action(fn: () => Promise<any>) { setError(''); try { await fn(); } catch (e) { toast.error(message(e)); } }

  if (detailRequested) {
    return (
      <CollectionDetail
        selected={selected}
        opening={opening}
        error={error}
        quality={quality}
        detailHeading={detailHeading}
        onBack={() => {
          openVersion.current++;
          setDetailRequested(false);
          setOpening(false);
          setSelected(null);
          setQuality(null);
          const url = new URL(window.location.href);
          url.searchParams.delete('collection');
          url.searchParams.delete('stored_applied');
          window.history.replaceState(window.history.state, '', url);
        }}
        onQualityChange={setQuality}
        onAction={action}
      />
    );
  }

  return (
    <div className="library-page">
      <section aria-label="Danh sách bộ dữ liệu">
        <form className="library-search" onSubmit={e => { e.preventDefault(); setOffset(0); if (draft === search) { void load(); void loadSchedules(); } else { setSearch(draft); } }}>
          <label className="field">Tìm bộ dữ liệu đã lưu<input value={draft} onChange={e => setDraft(e.target.value)} placeholder="Ví dụ: Hà Nội, nhiệt độ, 2025-01"/></label>
          <button className="button secondary">Tìm dữ liệu</button>
        </form>
        <div className="library-tabs-bar">
          <div className="segmented library-tabs" role="tablist" aria-label="Phân loại kho dữ liệu">
            <button type="button" role="tab" aria-selected={libraryTab === 'recent'} aria-pressed={libraryTab === 'recent'} onClick={() => { setLibraryTab('recent'); setOffset(0); setDisclosure(null); }}>Dữ liệu vừa thu thập ({recentEntries.length})</button>
            <button type="button" role="tab" aria-selected={libraryTab === 'pinned'} aria-pressed={libraryTab === 'pinned'} onClick={() => { setLibraryTab('pinned'); setOffset(0); setDisclosure(null); }}>Dữ liệu đã ghim ({pinnedEntries.length})</button>
          </div>
          <span className="muted library-tab-hint">Tự động cập nhật: <strong>{activeLiveCount}/{MAX_LIVE_SCHEDULES}</strong>{libraryTab === 'pinned' ? ` · ${MAX_HOME_PINS} bộ đầu tiên hiện trên Trang chủ` : ''}</span>
        </div>
        {search && <p className="muted">Kết quả cho “{search}”{draft !== search && ' · Chưa áp dụng từ khóa mới'}</p>}
        <ErrorMessage error={listError}/><ErrorMessage error={error}/>
        {listLoading && <CardListSkeleton count={3} label="Đang tải danh sách bộ dữ liệu…" />}
        {!listLoading && !visibleEntries.length && !listError && <p className="empty">{libraryTab === 'pinned' ? 'Chưa có bộ dữ liệu nào được ghim.' : 'Không có bộ dữ liệu chưa ghim nào.'}</p>}
        <div className="library-cards">
          {visibleEntries.map(e => {
            const live = schedules[e.id];
            const isPinned = pinOrder.has(e.id);
            const canEnableLive = !!live?.enabled || activeLiveCount < MAX_LIVE_SCHEDULES;
            const count = e.summary?.available_count, expected = e.summary?.expected_count;
            const format = (value: unknown, time = false) => typeof value === 'string' && Number.isFinite(Date.parse(value)) ? new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', year: 'numeric', ...(time ? { hour: '2-digit', minute: '2-digit', hour12: false } : {}) }).format(new Date(value)) : '—';
            return (
              <article className="library-card" key={e.id}>
                <div className="library-card-heading">
                  <h2>{title(e)}</h2>
                  <div className="library-badges">
                    {isPinned && <span className="badge">Đã ghim</span>}
                    {live?.enabled && <span className="badge">{live.backed_off ? 'Tự giãn' : 'Tự động'} · {live.effective_interval_hours} giờ</span>}
                    {typeof count === 'number' && typeof expected === 'number' && expected > 0 && <span className="badge">{count >= expected ? 'Đủ dữ liệu' : 'Thiếu dữ liệu'}</span>}
                  </div>
                </div>
                <p className="muted library-meta">
                  {format(e.metadata.requested_start)} → {format(e.metadata.requested_end)}{typeof count === 'number' && typeof expected === 'number' ? ` · Đã lưu ${count}/${expected} giá trị chính` : ''}<br/>
                  {e.created_at && <>Thu thập lúc: {format(e.created_at, true)}</>}
                </p>
                <div className="library-actions">
                  <button className="button" onClick={() => void open(e.id, true)}>Xem dữ liệu</button>
                  {e.grids?.length ? <a className="button secondary" href={chartLink(e.id)}>Vẽ biểu đồ</a> : <button className="button secondary" disabled>Vẽ biểu đồ</button>}
                  <button className="button danger" disabled={['queued', 'running', 'cancelling'].includes(e.status)} onClick={async () => { if (await confirmDialog({ title: 'Xóa bộ dữ liệu', message: 'Xóa vĩnh viễn bộ dữ liệu này? Thao tác không thể hoàn tác.', confirmLabel: 'Xóa bộ dữ liệu', tone: 'danger' })) void action(async () => { await api(endpoint(e.id), request('DELETE')); setPins(current => current.includes(e.id) ? writePinnedIds(pinKey, current.filter(item => item !== e.id)) : current); if (selected?.id === e.id) { openVersion.current++; setSelected(null); setDetailRequested(false); } toast.success('Đã xóa bộ dữ liệu.'); await load(); await loadSchedules(); }); }}>Xóa</button>
                  {e.metadata.source !== 'open_meteo' && (
                    <button className="button secondary" aria-pressed={isPinned} onClick={() => void togglePin(e.id)}>
                      {isPinned ? <><PinOff size={15} aria-hidden="true" /><span>Bỏ ghim</span></> : <><Pin size={15} aria-hidden="true" /><span>Ghim</span></>}
                    </button>
                  )}
                  {e.metadata.source === 'open_meteo' && (
                    <div className="library-update" ref={disclosure === e.id ? disclosureRoot : undefined}>
                      <button className="button secondary library-update-trigger" aria-expanded={disclosure === e.id} aria-controls={`live-${e.id}`} onClick={() => { const version = ++scheduleVersion.current; if (disclosure === e.id) { setDisclosure(null); return; } setDisclosure(e.id); setSchedule(null); setError(''); api<any>(`${endpoint(e.id)}/live`).then(value => { if (version === scheduleVersion.current) { setSchedule(value); setIntervalHours(value.requested_interval_hours); } }).catch(err => { if (version === scheduleVersion.current) setError(message(err)); }); }}>
                        <span>Cập nhật</span><ChevronDown size={16} className="disclosure-chevron" aria-hidden="true" />
                      </button>
                      {disclosure === e.id && (
                        <div className="library-disclosure" id={`live-${e.id}`}>
                          {schedule ? (
                            <>
                              <div className="library-toggle-row">
                                <label className="library-toggle" title={!canEnableLive ? `Đã đạt giới hạn ${MAX_LIVE_SCHEDULES}/${MAX_LIVE_SCHEDULES} bộ tự động cập nhật` : undefined}><input type="checkbox" checked={!!schedule.enabled} disabled={!canEnableLive} onChange={event => void toggleLive(e.id, event.target.checked)}/><span>Tự động cập nhật</span></label>
                                <span className={`status-badge ${schedule.enabled ? 'success' : 'muted'}`}>{schedule.enabled ? 'Đang bật' : 'Đang tắt'}</span>
                              </div>
                              <p className="muted library-disclosure-hint">Đang bật {activeLiveCount}/{MAX_LIVE_SCHEDULES} · Bật tự động sẽ tự ghim bộ này.</p>
                              <label className="field">Chu kỳ cập nhật<CustomSelect ariaLabel="Chu kỳ cập nhật" value={String(interval)} options={[1, 3, 6, 24].map(n => ({ value: String(n), label: `${n} giờ` }))} onChange={raw => { const value = Number(raw); setIntervalHours(value); void action(async () => { const result = await api<any>(`${endpoint(e.id)}/live`, request('PUT', { enabled: !!schedule.enabled, interval_hours: value })); if (disclosure === e.id) setSchedule(result); toast.success(`Đã đổi chu kỳ cập nhật thành ${value} giờ.`); await loadSchedules(); }); }} /></label>
                              <button className="button" disabled={refreshingId === e.id} onClick={() => void action(async () => { setRefreshingId(e.id); try { const res = await api<any>(`${endpoint(e.id)}/refresh`, request('POST')); toast.success(res?.status === 'up_to_date' ? 'Dữ liệu đã ở trạng thái mới nhất.' : `Đã cập nhật thêm ${res?.added_hours ?? 0} giờ dữ liệu.`); await load(); await loadSchedules(); } finally { setRefreshingId(null); } })}><RefreshCw size={15} className={refreshingId === e.id ? 'spin-icon' : undefined} aria-hidden="true" /><span>{refreshingId === e.id ? 'Đang cập nhật…' : 'Cập nhật ngay'}</span></button>
                              <div className="library-disclosure-divider" role="separator" />
                              <button className="button secondary library-pin-button" aria-pressed={isPinned} onClick={() => void togglePin(e.id)}>{isPinned ? <><PinOff size={15} aria-hidden="true" /><span>Bỏ ghim</span></> : <><Pin size={15} aria-hidden="true" /><span>Ghim dữ liệu</span></>}</button>
                            </>
                          ) : <p role="status">Đang tải lịch cập nhật…</p>}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </div>
        {tabEntries.length > pageSize && (
          <nav className="toolbar pagination" aria-label="Phân trang kho dữ liệu">
            <button className="button secondary" disabled={safeOffset === 0 || listLoading} onClick={() => setOffset(Math.max(0, safeOffset - pageSize))}>Trước</button>
            <span>Trang {Math.floor(safeOffset / pageSize) + 1}/{Math.ceil(tabEntries.length / pageSize)}</span>
            <button className="button secondary" disabled={safeOffset + pageSize >= tabEntries.length || listLoading} onClick={() => setOffset(safeOffset + pageSize)}>Sau</button>
          </nav>
        )}
      </section>
    </div>
  );
}
