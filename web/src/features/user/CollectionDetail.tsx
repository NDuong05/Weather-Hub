import { type RefObject, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, DownloadCloud, List, Loader2, ShieldCheck, X } from 'lucide-react';
import { api } from '../../api';
import { toast } from '../../Toast';
import { MetricsSkeleton, TableSkeleton } from '../../Skeleton';
import SavedTable from './SavedTable';
import { useSourceVariableCatalog } from './sourceVariables';
import { formatUtc7, uniqueVariables, variableMeta } from './variableCatalog';
import { chartLink, collectionStatus, endpoint, sourceLabel, statusTone, title, type Entry } from './userShared';

type Props = {
  selected: Entry | null;
  opening: boolean;
  error: string;
  quality: any;
  detailHeading: RefObject<HTMLHeadingElement | null>;
  onBack: () => void;
  onQualityChange: (value: any) => void;
  onAction: (fn: () => Promise<any>) => Promise<void>;
  embedded?: boolean;
  fillingGapActive?: boolean;
  onFillGapsStarted?: (collectionId: string, jobId: string) => void;
};

export default function CollectionDetail({
  selected,
  opening,
  error,
  quality,
  detailHeading,
  onBack,
  onQualityChange,
  onAction,
  embedded = false,
  fillingGapActive = false,
  onFillGapsStarted,
}: Props) {
  const catalog = useSourceVariableCatalog();
  const [detailVarsOpen, setDetailVarsOpen] = useState(false);
  const [detailVarFilter, setDetailVarFilter] = useState('');
  const [fillingGaps, setFillingGaps] = useState(false);
  const [tableFilters, setTableFilters] = useState<{ variables: string[]; grid: string; start: string; end: string } | null>(null);

  useEffect(() => {
    setTableFilters(null);
  }, [selected?.id]);

  useEffect(() => {
    if (!detailVarsOpen) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setDetailVarsOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [detailVarsOpen]);

  const varList = selected ? uniqueVariables(selected) : [];
  const avail = selected?.summary?.available_count;
  const exp = selected?.summary?.expected_count;
  const missingCount = selected?.summary?.missing_count ?? 0;
  const pct = typeof avail === 'number' && typeof exp === 'number' && exp > 0 ? Math.round((100 * avail) / exp) : null;
  const resolvedChartHref = (() => {
    if (!selected) return '/charts';
    if (tableFilters && tableFilters.variables.length) {
      const p = new URLSearchParams({ collection: selected.id, autoApply: '1' });
      tableFilters.variables.forEach(v => p.append('variable', v));
      if (tableFilters.grid) p.set('grid', tableFilters.grid);
      if (tableFilters.start) p.set('start', tableFilters.start);
      if (tableFilters.end) p.set('end', tableFilters.end);
      return `/charts?${p}`;
    }
    return chartLink(selected.id);
  })();
  const isGapFilling = fillingGaps || fillingGapActive;
  const canFillGaps = Boolean(selected && selected.metadata.source === 'open_meteo' && missingCount > 0);
  async function handleFillGaps() {
    if (!selected || isGapFilling) return;
    setFillingGaps(true);
    try {
      const res = await api<{ job_id: string; gap_start?: string; gap_end?: string }>(`${endpoint(selected.id)}/fill-gaps`, { method: 'POST', body: '{}' });
      const rangeText = res.gap_start && res.gap_end ? ` (${formatUtc7(res.gap_start)} → ${formatUtc7(res.gap_end)})` : '';
      toast.success(`Đang tải bù ${missingCount} giờ thiếu${rangeText}. Dữ liệu sẽ tự cập nhật ngay khi hoàn tất.`);
      if (res.job_id) onFillGapsStarted?.(selected.id, res.job_id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không thể gửi tác vụ tải bù khoảng thiếu.');
    } finally {
      setFillingGaps(false);
    }
  }
  const gridText = selected?.grids?.length
    ? selected.grids.length === 1
      ? `${selected.grids[0].latitude.toFixed(4)}, ${selected.grids[0].longitude.toFixed(4)}`
      : `${selected.grids.length} điểm lưới`
    : '—';
  const qSummary = quality?.summary;
  const qIssues = Array.isArray(quality?.issues) ? quality.issues : [];
  const missingGaps: { start: string; end: string; hours: number }[] = Array.isArray(qSummary?.missing_gaps)
    ? qSummary.missing_gaps
    : Array.isArray((selected?.summary as any)?.missing_gaps)
      ? (selected?.summary as any).missing_gaps
      : [];
  const qComplete = missingCount === 0 && qIssues.length === 0 && (qSummary?.quality?.complete ?? (pct == null || pct >= 100));

  return (
    <section className={embedded ? 'detail-panel detail-panel-embedded' : 'panel detail-panel'} aria-label="Chi tiết bộ dữ liệu">
      {!embedded && (
        <button className="button secondary detail-back" onClick={() => { setDetailVarsOpen(false); onBack(); }}>
          <ArrowLeft size={16} aria-hidden="true" /><span>Quay lại danh sách</span>
        </button>
      )}
      {opening && (
        <div className="stack">
          <MetricsSkeleton count={4} label="Đang tải chi tiết bộ dữ liệu…" />
          <TableSkeleton rows={4} label="Đang tải bảng dữ liệu…" />
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {selected && (
        <>
          <div className={embedded ? 'detail-header detail-header-compact' : 'detail-header'}>
            <div>
              {!embedded && <h2 ref={detailHeading} tabIndex={-1}>{title(selected)}</h2>}
              <div className="detail-badges">
                {isGapFilling
                  ? <span className="status-badge info">Đang tải bù…</span>
                  : <span className={`status-badge ${statusTone(selected.status)}`}>{collectionStatus(selected.status)}</span>}
                <span className="badge">{sourceLabel(selected.metadata.source)}</span>
                <span className="badge">{varList.length} biến khí hậu</span>
              </div>
            </div>
            <div className="toolbar">
              <a className="button" href={resolvedChartHref}>Xem biểu đồ</a>
              {canFillGaps && (
                <button className="button secondary" type="button" disabled={isGapFilling} onClick={() => void handleFillGaps()}>
                  {isGapFilling
                    ? <Loader2 size={15} className="spin-icon" aria-hidden="true" />
                    : <DownloadCloud size={15} aria-hidden="true" />}
                  <span>{isGapFilling ? 'Đang tải bù dữ liệu…' : `Tải bù ${missingCount} giờ thiếu`}</span>
                </button>
              )}
              <button className="button secondary" type="button" onClick={() => { setDetailVarFilter(''); setDetailVarsOpen(true); }}>
                <List size={15} aria-hidden="true" /><span>Biến khí hậu ({varList.length})</span>
              </button>
              <button
                className="button secondary"
                type="button"
                aria-pressed={!!quality}
                onClick={() => {
                  if (quality) { onQualityChange(null); return; }
                  void onAction(async () => onQualityChange(await api(`${endpoint(selected.id)}/quality`)));
                }}
              >
                <ShieldCheck size={15} aria-hidden="true" /><span>Chất lượng dữ liệu</span>
              </button>
            </div>
          </div>

          <dl className="metrics detail-metrics">
            <div><dt>Khoảng thời gian</dt><dd className="detail-metric-text">{formatUtc7(selected.metadata.requested_start)} → {formatUtc7(selected.metadata.requested_end)}</dd></div>
            <div><dt>Độ phủ dữ liệu</dt><dd className="detail-metric-text">{avail ?? '—'} / {exp ?? '—'}{pct != null ? ` (${pct}%)` : ''}</dd></div>
            <div><dt>Điểm lưới</dt><dd className="detail-metric-text">{gridText}</dd></div>
            {selected.created_at && <div><dt>Thu thập lúc</dt><dd className="detail-metric-text">{formatUtc7(selected.created_at)}</dd></div>}
          </dl>

          {quality && (
            <div className="inset quality-panel">
              <div className="section-heading">
                <div>
                  <h3>Chất lượng dữ liệu</h3>
                  <p className="muted">Kiểm tra độ đầy đủ và các cảnh báo thu thập của bộ dữ liệu.</p>
                </div>
                <span className={`status-badge ${qComplete ? 'success' : 'warning'}`}>{qComplete ? 'Đạt chuẩn đầy đủ' : 'Có thiếu hụt / cảnh báo'}</span>
              </div>
              {qComplete
                ? <p className="empty success-empty">✓ Không phát hiện thiếu hụt hay bất thường trong bộ dữ liệu này.</p>
                : (
                  <ul className="quality-issue-list">
                    {missingGaps.length > 0
                      ? missingGaps.map((gap, idx) => (
                          <li key={`gap-${idx}`}>
                            Thiếu <strong>{gap.hours} giờ</strong> trong khoảng {formatUtc7(gap.start)} → {formatUtc7(gap.end)}.
                          </li>
                        ))
                      : missingCount > 0 && (
                          <li key="gap-total">
                            Thiếu <strong>{missingCount} giờ</strong> quan sát trong khoảng yêu cầu ({avail ?? 0}/{exp ?? 0}{pct != null ? ` · ${pct}%` : ''}).
                          </li>
                        )}
                    {qIssues.slice(0, 20).map((issue: any, idx: number) => (
                      <li key={`issue-${idx}`}>{typeof issue === 'string' ? issue : issue.message || issue.reason || JSON.stringify(issue)}</li>
                    ))}
                  </ul>
                )}
              <details><summary>Xem chi tiết JSON kỹ thuật</summary><pre tabIndex={0} aria-label="Chi tiết chất lượng dữ liệu">{JSON.stringify(quality, null, 2)}</pre></details>
            </div>
          )}

          {detailVarsOpen && createPortal(
            <div className="modal-backdrop" role="presentation" onClick={() => setDetailVarsOpen(false)}>
              <div className="panel modal-dialog" role="dialog" aria-modal="true" aria-labelledby="detail-vars-title" onClick={e => e.stopPropagation()}>
                <div className="modal-header">
                  <div>
                    <h2 id="detail-vars-title">Biến khí hậu trong bộ dữ liệu</h2>
                    <p className="muted">{title(selected)} · {varList.length} biến</p>
                  </div>
                  <button type="button" className="icon-button" aria-label="Đóng" onClick={() => setDetailVarsOpen(false)}><X size={18} /></button>
                </div>
                <label className="field">Tìm biến<input value={detailVarFilter} onChange={e => setDetailVarFilter(e.target.value)} placeholder="Nhập tên hoặc mã biến…" autoFocus /></label>
                <ul className="variable-modal-grid">
                  {varList
                    .map(v => ({ code: v, meta: variableMeta(v, catalog) }))
                    .filter(({ code, meta }) => {
                      const q = detailVarFilter.trim().toLowerCase();
                      return !q || meta.label.toLowerCase().includes(q) || code.toLowerCase().includes(q);
                    })
                    .map(({ code, meta }) => (
                      <li key={code} className="variable-modal-item">
                        <strong>{meta.label}</strong>
                        <span className="muted">{code}{meta.unit ? ` · ${meta.unit}` : ''}</span>
                      </li>
                    ))}
                </ul>
                <div className="modal-footer"><button type="button" className="button secondary" onClick={() => setDetailVarsOpen(false)}>Đóng</button></div>
              </div>
            </div>,
            document.body,
          )}

          <SavedTable key={selected.id} entry={selected} onAppliedChange={setTableFilters} />
        </>
      )}
    </section>
  );
}
