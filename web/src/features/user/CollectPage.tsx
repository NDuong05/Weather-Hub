import React, { useEffect, useRef, useState } from 'react';
import { List, X } from 'lucide-react';
import { api } from '../../api';
import { CardListSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import { chartLink, collectionStatus, jobTitle, message, request, statusTone } from './userShared';

const ErrorMessage = ({ error }: { error: string }) => (error ? <p className="error" role="alert">{error}</p> : null);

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
  const [placeQuery, setPlaceQuery] = useState('');
  const [places, setPlaces] = useState<any[]>([]);
  const [place, setPlace] = useState<any>(null);
  const [placeError, setPlaceError] = useState('');
  const [searching, setSearching] = useState(false);
  const [searched, setSearched] = useState(false);
  const searchVersion = useRef(0);
  const jobsVersion = useRef(0);
  const prevJobStatuses = useRef<Map<string, string>>(new Map());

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

  async function findPlaces(e: React.FormEvent) {
    e.preventDefault();
    const query = placeQuery.trim();
    if (query.length < 2 || searching) return;
    const version = ++searchVersion.current;
    setSearching(true); setPlaceError(''); setSearched(false); setPlaces([]);
    try {
      const result = await api<{ places: any[] }>(`/api/v1/places?${new URLSearchParams({ query })}`);
      if (version === searchVersion.current) {
        setPlaces(result.places);
        setSearched(true);
        const first = result.places[0];
        if (first) {
          setPlace(first);
          setForm(f => ({ ...f, latitude: String(first.latitude), longitude: String(first.longitude) }));
        }
      }
    } catch (e) {
      if (version === searchVersion.current) setPlaceError(message(e));
    } finally {
      if (version === searchVersion.current) setSearching(false);
    }
  }

  const load = () => {
    const version = ++jobsVersion.current;
    return api<{ jobs: any[] }>('/api/v1/jobs?limit=100', { passive: true })
      .then(r => {
        if (version !== jobsVersion.current) return;
        const prev = prevJobStatuses.current;
        if (prev.size > 0) {
          for (const job of r.jobs) {
            const before = prev.get(job.job_id);
            if (before && ['queued', 'running', 'cancelling'].includes(before)) {
              if (job.status === 'completed') toast.success(`Đã hoàn tất thu thập: ${jobTitle(job)}.`);
              else if (job.status === 'failed') toast.error(job.error || `Thu thập thất bại: ${jobTitle(job)}.`);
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
  const hasActiveJobs = jobs.some(job => ['queued', 'running', 'cancelling'].includes(job.status));
  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = window.setInterval(load, 4000);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs]);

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
    } catch (err) { const msg = message(err); setError(msg); toast.error(msg); }
    finally { setBusy(false); }
  }

  const history = jobs.slice(1);
  const historyPages = Math.max(1, Math.ceil(history.length / 5));
  const currentHistoryPage = Math.min(historyPage, historyPages - 1);

  const renderJob = (job: any, latest = false) => {
    const active = ['queued', 'running', 'cancelling'].includes(job.status);
    const pct = Math.max(0, Math.min(100, Number(job.progress ?? 0)));
    return (
      <article className={`job-row${latest ? ' job-latest' : ''}`} key={job.job_id}>
        <div className="job-description">
          {latest && <span className="job-caption">Tác vụ mới nhất</span>}
          <h3>{jobTitle(job)}</h3>
          <div className="job-status">
            <span className={`status-badge ${statusTone(job.status)}`}>{collectionStatus(job.status)}</span>
            <span className="job-pct">{pct}%</span>
            {job.created_at && <time className="muted" dateTime={job.created_at}>{new Date(job.created_at).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}</time>}
          </div>
          {active && (
            <div className="job-progress-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
              <span className="job-progress-fill" style={{ width: `${Math.max(pct, 8)}%` }} />
            </div>
          )}
          {job.error && <p className="error">{job.error}</p>}
        </div>
        <div className="toolbar job-actions">
          {['queued', 'running'].includes(job.status) && (
            <button className="button danger" onClick={() => api(`/api/v1/jobs/${encodeURIComponent(job.job_id)}/cancel`, request('POST')).then(() => { toast.info('Đã gửi yêu cầu hủy tác vụ.'); return load(); }).catch(e => { const msg = message(e); setJobsError(msg); toast.error(msg); })}>Hủy tác vụ</button>
          )}
          {job.collection_id && job.status === 'completed' && <a className="button secondary" href={chartLink(job.collection_id)}>Xem biểu đồ</a>}
        </div>
      </article>
    );
  };

  const placeSearch = (
    <div className="collect-location">
      <form className="place-search" onSubmit={findPlaces}>
        <label className="field">Tìm địa điểm<input value={placeQuery} maxLength={100} placeholder="Nhập tỉnh, thành phố hoặc địa danh" onChange={e => { searchVersion.current++; setPlaceQuery(e.target.value); setSearching(false); setPlaces([]); setSearched(false); setPlaceError(''); }}/></label>
        <button className="button secondary" disabled={searching || placeQuery.trim().length < 2}>{searching ? 'Đang tìm…' : 'Tìm địa điểm'}</button>
      </form>
      <ErrorMessage error={placeError}/>
      {searched && !places.length && <p className="muted" role="status">Không tìm thấy địa điểm. Thử tên khác hoặc nhập tọa độ bên dưới.</p>}
      {places.length > 0 && (
        <label className="field">Kết quả địa điểm<select value={place && places.includes(place) ? places.indexOf(place) : ''} onChange={e => {
          if (e.target.value === '') return;
          const chosen = places[Number(e.target.value)];
          if (!chosen) return;
          setPlace(chosen);
          setForm(f => ({ ...f, latitude: String(chosen.latitude), longitude: String(chosen.longitude) }));
        }}><option value="">Chọn địa điểm để cập nhật tọa độ</option>{places.map((p, i) => <option key={i} value={i}>{p.label || p.name}</option>)}</select></label>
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
          {['Tìm theo tên', 'Nhập tọa độ'].map(mode => <button type="button" key={mode} aria-pressed={locationMode === mode} onClick={() => setLocationMode(mode)}>{mode}</button>)}
        </div>
        {locationMode === 'Tìm theo tên' && placeSearch}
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
          {variablesModalOpen && (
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
            </div>
          )}
          <ErrorMessage error={error}/>
          <div className="toolbar"><button className="button" disabled={busy || !sourceVariables.length}>{busy ? 'Đang gửi tác vụ…' : 'Bắt đầu thu thập'}</button></div>
        </form>
      </section>

      <section className="panel" aria-labelledby="jobs-heading">
        <h2 id="jobs-heading">Tác vụ thu thập</h2>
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
    </div>
  );
}
