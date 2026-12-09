import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertCircle, Check, CheckCircle2, Clock, List, Loader2, MapPin, Sparkles, X, XCircle } from 'lucide-react';
import { api } from '../../api';
import CustomSelect from '../../CustomSelect';
import DetailModal from '../../DetailModal';
import { CardListSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import CollectionDetail from './CollectionDetail';
import WeatherMap from './WeatherMap';
import { collectionStatus, endpoint, jobTitle, message, request, statusTone, title, type Entry } from './userShared';

const ErrorMessage = ({ error }: { error: string }) => (error ? <p className="error" role="alert">{error}</p> : null);
const ACTIVE_JOB_STATUSES = ['queued', 'running', 'cancelling'] as const;
const JOB_STAGES = [
  { key: 'init', label: 'Khởi tạo tác vụ' },
  { key: 'fetch', label: 'Tải dữ liệu Open-Meteo' },
  { key: 'save', label: 'Lưu & kiểm định' },
] as const;

const QUICK_MAP_LOCATIONS = [
  { label: 'Hà Nội, Việt Nam', latitude: 21.0285, longitude: 105.8542 },
  { label: 'Đà Nẵng, Việt Nam', latitude: 16.0544, longitude: 108.2022 },
  { label: 'TP. Hồ Chí Minh, Việt Nam', latitude: 10.8231, longitude: 106.6297 },
  { label: 'Cần Thơ, Việt Nam', latitude: 10.0452, longitude: 105.7469 },
  { label: 'Hoàng Sa, Đà Nẵng, Việt Nam', latitude: 16.53, longitude: 111.61 },
  { label: 'Trường Sa, Khánh Hòa, Việt Nam', latitude: 8.644, longitude: 111.919 },
] as const;

function isJobActive(status: string) {
  return (ACTIVE_JOB_STATUSES as readonly string[]).includes(status);
}

function formatElapsed(seconds: number) {
  const safe = Math.max(0, Math.floor(seconds));
  if (safe < 60) return `${safe} giây`;
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}p ${String(secs).padStart(2, '0')}s`;
}

function JobStatusIcon({ status }: { status: string }) {
  if (isJobActive(status)) return <Loader2 size={13} className="spin" aria-hidden="true" />;
  if (status === 'completed') return <CheckCircle2 size={13} aria-hidden="true" />;
  if (status === 'failed') return <AlertCircle size={13} aria-hidden="true" />;
  if (status === 'cancelled' || status === 'interrupted') return <XCircle size={13} aria-hidden="true" />;
  return <Clock size={13} aria-hidden="true" />;
}

function ActiveJobTracker({ job }: { job: any }) {
  const backendPct = Math.max(0, Math.min(100, Number(job.progress ?? 0)));
  const createdMs = Date.parse(job.created_at || '');
  const startedAtRef = useRef<number>(Number.isFinite(createdMs) ? Math.min(createdMs, Date.now()) : Date.now());
  const [displayPct, setDisplayPct] = useState<number>(() => Math.max(backendPct, job.status === 'queued' ? 6 : 16));
  const [elapsedSec, setElapsedSec] = useState<number>(() => Math.max(0, Math.floor((Date.now() - startedAtRef.current) / 1000)));

  useEffect(() => {
    const softCeiling = job.status === 'queued'
      ? 16
      : job.status === 'cancelling'
        ? Math.max(backendPct, 10)
        : backendPct < 25
          ? 24
          : backendPct < 70
            ? 68
            : 95;

    const timer = window.setInterval(() => {
      setDisplayPct(prev => {
        if (prev < backendPct) {
          const step = Math.max(1.5, (backendPct - prev) * 0.38);
          return Math.min(backendPct, prev + step);
        }
        if (job.status === 'cancelling' || prev >= softCeiling) return prev;
        const creep = Math.max(0.16, (softCeiling - prev) * 0.045);
        return Math.min(softCeiling, prev + creep);
      });
      setElapsedSec(Math.max(0, Math.floor((Date.now() - startedAtRef.current) / 1000)));
    }, 120);
    return () => window.clearInterval(timer);
  }, [backendPct, job.status]);

  const roundedPct = Math.round(displayPct);
  const stageIndex = job.status === 'queued' || roundedPct < 20 ? 0 : roundedPct < 72 ? 1 : 2;
  const stageMessage = job.status === 'cancelling'
    ? 'Đang gửi tín hiệu dừng tác vụ…'
    : stageIndex === 0
      ? 'Đang khởi tạo yêu cầu và hàng đợi…'
      : stageIndex === 1
        ? 'Đang kết nối và tải chuỗi khí hậu từ Open-Meteo…'
        : 'Đang lưu dữ liệu và kiểm định chất lượng…';

  return (
    <div className="job-live-box">
      <div className="job-live-meta">
        <span className="job-live-stage">
          <span className="job-live-dot" aria-hidden="true" />
          <span>{stageMessage}</span>
        </span>
        <span className="job-live-numbers">
          <strong className="job-pct">{roundedPct}%</strong>
          <span className="muted">· {formatElapsed(elapsedSec)}</span>
        </span>
      </div>

      <div
        className="job-progress-track job-progress-active"
        role="progressbar"
        aria-label="Tiến độ thu thập dữ liệu"
        aria-valuenow={roundedPct}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <span className="job-progress-fill" style={{ width: `${Math.max(roundedPct, 6)}%` }} />
      </div>

      {job.status !== 'cancelling' && (
        <ol className="job-steps" aria-label="Các bước thực hiện">
          {JOB_STAGES.map((stage, idx) => {
            const state = idx < stageIndex ? 'done' : idx === stageIndex ? 'active' : 'pending';
            return (
              <li key={stage.key} className={`job-step ${state}`}>
                <span className="job-step-icon" aria-hidden="true">
                  {state === 'done'
                    ? <Check size={11} />
                    : state === 'active'
                      ? <Loader2 size={11} className="spin" />
                      : <span className="job-step-dot" />}
                </span>
                <span>{stage.label}</span>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

export default function CollectPage() {
  const today = new Date(Date.now() + 7 * 3600000).toISOString().slice(0, 10);
  const [form, setForm] = useState({ start: today, end: today, latitude: '10.8231', longitude: '106.6297' });
  const [locationMode, setLocationMode] = useState('Tìm theo tên');
  const [period, setPeriod] = useState('Hôm nay');
  const [sourceVariables, setSourceVariables] = useState<{ variable: string; label: string; unit?: string }[]>([]);
  const [variablesModalOpen, setVariablesModalOpen] = useState(false);
  const [variableFilter, setVariableFilter] = useState('');
  const [jobs, setJobs] = useState<any[]>([]);
  const [historyPage, setHistoryPage] = useState(0);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobsError, setJobsError] = useState('');
  const [catalogError, setCatalogError] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [cancellingIds, setCancellingIds] = useState<Set<string>>(() => new Set());
  const [justCompletedIds, setJustCompletedIds] = useState<Set<string>>(() => new Set());
  const [placeQuery, setPlaceQuery] = useState('');
  const [places, setPlaces] = useState<any[]>([]);
  const [place, setPlace] = useState<any>(null);
  const [placeError, setPlaceError] = useState('');
  const [placeFallbackNote, setPlaceFallbackNote] = useState('');
  const [searching, setSearching] = useState(false);
  const [searched, setSearched] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [selectedEntry, setSelectedEntry] = useState<Entry | null>(null);
  const [openingDetail, setOpeningDetail] = useState(false);
  const [detailError, setDetailError] = useState('');
  const [quality, setQuality] = useState<any>(null);
  const [fillingJobs, setFillingJobs] = useState<Record<string, string>>({});
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const selectedEntryRef = useRef<Entry | null>(null);
  const qualityRef = useRef<any>(null);
  selectedEntryRef.current = selectedEntry;
  qualityRef.current = quality;

  async function openCollectionDetail(collectionId: string) {
    setDetailOpen(true);
    setOpeningDetail(true);
    setDetailError('');
    setQuality(null);
    setSelectedEntry(null);
    try {
      const entry = await api<Entry>(endpoint(collectionId));
      setSelectedEntry(entry);
    } catch (err) {
      setDetailError(message(err));
    } finally {
      setOpeningDetail(false);
    }
  }

  function closeCollectionDetail() {
    setDetailOpen(false);
    setSelectedEntry(null);
    setQuality(null);
    setDetailError('');
  }

  async function runDetailAction(fn: () => Promise<void>) {
    try {
      await fn();
    } catch (err) {
      toast.error(message(err));
    }
  }
  const searchVersion = useRef(0);
  const jobsVersion = useRef(0);
  const jobsSectionRef = useRef<HTMLElement>(null);
  const prevJobStatuses = useRef<Map<string, string>>(new Map());
  const completionTimers = useRef<number[]>([]);

  useEffect(() => {
    api<{ variables: { variable: string; label: string; unit?: string }[] }>('/api/v1/sources/open_meteo/variables', { passive: true })
      .then(r => setSourceVariables(r.variables))
      .catch(e => setCatalogError(message(e)));
  }, []);

  useEffect(() => {
    if (!variablesModalOpen) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setVariablesModalOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [variablesModalOpen]);

  useEffect(() => () => {
    for (const timer of completionTimers.current) window.clearTimeout(timer);
    completionTimers.current = [];
  }, []);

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
            await load();
            if (!cancelled && selectedEntryRef.current?.id === collectionId) {
              try {
                const fresh = await api<Entry>(endpoint(collectionId), { passive: true });
                if (!cancelled && selectedEntryRef.current?.id === collectionId) {
                  setSelectedEntry(fresh);
                  if (qualityRef.current) {
                    const freshQuality = await api(`${endpoint(collectionId)}/quality`, { passive: true });
                    if (!cancelled && selectedEntryRef.current?.id === collectionId) setQuality(freshQuality);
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
            await load();
            if (!cancelled) toast.error(job.error || 'Tác vụ tải bù không thành công.');
          }
        } catch { /* Retry on next interval. */ }
      }
    };
    const timer = window.setInterval(() => { void poll(); }, 1500);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [fillingJobs]);

  async function findPlaces(e: React.FormEvent) {
    e.preventDefault();
    const query = placeQuery.trim();
    if (query.length < 2 || searching) return;
    const version = ++searchVersion.current;
    setSearching(true); setPlaceError(''); setSearched(false); setPlaces([]);
    setPlaceFallbackNote('');
    try {
      let result = await api<{ places: any[] }>(`/api/v1/places?${new URLSearchParams({ query })}`);
      let fallbackUsed = '';
      if (version === searchVersion.current && !result.places.length) {
        const parts = query.split(/[,|-]+/).map(s => s.trim()).filter(s => s.length >= 2);
        const candidates: string[] = [];
        for (let i = parts.length - 1; i >= 0; i--) {
          const cleaned = parts[i].replace(/^(?:tỉnh|thành phố|tp\.?|huyện|quận|thị xã|xã|phường|thị trấn)\s+/i, '').trim();
          if (cleaned.length >= 2 && cleaned.toLowerCase() !== query.toLowerCase() && !candidates.includes(cleaned)) {
            candidates.push(cleaned);
          }
        }
        for (const candidate of candidates) {
          const retry = await api<{ places: any[] }>(`/api/v1/places?${new URLSearchParams({ query: candidate })}`);
          if (version !== searchVersion.current) return;
          if (retry.places.length) {
            result = retry;
            fallbackUsed = candidate;
            break;
          }
        }
      }
      if (version === searchVersion.current) {
        setPlaces(result.places);
        setSearched(true);
        if (fallbackUsed) {
          setPlaceFallbackNote(`Không tìm thấy chính xác “${query}” — đang gợi ý địa điểm gần nhất theo “${fallbackUsed}”.`);
        }
        const first = result.places[0];
        if (first) {
          setPlace(first);
          setForm(f => ({ ...f, latitude: String(first.latitude), longitude: String(first.longitude) }));
        } else {
          setPlace(null);
        }
      }
    } catch (e) {
      if (version === searchVersion.current) setPlaceError(message(e));
    } finally {
      if (version === searchVersion.current) setSearching(false);
    }
  }

  const markJustCompleted = (jobId: string) => {
    setJustCompletedIds(prev => new Set(prev).add(jobId));
    const timer = window.setTimeout(() => {
      setJustCompletedIds(prev => {
        if (!prev.has(jobId)) return prev;
        const next = new Set(prev);
        next.delete(jobId);
        return next;
      });
    }, 5000);
    completionTimers.current.push(timer);
  };

  const load = () => {
    const version = ++jobsVersion.current;
    return api<{ jobs: any[] }>('/api/v1/jobs?limit=100', { passive: true })
      .then(r => {
        if (version !== jobsVersion.current) return;
        const prev = prevJobStatuses.current;
        if (prev.size > 0) {
          for (const job of r.jobs) {
            const before = prev.get(job.job_id);
            if (before && isJobActive(before)) {
              if (job.status === 'completed') {
                markJustCompleted(job.job_id);
                toast.success(`Đã hoàn tất thu thập: ${jobTitle(job)}.`);
              } else if (job.status === 'failed') {
                toast.error(job.error || `Thu thập thất bại: ${jobTitle(job)}.`);
              }
            }
          }
        }
        prevJobStatuses.current = new Map(r.jobs.map((job: any) => [job.job_id, job.status]));
        setJobs(r.jobs);
        setJobsError('');
      })
      .catch(e => { if (version === jobsVersion.current) setJobsError(message(e)); })
      .finally(() => { if (version === jobsVersion.current) setJobsLoading(false); });
  };

  useEffect(() => { void load(); return () => { jobsVersion.current++; searchVersion.current++; }; }, []);
  const activeCount = jobs.filter(job => isJobActive(job.status)).length;
  useEffect(() => {
    if (activeCount === 0) return;
    const timer = window.setInterval(load, 750);
    return () => window.clearInterval(timer);
  }, [activeCount]);

  const change = (key: string, value: string) => {
    if (key === 'latitude' || key === 'longitude') setPlace(null);
    setForm(f => ({ ...f, [key]: value }));
  };

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setError(''); setBusy(true);
    try {
      if (form.start > form.end) throw new Error('Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.');
      const latestHour = new Date(Date.now() + 7 * 3600000).toISOString().slice(0, 13);
      const start = `${form.start}T00:00:00+07:00`, end = form.end === today ? `${latestHour}:00:00+07:00` : `${form.end}T23:00:00+07:00`;
      if (form.end > today) throw new Error('Không thể thu thập khoảng thời gian trong tương lai.');
      if (locationMode === 'Tìm theo tên' && !place) throw new Error('Tìm và chọn địa điểm trước khi thu thập.');
      const lat = Number(form.latitude);
      const lon = Number(form.longitude);
      if (!Number.isFinite(lat) || lat < -90 || lat > 90) throw new Error('Vĩ độ phải nằm trong khoảng -90 đến 90.');
      if (!Number.isFinite(lon) || lon < -180 || lon > 180) throw new Error('Kinh độ phải nằm trong khoảng -180 đến 180.');
      const payload: any = {
        source: 'open_meteo', variable: sourceVariables[0]?.variable || 'temperature', all_variables: true,
        start_date: new Date(start).toISOString().slice(0, 10), end_date: new Date(end).toISOString().slice(0, 10),
        requested_start: start, requested_end: end, request_timezone: 'UTC+7', frequency: 'hourly',
      };
      payload.location = { latitude: lat, longitude: lon };
      if (place && place.latitude === payload.location.latitude && place.longitude === payload.location.longitude) {
        payload.place_name = place.label;
        payload.selected_place = payload.location;
      }
      await api('/api/v1/downloads', request('POST', payload));
      toast.success('Đã gửi tác vụ thu thập dữ liệu.');
      await load();
      jobsSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (err) { toast.error(message(err)); }
    finally { setBusy(false); }
  }

  async function cancelJob(jobId: string) {
    setCancellingIds(prev => new Set(prev).add(jobId));
    try {
      await api(`/api/v1/jobs/${encodeURIComponent(jobId)}/cancel`, request('POST'));
      toast.info('Đã gửi yêu cầu hủy tác vụ.');
      await load();
    } catch (e) {
      toast.error(message(e));
    } finally {
      setCancellingIds(prev => {
        const next = new Set(prev);
        next.delete(jobId);
        return next;
      });
    }
  }

  const history = jobs.slice(1);
  const historyPages = Math.max(1, Math.ceil(history.length / 5));
  const currentHistoryPage = Math.min(historyPage, historyPages - 1);

  const renderJob = (job: any, latest = false) => {
    const active = isJobActive(job.status);
    const justDone = justCompletedIds.has(job.job_id) && job.status === 'completed';
    const pct = Math.max(0, Math.min(100, Number(job.progress ?? 0)));
    const isCancelling = cancellingIds.has(job.job_id);
    const cardClasses = [
      'job-row',
      latest ? 'job-latest' : '',
      active ? 'job-active' : '',
      justDone ? 'job-just-completed' : '',
    ].filter(Boolean).join(' ');

    return (
      <article className={cardClasses} key={job.job_id}>
        <div className="job-description">
          {latest && (
            <div className="job-caption-row">
              <span className="job-caption">Tác vụ mới nhất</span>
              {active && <span className="job-live-chip">Đang xử lý trực tiếp</span>}
              {justDone && (
                <span className="job-done-chip">
                  <Sparkles size={11} aria-hidden="true" />
                  <span>Vừa hoàn tất</span>
                </span>
              )}
            </div>
          )}
          <h3>{jobTitle(job)}</h3>
          <div className="job-status">
            <span className={`status-badge ${statusTone(job.status)} job-status-pill`}>
              <JobStatusIcon status={job.status} />
              <span>{collectionStatus(job.status)}</span>
            </span>
            {!active && <span className="job-pct">{pct}%</span>}
            {job.created_at && (
              <time className="muted" dateTime={job.created_at}>
                {new Date(job.created_at).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}
              </time>
            )}
          </div>
          {active && <ActiveJobTracker job={job} />}
          {justDone && (
            <div className="job-progress-track job-progress-done" aria-hidden="true">
              <span className="job-progress-fill" style={{ width: '100%' }} />
            </div>
          )}
          {job.error && <p className="error">{job.error}</p>}
        </div>
        <div className="toolbar job-actions">
          {['queued', 'running'].includes(job.status) && (
            <button
              type="button"
              className="button danger"
              disabled={isCancelling}
              onClick={() => void cancelJob(job.job_id)}
            >
              {isCancelling ? 'Đang hủy…' : 'Hủy tác vụ'}
            </button>
          )}
          {job.collection_id && job.status === 'completed' && (
            <button
              type="button"
              className={`button ${justDone ? '' : 'secondary'}`}
              onClick={() => void openCollectionDetail(job.collection_id)}
            >
              Xem dữ liệu
            </button>
          )}
        </div>
      </article>
    );
  };

  const placeSearch = (
    <div className="collect-location">
      <form className="place-search" onSubmit={findPlaces}>
        <label className="field">Tìm địa điểm<input value={placeQuery} maxLength={100} placeholder="Nhập tỉnh, thành phố hoặc địa danh" onChange={e => { searchVersion.current++; setPlaceQuery(e.target.value); setSearching(false); setPlaces([]); setSearched(false); setPlaceError(''); setPlaceFallbackNote(''); }}/></label>
        <button className="button secondary" disabled={searching || placeQuery.trim().length < 2}>{searching ? 'Đang tìm…' : 'Tìm địa điểm'}</button>
      </form>
      <ErrorMessage error={placeError}/>
      {placeFallbackNote && <p className="muted" role="status">{placeFallbackNote}</p>}
      {searched && !places.length && (
        <div className="inset" role="status" style={{ display: 'grid', gap: 10, padding: '12px 14px' }}>
          <p className="muted" style={{ margin: 0 }}>
            Không tìm thấy <strong>“{placeQuery.trim()}”</strong>. Địa danh cấp xã/phường nhỏ có thể chưa có trong danh mục — bạn hãy chọn trực tiếp trên bản đồ hoặc nhập tọa độ.
          </p>
          <div className="toolbar">
            <button type="button" className="button secondary" onClick={() => setLocationMode('Chọn trên bản đồ')}>
              <MapPin size={14} aria-hidden="true" />
              <span>Chọn trên bản đồ</span>
            </button>
            <button type="button" className="button secondary" onClick={() => setLocationMode('Nhập tọa độ')}>
              <span>Nhập tọa độ thủ công</span>
            </button>
          </div>
        </div>
      )}
      {places.length > 0 && (
        <label className="field">Kết quả địa điểm<CustomSelect ariaLabel="Kết quả địa điểm" value={place && places.includes(place) ? String(places.indexOf(place)) : ''} options={[{ value: '', label: 'Chọn địa điểm để cập nhật tọa độ' }, ...places.map((p, i) => ({ value: String(i), label: p.label || p.name }))]} onChange={raw => {
          if (raw === '') return;
          const chosen = places[Number(raw)];
          if (!chosen) return;
          setPlace(chosen);
          setForm(f => ({ ...f, latitude: String(chosen.latitude), longitude: String(chosen.longitude) }));
        }} /></label>
      )}
      {place && <p className="muted">Đã chọn: {place.label}</p>}
    </div>
  );

  return (
    <div className="collect-workspace">
      <section className="panel" aria-labelledby="collect-heading">
        <h2 id="collect-heading">Thiết lập tác vụ</h2>
        <h3>Địa điểm</h3>
        <div className="segmented" aria-label="Cách chọn địa điểm">
          {['Tìm theo tên', 'Chọn trên bản đồ', 'Nhập tọa độ'].map(mode => <button type="button" key={mode} aria-pressed={locationMode === mode} onClick={() => setLocationMode(mode)}>{mode}</button>)}
        </div>
        {locationMode === 'Tìm theo tên' && placeSearch}
        {locationMode === 'Chọn trên bản đồ' && (
          <div className="collect-map-box">
            <div className="collect-map-presets" aria-label="Địa điểm chọn nhanh">
              {QUICK_MAP_LOCATIONS.map(item => {
                const isMatched = place?.label === item.label || (
                  Math.abs(Number(form.latitude) - item.latitude) < 0.01 &&
                  Math.abs(Number(form.longitude) - item.longitude) < 0.01
                );
                return (
                <button
                  key={item.label}
                  type="button"
                  className={`map-preset-chip${isMatched ? ' active' : ''}`}
                  onClick={() => {
                    setPlace({ label: item.label, latitude: item.latitude, longitude: item.longitude });
                    setForm(f => ({ ...f, latitude: String(item.latitude), longitude: String(item.longitude) }));
                  }}
                >
                  <MapPin size={12} aria-hidden="true" />
                  <span>{item.label.split(',')[0]}</span>
                </button>
                );
              })}
            </div>
            <WeatherMap
              mode="picker"
              latitude={Number.isFinite(Number(form.latitude)) ? Number(form.latitude) : 16.0544}
              longitude={Number.isFinite(Number(form.longitude)) ? Number(form.longitude) : 108.2022}
              height={290}
              ariaLabel="Chọn tọa độ thu thập trên bản đồ"
              onPick={(lat, lon) => {
                setPlace(null);
                setForm(f => ({ ...f, latitude: String(lat), longitude: String(lon) }));
              }}
            />
            <p className="muted collect-map-hint">
              Bấm hoặc kéo ghim trên bản đồ để chọn điểm: <strong>{Number(form.latitude).toFixed(4)}, {Number(form.longitude).toFixed(4)}</strong>
              {place ? ` · ${place.label}` : ''}
            </p>
          </div>
        )}
        <form onSubmit={submit} className="stack" aria-busy={busy}>
          {locationMode === 'Nhập tọa độ' && (
            <div className="field-grid">
              {(['latitude', 'longitude'] as const).map(k => (
                <label className="field" key={k}>{k === 'latitude' ? 'Vĩ độ' : 'Kinh độ'}<input type="number" required min={k === 'latitude' ? -90 : -180} max={k === 'latitude' ? 90 : 180} step="any" value={form[k]} onChange={e => change(k, e.target.value)}/></label>
              ))}
            </div>
          )}
          <div>
            <h3>Khoảng thời gian</h3>
            <div className="segmented" aria-label="Khoảng thu thập">
              {['Hôm nay', '7 ngày gần nhất', '30 ngày gần nhất', 'Tùy chọn'].map(value => (
                <button type="button" key={value} aria-pressed={period === value} onClick={() => {
                  setPeriod(value);
                  if (value !== 'Tùy chọn') {
                    const days = value === 'Hôm nay' ? 1 : value === '7 ngày gần nhất' ? 7 : 30;
                    const start = new Date(`${today}T00:00:00Z`);
                    start.setUTCDate(start.getUTCDate() - days + 1);
                    setForm(f => ({ ...f, start: start.toISOString().slice(0, 10), end: today }));
                  }
                }}>{value}</button>
              ))}
            </div>
            <p className="muted">Đến giờ gần nhất có thể yêu cầu trong ngày hiện tại. Thu thập tất cả biến của nguồn.</p>
          </div>
          {period === 'Tùy chọn' && (
            <fieldset className="field-grid"><legend>Chọn ngày</legend>
              {(['start', 'end'] as const).map((k, i) => <label className="field" key={k}>{i ? 'Đến ngày' : 'Từ ngày'}<input type="date" required max={today} value={form[k]} onChange={e => change(k, e.target.value)}/></label>)}
            </fieldset>
          )}
          <div className="inset source-summary-box">
            <div className="source-summary-head">
              <div>
                <h3>Nguồn dữ liệu · Open-Meteo</h3>
                {sourceVariables.length > 0 ? <p className="muted">Thu thập toàn bộ {sourceVariables.length} biến theo giờ.</p>
                  : catalogError ? <ErrorMessage error={catalogError}/> : <p role="status">Đang tải danh mục biến khí hậu…</p>}
              </div>
              {sourceVariables.length > 0 && (
                <button type="button" className="button secondary" onClick={() => { setVariableFilter(''); setVariablesModalOpen(true); }}>
                  <List size={16} aria-hidden="true" /><span>Danh sách biến khí hậu</span>
                </button>
              )}
            </div>
          </div>
          {variablesModalOpen && createPortal(
            <div className="modal-backdrop" role="presentation" onClick={() => setVariablesModalOpen(false)}>
              <div className="panel modal-dialog" role="dialog" aria-modal="true" aria-labelledby="variables-modal-title" onClick={e => e.stopPropagation()}>
                <div className="modal-header">
                  <div>
                    <h2 id="variables-modal-title">Danh sách biến khí hậu</h2>
                    <p className="muted">Nguồn Open-Meteo · Thu thập toàn bộ {sourceVariables.length} biến theo giờ</p>
                  </div>
                  <button type="button" className="icon-button" aria-label="Đóng" onClick={() => setVariablesModalOpen(false)}><X size={18} /></button>
                </div>
                <label className="field">
                  Tìm biến khí hậu
                  <input value={variableFilter} onChange={e => setVariableFilter(e.target.value)} placeholder="Nhập tên hoặc mã biến (ví dụ: nhiệt độ, gió, mưa…)" autoFocus />
                </label>
                <ul className="variable-modal-grid">
                  {sourceVariables
                    .filter(v => {
                      const q = variableFilter.trim().toLowerCase();
                      return !q || v.label.toLowerCase().includes(q) || v.variable.toLowerCase().includes(q);
                    })
                    .map(v => (
                      <li key={v.variable} className="variable-modal-item">
                        <strong>{v.label}</strong>
                        <span className="muted">{v.variable}{v.unit ? ` · ${v.unit}` : ''}</span>
                      </li>
                    ))}
                </ul>
                <div className="modal-footer">
                  <button type="button" className="button secondary" onClick={() => setVariablesModalOpen(false)}>Đóng</button>
                </div>
              </div>
            </div>,
            document.body,
          )}
          <ErrorMessage error={error}/>
          <div className="toolbar">
            <button
              className="button"
              disabled={busy || !sourceVariables.length || (locationMode === 'Tìm theo tên' && !place)}
              title={locationMode === 'Tìm theo tên' && !place ? 'Tìm và chọn địa điểm trước khi thu thập' : undefined}
            >
              {busy && <Loader2 size={15} className="spin" aria-hidden="true" />}
              <span>{busy ? 'Đang gửi tác vụ…' : 'Bắt đầu thu thập'}</span>
            </button>
          </div>
        </form>
      </section>

      <section className="panel" ref={jobsSectionRef} aria-labelledby="jobs-heading">
        <div className="section-heading">
          <h2 id="jobs-heading">Tác vụ thu thập</h2>
          {activeCount > 0 && (
            <span className="job-live-chip">
              <Loader2 size={12} className="spin" aria-hidden="true" />
              <span>Đang chạy {activeCount} tác vụ</span>
            </span>
          )}
        </div>
        <ErrorMessage error={jobsError}/>
        {jobsLoading && <CardListSkeleton count={2} label="Đang tải tác vụ thu thập…" />}
        {!jobsLoading && !jobs.length && !jobsError && <p className="empty">Chưa có tác vụ nào.</p>}
        {jobs[0] && renderJob(jobs[0], true)}
        {history.length > 0 && (
          <details className="job-history">
            <summary>Lịch sử thu thập · {history.length} tác vụ trước trong {jobs.length} tác vụ gần nhất</summary>
            <div>{history.slice(currentHistoryPage * 5, currentHistoryPage * 5 + 5).map(job => renderJob(job))}</div>
            {historyPages > 1 && (
              <nav className="toolbar pagination" aria-label="Phân trang lịch sử tác vụ">
                <button className="button secondary" disabled={currentHistoryPage === 0} onClick={() => setHistoryPage(currentHistoryPage - 1)}>Trước</button>
                <span>Trang {currentHistoryPage + 1}/{historyPages}</span>
                <button className="button secondary" disabled={currentHistoryPage >= historyPages - 1} onClick={() => setHistoryPage(currentHistoryPage + 1)}>Sau</button>
              </nav>
            )}
          </details>
        )}
      </section>

      <DetailModal
        open={detailOpen}
        onClose={closeCollectionDetail}
        size="xl"
        ariaLabel={selectedEntry ? `Chi tiết bộ dữ liệu ${title(selectedEntry)}` : 'Chi tiết bộ dữ liệu'}
        closeLabel="Đóng chi tiết bộ dữ liệu"
        header={(
          <div>
            <h2>{selectedEntry ? title(selectedEntry) : 'Chi tiết bộ dữ liệu'}</h2>
            {selectedEntry && <p className="muted">Xem bảng dữ liệu gốc, lọc theo biến / thời gian, xuất CSV/Excel hoặc mở biểu đồ.</p>}
          </div>
        )}
      >
        <CollectionDetail
          embedded
          selected={selectedEntry}
          opening={openingDetail}
          error={detailError}
          quality={quality}
          detailHeading={detailHeading}
          onBack={closeCollectionDetail}
          onQualityChange={setQuality}
          onAction={runDetailAction}
          fillingGapActive={Boolean(selectedEntry && fillingJobs[selectedEntry.id])}
          onFillGapsStarted={(collectionId, jobId) => setFillingJobs(prev => ({ ...prev, [collectionId]: jobId }))}
        />
      </DetailModal>
    </div>
  );
}
