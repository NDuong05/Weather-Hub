import { useEffect, useMemo, useRef, useState } from 'react';
import { BellRing, ChevronDown, GripVertical, Pin, PinOff, Plus, RefreshCw, Tag, Trash2, X } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import { api } from '../../api';
import { useAuth } from '../../auth';
import { confirmDialog } from '../../ConfirmDialog';
import CustomSelect from '../../CustomSelect';
import DetailModal from '../../DetailModal';
import { CardListSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import CollectionDetail from './CollectionDetail';
import { MAX_HOME_PINS, MAX_LIVE_SCHEDULES, pinStorageKey, readPinnedIds, sortCollectionsByPriority, writePinnedIds } from './pins';
import { base, chartLink, collectionStatus, endpoint, message, request, title, type Entry } from './userShared';
import WeatherAlertsModal, { type AlertRule } from './WeatherAlertsModal';

type CollectionMeta = {
  collection_id: string;
  custom_name: string;
  note: string;
  tags: string[];
};

const QUICK_TAGS = ['Đồ án', 'Miền Trung', 'Miền Bắc', 'Miền Nam', 'Mùa mưa', 'Nắng nóng', 'Nghiên cứu'];
const ErrorMessage = ({ error }: { error: string }) => (error ? <p className="error" role="alert">{error}</p> : null);

export default function LibraryPage() {
  const location = useLocation();
  const { user } = useAuth();
  const pinKey = pinStorageKey(user?.id);
  const [pins, setPins] = useState<string[]>(() => readPinnedIds(pinKey));
  const [libraryTab, setLibraryTab] = useState<'recent' | 'pinned'>('recent');
  const [draft, setDraft] = useState('');
  const [search, setSearch] = useState('');
  const [activeTag, setActiveTag] = useState('');
  const [offset, setOffset] = useState(0);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [metaMap, setMetaMap] = useState<Record<string, CollectionMeta>>({});
  const [alerts, setAlerts] = useState<AlertRule[]>([]);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [alertsCollectionId, setAlertsCollectionId] = useState<string | undefined>(undefined);
  const [checkedIds, setCheckedIds] = useState<Set<string>>(() => new Set());
  const [batchDeleting, setBatchDeleting] = useState(false);

  // Meta editor modal state
  const [editingEntry, setEditingEntry] = useState<Entry | null>(null);
  const [editAlias, setEditAlias] = useState('');
  const [editNote, setEditNote] = useState('');
  const [editTags, setEditTags] = useState<string[]>([]);
  const [tagDraft, setTagDraft] = useState('');
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [dragOverId, setDragOverId] = useState<string | null>(null);
  const [disclosureFlipUp, setDisclosureFlipUp] = useState(false);
  const [savingMeta, setSavingMeta] = useState(false);

  // Detail modal state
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
  const [fillingJobs, setFillingJobs] = useState<Record<string, string>>({});
  const [detailRequested, setDetailRequested] = useState(false);
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const listVersion = useRef(0);
  const openVersion = useRef(0);
  const selectedRef = useRef<Entry | null>(null);
  const qualityRef = useRef<any>(null);
  selectedRef.current = selected;
  qualityRef.current = quality;

  const load = (silent = false) => {
    const version = ++listVersion.current;
    if (!silent) { setListLoading(true); setListError(''); }
    const p = new URLSearchParams({ search, limit: '500', offset: '0' });
    return api<{ collections: Entry[] }>(`${base}?${p}`, silent ? { passive: true } : undefined)
      .then(r => { if (version === listVersion.current) setEntries(r.collections); })
      .catch(e => { if (version === listVersion.current && !silent) setListError(message(e)); })
      .finally(() => { if (version === listVersion.current && !silent) setListLoading(false); });
  };

  const loadMeta = () => api<{ meta: Record<string, CollectionMeta> }>('/api/v1/collections-meta', { passive: true })
    .then(r => setMetaMap(r.meta || {}))
    .catch(() => {});

  const loadAlerts = () => api<{ alerts: AlertRule[] }>('/api/v1/alerts', { passive: true })
    .then(r => setAlerts(r.alerts || []))
    .catch(() => {});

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
  useEffect(() => {
    void load();
    void loadSchedules();
    void loadMeta();
    void loadAlerts();
    return () => { listVersion.current++; };
  }, [search]);

  useEffect(() => {
    const activeEntries = Object.entries(fillingJobs);
    if (activeEntries.length === 0) return;
    let cancelled = false;
    const poll = async () => {
      for (const [collectionId, jobId] of activeEntries) {
        if (cancelled) return;
        try {
          const job = await api<{ status: string; error?: string | null }>(`/api/v1/jobs/${encodeURIComponent(jobId)}`, { passive: true });
          if (cancelled) return;
          if (job.status === 'completed') {
            setFillingJobs(prev => {
              if (prev[collectionId] !== jobId) return prev;
              const next = { ...prev };
              delete next[collectionId];
              return next;
            });
            await load(true);
            if (!cancelled && selectedRef.current?.id === collectionId) {
              try {
                const fresh = await api<Entry>(endpoint(collectionId), { passive: true });
                if (!cancelled && selectedRef.current?.id === collectionId) {
                  setSelected(fresh);
                  if (qualityRef.current) {
                    const freshQuality = await api(`${endpoint(collectionId)}/quality`, { passive: true });
                    if (!cancelled && selectedRef.current?.id === collectionId) setQuality(freshQuality);
                  }
                }
              } catch { /* Ignore background detail refresh error. */ }
            }
            if (!cancelled) toast.success('Đã tải bù hoàn tất! Trạng thái dữ liệu đã được cập nhật.');
          } else if (job.status === 'failed' || job.status === 'cancelled') {
            setFillingJobs(prev => {
              if (prev[collectionId] !== jobId) return prev;
              const next = { ...prev };
              delete next[collectionId];
              return next;
            });
            await load(true);
            if (!cancelled) toast.error(job.error || 'Tác vụ tải bù không thành công.');
          }
        } catch { /* Retry on next interval. */ }
      }
    };
    const timer = window.setInterval(() => { void poll(); }, 1500);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [fillingJobs]);

  const hasActiveCollections = entries.some(e => ['queued', 'running', 'cancelling'].includes(e.status));
  useEffect(() => {
    if (!hasActiveCollections) return;
    const timer = window.setInterval(() => { void load(true); }, 2500);
    return () => window.clearInterval(timer);
  }, [hasActiveCollections, search]);

  useEffect(() => {
    if (!disclosure) return;
    const outside = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (target instanceof Element && target.closest('.custom-select-popover')) return;
      if (!disclosureRoot.current?.contains(target)) { scheduleVersion.current++; setDisclosure(null); }
    };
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

  const activeLiveIds = Object.values(schedules).filter(s => s?.enabled).map(s => String(s.collection_id));
  const activeLiveCount = activeLiveIds.length;
  const activeLiveSet = new Set(activeLiveIds);
  const activeAlertCount = alerts.filter(a => a.enabled).length;
  const alertsByCollection = useMemo(() => {
    const counts = new Map<string, number>();
    for (const rule of alerts) {
      if (rule.enabled) counts.set(rule.collection_id, (counts.get(rule.collection_id) ?? 0) + 1);
    }
    return counts;
  }, [alerts]);

  const allTags = useMemo(() => {
    const counts = new Map<string, number>();
    for (const meta of Object.values(metaMap)) {
      for (const tag of meta.tags || []) {
        counts.set(tag, (counts.get(tag) ?? 0) + 1);
      }
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'vi'));
  }, [metaMap]);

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

  const displayName = (e: Entry) => metaMap[e.id]?.custom_name || title(e);
  const tagFiltered = activeTag
    ? entries.filter(e => (metaMap[e.id]?.tags || []).includes(activeTag))
    : entries;

  const pinOrder = new Map(pins.map((id, idx) => [id, idx]));
  const pinnedEntries = sortCollectionsByPriority(
    tagFiltered.filter(e => pinOrder.has(e.id) || activeLiveSet.has(e.id)),
    pins,
    activeLiveSet,
  );
  const recentEntries = tagFiltered.filter(e => !pinOrder.has(e.id) && !activeLiveSet.has(e.id));
  const tabEntries = libraryTab === 'pinned' ? pinnedEntries : recentEntries;
  const pageSize = 8;
  const safeOffset = tabEntries.length === 0 ? 0 : Math.min(offset, Math.floor((tabEntries.length - 1) / pageSize) * pageSize);
  const visibleEntries = tabEntries.slice(safeOffset, safeOffset + pageSize);
  const selectableVisible = visibleEntries.filter(e => !['queued', 'running', 'cancelling'].includes(e.status));
  const allVisibleChecked = selectableVisible.length > 0 && selectableVisible.every(e => checkedIds.has(e.id));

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

  function closeDetail() {
    openVersion.current++;
    setDetailRequested(false);
    setOpening(false);
    setSelected(null);
    setQuality(null);
    const url = new URL(window.location.href);
    url.searchParams.delete('collection');
    url.searchParams.delete('stored_applied');
    window.history.replaceState(window.history.state, '', url);
  }

  function openMetaEditor(entry: Entry) {
    const existing = metaMap[entry.id];
    setEditingEntry(entry);
    setEditAlias(existing?.custom_name || '');
    setEditNote(existing?.note || '');
    setEditTags(existing?.tags || []);
    setTagDraft('');
  }

  function addTagToEditor(raw: string) {
    const clean = raw.trim().replace(/\s+/g, ' ').slice(0, 28);
    if (!clean) return;
    if (editTags.some(t => t.toLocaleLowerCase() === clean.toLocaleLowerCase())) {
      setTagDraft('');
      return;
    }
    if (editTags.length >= 8) {
      toast.warning('Mỗi bộ dữ liệu chỉ gắn tối đa 8 nhãn.');
      return;
    }
    setEditTags(prev => [...prev, clean]);
    setTagDraft('');
  }

  async function saveMetaEditor(event: React.FormEvent) {
    event.preventDefault();
    if (!editingEntry) return;
    setSavingMeta(true);
    try {
      const pendingTags = tagDraft.trim()
        ? [...editTags, tagDraft.trim().slice(0, 28)]
        : editTags;
      const res = await api<{ meta: CollectionMeta }>(
        `/api/v1/collections-meta/${encodeURIComponent(editingEntry.id)}`,
        request('PUT', { custom_name: editAlias, note: editNote, tags: pendingTags }),
      );
      setMetaMap(prev => {
        const next = { ...prev };
        if (res.meta.custom_name || res.meta.note || res.meta.tags.length) {
          next[editingEntry.id] = res.meta;
        } else {
          delete next[editingEntry.id];
        }
        return next;
      });
      toast.success('Đã lưu nhãn và ghi chú cho bộ dữ liệu.');
      setEditingEntry(null);
    } catch (e) {
      toast.error(message(e));
    } finally {
      setSavingMeta(false);
    }
  }

  async function runBatchDelete() {
    const ids = [...checkedIds];
    if (!ids.length) return;
    if (!(await confirmDialog({
      title: `Xóa ${ids.length} bộ dữ liệu đã chọn`,
      message: `Xóa vĩnh viễn ${ids.length} bộ dữ liệu cùng lịch tự động và cảnh báo liên quan? Thao tác không thể hoàn tác.`,
      confirmLabel: `Xóa ${ids.length} bộ`,
      tone: 'danger',
    }))) return;
    setBatchDeleting(true);
    try {
      const res = await api<{ deleted: string[]; deleted_count: number }>(
        '/api/v1/collections/batch-delete',
        request('POST', { collection_ids: ids }),
      );
      const removed = new Set(res.deleted || []);
      setPins(current => writePinnedIds(pinKey, current.filter(id => !removed.has(id))));
      setCheckedIds(new Set());
      toast.success(`Đã xóa ${res.deleted_count} bộ dữ liệu.`);
      await Promise.all([load(), loadSchedules(), loadMeta(), loadAlerts()]);
    } catch (e) {
      toast.error(message(e));
    } finally {
      setBatchDeleting(false);
    }
  }

  async function action(fn: () => Promise<any>) { setError(''); try { await fn(); } catch (e) { toast.error(message(e)); } }

  return (
    <div className="library-page">
      <section aria-label="Danh sách bộ dữ liệu">
        <div className="library-top-bar">
          <form className="library-search" onSubmit={e => { e.preventDefault(); setOffset(0); if (draft === search) { void load(); void loadSchedules(); } else { setSearch(draft); } }}>
            <label className="field">Tìm bộ dữ liệu đã lưu<input value={draft} onChange={e => setDraft(e.target.value)} placeholder="Ví dụ: Hà Nội, nhiệt độ, 2025-01"/></label>
            <button className="button secondary">Tìm dữ liệu</button>
          </form>
          <button
            type="button"
            className="button secondary library-alerts-btn"
            onClick={() => { setAlertsCollectionId(undefined); setAlertsOpen(true); }}
          >
            <BellRing size={15} aria-hidden="true" />
            <span>Cảnh báo thời tiết</span>
            {activeAlertCount > 0 && <span className="badge">{activeAlertCount}</span>}
          </button>
        </div>

        <div className="library-tabs-bar">
          <div className="segmented library-tabs" role="tablist" aria-label="Phân loại kho dữ liệu">
            <button type="button" role="tab" aria-selected={libraryTab === 'recent'} aria-pressed={libraryTab === 'recent'} onClick={() => { setLibraryTab('recent'); setOffset(0); setDisclosure(null); }}>Dữ liệu vừa thu thập ({recentEntries.length})</button>
            <button type="button" role="tab" aria-selected={libraryTab === 'pinned'} aria-pressed={libraryTab === 'pinned'} onClick={() => { setLibraryTab('pinned'); setOffset(0); setDisclosure(null); }}>Dữ liệu đã ghim ({pinnedEntries.length})</button>
          </div>
          <div className="toolbar">
            {selectableVisible.length > 0 && (
              <label className="check-option library-select-all">
                <input
                  type="checkbox"
                  checked={allVisibleChecked}
                  onChange={e => {
                    setCheckedIds(prev => {
                      const next = new Set(prev);
                      for (const item of selectableVisible) {
                        if (e.target.checked) next.add(item.id);
                        else next.delete(item.id);
                      }
                      return next;
                    });
                  }}
                />
                <span>Chọn trang này</span>
              </label>
            )}
            <span className="muted library-tab-hint">Tự động cập nhật: <strong>{activeLiveCount}/{MAX_LIVE_SCHEDULES}</strong>{libraryTab === 'pinned' ? ` · Kéo thả để xếp hạng (${MAX_HOME_PINS} bộ đầu hiện trên Trang chủ)` : ''}</span>
          </div>
        </div>

        {allTags.length > 0 && (
          <div className="library-tag-filter" aria-label="Lọc theo nhãn">
            <button
              type="button"
              className={`tag-filter-pill${!activeTag ? ' active' : ''}`}
              onClick={() => { setActiveTag(''); setOffset(0); }}
            >
              Tất cả nhãn
            </button>
            {allTags.map(([tag, count]) => (
              <button
                key={tag}
                type="button"
                className={`tag-filter-pill${activeTag === tag ? ' active' : ''}`}
                onClick={() => { setActiveTag(activeTag === tag ? '' : tag); setOffset(0); }}
              >
                <Tag size={12} aria-hidden="true" />
                <span>{tag}</span>
                <span className="tag-filter-count">{count}</span>
              </button>
            ))}
          </div>
        )}

        {checkedIds.size > 0 && (
          <div className="library-batch-bar" role="region" aria-label="Thao tác hàng loạt">
            <span>Đã chọn <strong>{checkedIds.size}</strong> bộ dữ liệu</span>
            <div className="toolbar">
              <button type="button" className="button secondary" disabled={batchDeleting} onClick={() => setCheckedIds(new Set())}>Bỏ chọn</button>
              <button type="button" className="button danger-solid" disabled={batchDeleting} onClick={() => void runBatchDelete()}>
                <Trash2 size={14} aria-hidden="true" />
                <span>{batchDeleting ? 'Đang xóa…' : `Xóa ${checkedIds.size} bộ`}</span>
              </button>
            </div>
          </div>
        )}

        {search && <p className="muted">Kết quả cho “{search}”{draft !== search && ' · Chưa áp dụng từ khóa mới'}</p>}
        <ErrorMessage error={listError}/><ErrorMessage error={error}/>
        {listLoading && <CardListSkeleton count={3} label="Đang tải danh sách bộ dữ liệu…" />}
        {!listLoading && !visibleEntries.length && !listError && <p className="empty">{activeTag ? `Không có bộ dữ liệu nào gắn nhãn “${activeTag}”.` : libraryTab === 'pinned' ? 'Chưa có bộ dữ liệu nào được ghim.' : 'Không có bộ dữ liệu chưa ghim nào.'}</p>}
        <div className="library-cards">
          {visibleEntries.map((e, itemIndex) => {
            const live = schedules[e.id];
            const meta = metaMap[e.id];
            const alertCount = alertsByCollection.get(e.id) ?? 0;
            const isPinned = pinOrder.has(e.id);
            const isRunning = ['queued', 'running', 'cancelling'].includes(e.status);
            const isChecked = checkedIds.has(e.id);
            const canEnableLive = !!live?.enabled || activeLiveCount < MAX_LIVE_SCHEDULES;
            const count = e.summary?.available_count, expected = e.summary?.expected_count;
            const format = (value: unknown, time = false) => typeof value === 'string' && Number.isFinite(Date.parse(value)) ? new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', year: 'numeric', ...(time ? { hour: '2-digit', minute: '2-digit', hour12: false } : {}) }).format(new Date(value)) : '—';
            const canDrag = libraryTab === 'pinned' && !isRunning;
            const handleDropOnCard = async (draggedId: string, targetId: string) => {
              if (!draggedId || draggedId === targetId) return;
              const orderedIds = pinnedEntries.map(item => item.id);
              const fromIdx = orderedIds.indexOf(draggedId);
              const toIdx = orderedIds.indexOf(targetId);
              if (fromIdx < 0 || toIdx < 0 || fromIdx === toIdx) return;
              const reordered = [...orderedIds];
              reordered.splice(fromIdx, 1);
              reordered.splice(toIdx, 0, draggedId);
              const remainingPins = pins.filter(id => !reordered.includes(id));
              setPins(writePinnedIds(pinKey, [...reordered, ...remainingPins]));

              const draggedEntry = pinnedEntries.find(item => item.id === draggedId);
              const draggedIsLive = Boolean(schedules[draggedId]?.enabled);
              const placedAboveLive = reordered.slice(toIdx + 1).some(id => Boolean(schedules[id]?.enabled));
              if (!draggedIsLive && placedAboveLive && draggedEntry?.metadata.source === 'open_meteo') {
                if (activeLiveCount >= MAX_LIVE_SCHEDULES) {
                  toast.warning(`Đã xếp hạng nhưng đạt tối đa ${MAX_LIVE_SCHEDULES} bộ tự động cập nhật — hãy tắt bớt 1 bộ nếu muốn bật tự động.`);
                  return;
                }
                await action(async () => {
                  setRefreshingId(draggedId);
                  try {
                    await api(`${endpoint(draggedId)}/live`, request('PUT', { enabled: true, interval_hours: 1 }));
                    const res = await api<any>(`${endpoint(draggedId)}/refresh`, request('POST'));
                    toast.success(
                      res?.status === 'up_to_date'
                        ? 'Đã xếp hạng, bật tự động cập nhật (1 giờ) và dữ liệu đã mới nhất.'
                        : `Đã xếp hạng, bật tự động cập nhật (1 giờ) và tải thêm ${res?.added_hours ?? 0} giờ dữ liệu đến hiện tại.`,
                    );
                    await Promise.all([load(), loadSchedules(), loadAlerts()]);
                  } finally {
                    setRefreshingId(null);
                  }
                });
              } else {
                toast.success('Đã cập nhật thứ tự xếp hạng dữ liệu đã ghim.');
              }
            };
            return (
              <article
                className={`library-card${isChecked ? ' is-selected' : ''}${disclosure === e.id ? ' disclosure-open' : ''}${canDrag ? ' is-draggable' : ''}${draggingId === e.id ? ' is-dragging' : ''}${dragOverId === e.id && draggingId !== e.id ? ' is-drag-over' : ''}`}
                key={e.id}
                draggable={canDrag}
                onDragStart={event => {
                  if (!canDrag) return;
                  setDraggingId(e.id);
                  event.dataTransfer.effectAllowed = 'move';
                  event.dataTransfer.setData('text/plain', e.id);
                }}
                onDragOver={event => {
                  if (!canDrag || !draggingId || draggingId === e.id) return;
                  event.preventDefault();
                  event.dataTransfer.dropEffect = 'move';
                  if (dragOverId !== e.id) setDragOverId(e.id);
                }}
                onDragLeave={() => {
                  if (dragOverId === e.id) setDragOverId(null);
                }}
                onDrop={event => {
                  if (!canDrag) return;
                  event.preventDefault();
                  const sourceId = draggingId || event.dataTransfer.getData('text/plain');
                  setDraggingId(null);
                  setDragOverId(null);
                  if (sourceId) void handleDropOnCard(sourceId, e.id);
                }}
                onDragEnd={() => {
                  setDraggingId(null);
                  setDragOverId(null);
                }}
              >
                <div className="library-card-heading">
                  <div className="library-card-title-row">
                    {canDrag && (
                      <span className="library-drag-handle" title="Kéo thả để thay đổi thứ tự xếp hạng" aria-hidden="true">
                        <GripVertical size={16} />
                      </span>
                    )}
                    {libraryTab === 'pinned' && (
                      <span className="library-rank-badge" aria-label={`Hạng ${safeOffset + itemIndex + 1}`}>#{safeOffset + itemIndex + 1}</span>
                    )}
                    <input
                      type="checkbox"
                      aria-label={`Chọn ${displayName(e)}`}
                      disabled={isRunning}
                      checked={isChecked}
                      onChange={event => {
                        setCheckedIds(prev => {
                          const next = new Set(prev);
                          if (event.target.checked) next.add(e.id);
                          else next.delete(e.id);
                          return next;
                        });
                      }}
                    />
                    <div>
                      <h2>{displayName(e)}</h2>
                      {meta?.custom_name && <small className="muted">{title(e)}</small>}
                    </div>
                  </div>
                  <div className="library-badges">
                    {isPinned && <span className="badge">Đã ghim</span>}
                    {live?.enabled && <span className="status-badge info">{live.backed_off ? 'Tự giãn' : 'Tự động'} · {live.effective_interval_hours} giờ</span>}
                    {alertCount > 0 && <span className="status-badge warning">{alertCount} cảnh báo</span>}
                    {fillingJobs[e.id] ? (
                      <span className="status-badge info">Đang tải bù…</span>
                    ) : isRunning ? (
                      <span className="status-badge info">{collectionStatus(e.status)}</span>
                    ) : ['failed', 'cancelled', 'interrupted'].includes(e.status) ? (
                      <span className="status-badge danger">{collectionStatus(e.status)}</span>
                    ) : typeof count === 'number' && typeof expected === 'number' && expected > 0 ? (
                      <span className={`status-badge ${e.status === 'complete' || count >= expected ? 'success' : 'warning'}`}>
                        {e.status === 'complete' || count >= expected ? 'Đủ dữ liệu' : 'Thiếu dữ liệu'}
                      </span>
                    ) : null}
                  </div>
                </div>
                {Boolean(meta?.tags?.length || meta?.note) && (
                  <div className="library-meta-extra">
                    {meta?.tags?.length ? (
                      <div className="library-card-tags">
                        {meta.tags.map(tag => (
                          <button
                            key={tag}
                            type="button"
                            className="library-tag-chip"
                            onClick={() => { setActiveTag(activeTag === tag ? '' : tag); setOffset(0); }}
                          >
                            <Tag size={11} aria-hidden="true" />
                            <span>{tag}</span>
                          </button>
                        ))}
                      </div>
                    ) : null}
                    {meta?.note && <p className="muted library-card-note">{meta.note}</p>}
                  </div>
                )}
                <p className="muted library-meta">
                  {format(e.metadata.requested_start)} → {format(e.metadata.requested_end)}{typeof count === 'number' && typeof expected === 'number' ? ` · Đã lưu ${count}/${expected} giá trị chính` : ''}<br/>
                  {e.created_at && <>Thu thập lúc: {format(e.created_at, true)}</>}
                </p>
                <div className="library-actions">
                  <button className="button" onClick={() => void open(e.id, true)}>Xem dữ liệu</button>
                  {e.grids?.length ? <a className="button secondary" href={chartLink(e.id)}>Vẽ biểu đồ</a> : <button className="button secondary" disabled>Vẽ biểu đồ</button>}
                  <button className="button secondary" type="button" onClick={() => openMetaEditor(e)}>
                    <Tag size={14} aria-hidden="true" /><span>Nhãn</span>
                  </button>
                  <button className="button secondary" type="button" onClick={() => { setAlertsCollectionId(e.id); setAlertsOpen(true); }}>
                    <BellRing size={14} aria-hidden="true" /><span>Cảnh báo{alertCount > 0 ? ` (${alertCount})` : ''}</span>
                  </button>
                  {e.metadata.source !== 'open_meteo' && (
                    <button className="button secondary" aria-pressed={isPinned} onClick={() => void togglePin(e.id)}>
                      {isPinned ? <><PinOff size={15} aria-hidden="true" /><span>Bỏ ghim</span></> : <><Pin size={15} aria-hidden="true" /><span>Ghim</span></>}
                    </button>
                  )}
                  {e.metadata.source === 'open_meteo' && (
                    <div className="library-update" ref={disclosure === e.id ? disclosureRoot : undefined}>
                      <button className="button secondary library-update-trigger" aria-expanded={disclosure === e.id} aria-controls={`live-${e.id}`} onClick={event => { const version = ++scheduleVersion.current; if (disclosure === e.id) { setDisclosure(null); return; } const rect = event.currentTarget.getBoundingClientRect(); setDisclosureFlipUp(window.innerHeight - rect.bottom < 320 && rect.top > 240); setDisclosure(e.id); setSchedule(null); setError(''); api<any>(`${endpoint(e.id)}/live`).then(value => { if (version === scheduleVersion.current) { setSchedule(value); setIntervalHours(value.requested_interval_hours); } }).catch(err => { if (version === scheduleVersion.current) setError(message(err)); }); }}>
                        <span>Cập nhật</span><ChevronDown size={16} className="disclosure-chevron" aria-hidden="true" />
                      </button>
                      {disclosure === e.id && (
                        <div className={`library-disclosure${disclosureFlipUp ? ' flip-up' : ''}`} id={`live-${e.id}`}>
                          {schedule ? (
                            <>
                              <div className="library-toggle-row">
                                <label className="library-toggle" title={!canEnableLive ? `Đã đạt giới hạn ${MAX_LIVE_SCHEDULES}/${MAX_LIVE_SCHEDULES} bộ tự động cập nhật` : undefined}><input type="checkbox" checked={!!schedule.enabled} disabled={!canEnableLive} onChange={event => void toggleLive(e.id, event.target.checked)}/><span>Tự động cập nhật</span></label>
                                <span className={`status-badge ${schedule.enabled ? 'success' : 'muted'}`}>{schedule.enabled ? 'Đang bật' : 'Đang tắt'}</span>
                              </div>
                              <p className="muted library-disclosure-hint">Đang bật {activeLiveCount}/{MAX_LIVE_SCHEDULES} · Bật tự động sẽ tự ghim bộ này.</p>
                              <label className="field">Chu kỳ cập nhật<CustomSelect ariaLabel="Chu kỳ cập nhật" value={String(interval)} options={[1, 3, 6, 24].map(n => ({ value: String(n), label: `${n} giờ` }))} onChange={raw => { const value = Number(raw); setIntervalHours(value); void action(async () => { const result = await api<any>(`${endpoint(e.id)}/live`, request('PUT', { enabled: !!schedule.enabled, interval_hours: value })); if (disclosure === e.id) setSchedule(result); toast.success(`Đã đổi chu kỳ cập nhật thành ${value} giờ.`); await loadSchedules(); }); }} /></label>
                              <button className="button" disabled={refreshingId === e.id} onClick={() => void action(async () => { setRefreshingId(e.id); try { const res = await api<any>(`${endpoint(e.id)}/refresh`, request('POST')); toast.success(res?.status === 'up_to_date' ? 'Dữ liệu đã ở trạng thái mới nhất.' : `Đã cập nhật thêm ${res?.added_hours ?? 0} giờ dữ liệu.`); await Promise.all([load(), loadSchedules(), loadAlerts()]); } finally { setRefreshingId(null); } })}><RefreshCw size={15} className={refreshingId === e.id ? 'spin-icon' : undefined} aria-hidden="true" /><span>{refreshingId === e.id ? 'Đang cập nhật…' : 'Cập nhật ngay'}</span></button>
                              <div className="library-disclosure-divider" role="separator" />
                              <button className="button secondary library-pin-button" aria-pressed={isPinned} onClick={() => void togglePin(e.id)}>{isPinned ? <><PinOff size={15} aria-hidden="true" /><span>Bỏ ghim</span></> : <><Pin size={15} aria-hidden="true" /><span>Ghim dữ liệu</span></>}</button>
                            </>
                          ) : <p role="status">Đang tải lịch cập nhật…</p>}
                        </div>
                      )}
                    </div>
                  )}
                  <button className="button danger library-delete-btn" disabled={isRunning} onClick={async () => { if (await confirmDialog({ title: 'Xóa bộ dữ liệu', message: 'Xóa vĩnh viễn bộ dữ liệu này? Thao tác không thể hoàn tác.', confirmLabel: 'Xóa bộ dữ liệu', tone: 'danger' })) void action(async () => { await api(endpoint(e.id), request('DELETE')); setPins(current => current.includes(e.id) ? writePinnedIds(pinKey, current.filter(item => item !== e.id)) : current); setCheckedIds(prev => { const next = new Set(prev); next.delete(e.id); return next; }); if (selected?.id === e.id) closeDetail(); toast.success('Đã xóa bộ dữ liệu.'); await Promise.all([load(), loadSchedules(), loadMeta(), loadAlerts()]); }); }}>Xóa</button>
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

      <DetailModal
        open={detailRequested}
        onClose={closeDetail}
        size="xl"
        ariaLabel={selected ? `Chi tiết bộ dữ liệu ${displayName(selected)}` : 'Chi tiết bộ dữ liệu'}
        closeLabel="Đóng chi tiết bộ dữ liệu"
        header={(
          <div>
            <h2>{selected ? displayName(selected) : 'Chi tiết bộ dữ liệu'}</h2>
            {selected && <p className="muted">Xem bảng dữ liệu gốc, lọc theo biến / thời gian và xuất CSV hoặc Excel.</p>}
          </div>
        )}
      >
        <CollectionDetail
          embedded
          selected={selected}
          opening={opening}
          error={error}
          quality={quality}
          detailHeading={detailHeading}
          onBack={closeDetail}
          onQualityChange={setQuality}
          onAction={action}
          fillingGapActive={Boolean(selected && fillingJobs[selected.id])}
          onFillGapsStarted={(collectionId, jobId) => setFillingJobs(prev => ({ ...prev, [collectionId]: jobId }))}
        />
      </DetailModal>

      <DetailModal
        open={Boolean(editingEntry)}
        onClose={() => { if (!savingMeta) setEditingEntry(null); }}
        disabledClose={savingMeta}
        size="md"
        ariaLabel="Chỉnh sửa nhãn và ghi chú bộ dữ liệu"
        closeLabel="Đóng chỉnh sửa nhãn"
        header={editingEntry && (
          <div>
            <h2>Nhãn &amp; ghi chú bộ dữ liệu</h2>
            <p className="muted">{title(editingEntry)}</p>
          </div>
        )}
      >
        {editingEntry && (
          <form className="stack" onSubmit={saveMetaEditor}>
            <label className="field">
              Tên gợi nhớ (tùy chọn)
              <input
                value={editAlias}
                maxLength={120}
                placeholder="Ví dụ: Trạm Đà Nẵng — Đồ án học kỳ 1"
                onChange={e => setEditAlias(e.target.value)}
                autoFocus
              />
            </label>
            <div className="field">
              <span>Nhãn phân loại ({editTags.length}/8)</span>
              <div className="tag-editor-input-row">
                <input
                  value={tagDraft}
                  maxLength={28}
                  placeholder="Nhập nhãn rồi nhấn Thêm…"
                  onChange={e => setTagDraft(e.target.value)}
                  onKeyDown={e => {
                    if (e.key === 'Enter' && tagDraft.trim()) {
                      e.preventDefault();
                      addTagToEditor(tagDraft);
                    }
                  }}
                />
                <button type="button" className="button secondary" onClick={() => addTagToEditor(tagDraft)}>
                  <Plus size={14} aria-hidden="true" /><span>Thêm</span>
                </button>
              </div>
              {editTags.length > 0 && (
                <div className="recipient-chips">
                  {editTags.map(tag => (
                    <span className="recipient-chip" key={tag}>
                      <span>{tag}</span>
                      <button type="button" aria-label={`Bỏ nhãn ${tag}`} onClick={() => setEditTags(prev => prev.filter(item => item !== tag))}>
                        <X size={12} aria-hidden="true" />
                      </button>
                    </span>
                  ))}
                </div>
              )}
              <div className="collect-map-presets">
                {QUICK_TAGS.filter(t => !editTags.includes(t)).map(tag => (
                  <button key={tag} type="button" className="map-preset-chip" onClick={() => addTagToEditor(tag)}>
                    <Plus size={11} aria-hidden="true" /><span>{tag}</span>
                  </button>
                ))}
              </div>
            </div>
            <label className="field">
              Ghi chú
              <textarea
                value={editNote}
                maxLength={500}
                placeholder="Ghi chú nguồn, mục đích sử dụng hoặc nhận xét nhanh…"
                onChange={e => setEditNote(e.target.value)}
              />
            </label>
            <div className="form-modal-actions">
              <button type="button" className="button secondary" disabled={savingMeta} onClick={() => setEditingEntry(null)}>Hủy</button>
              <button type="submit" className="button" disabled={savingMeta}>{savingMeta ? 'Đang lưu…' : 'Lưu thay đổi'}</button>
            </div>
          </form>
        )}
      </DetailModal>

      <WeatherAlertsModal
        open={alertsOpen}
        onClose={() => setAlertsOpen(false)}
        entries={entries}
        alerts={alerts}
        initialCollectionId={alertsCollectionId}
        onReload={loadAlerts}
      />
    </div>
  );
}
