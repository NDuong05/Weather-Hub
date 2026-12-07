import { type RefObject, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, List, ShieldCheck, X } from 'lucide-react';
import { api } from '../../api';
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
}: Props) {
  const catalog = useSourceVariableCatalog();
  const [detailVarsOpen, setDetailVarsOpen] = useState(false);
  const [detailVarFilter, setDetailVarFilter] = useState('');

  useEffect(() => {
    if (!detailVarsOpen) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setDetailVarsOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [detailVarsOpen]);

  const varList = selected ? uniqueVariables(selected) : [];
  const avail = selected?.summary?.available_count;
  const exp = selected?.summary?.expected_count;
  const pct = typeof avail === 'number' && typeof exp === 'number' && exp > 0 ? Math.round((100 * avail) / exp) : null;
  const gridText = selected?.grids?.length
    ? selected.grids.length === 1
      ? `${selected.grids[0].latitude.toFixed(4)}, ${selected.grids[0].longitude.toFixed(4)}`
      : `${selected.grids.length} điểm lưới`
    : '—';
  const qSummary = quality?.summary;
  const qIssues = Array.isArray(quality?.issues) ? quality.issues : [];
  const qComplete = qSummary?.quality?.complete ?? (qIssues.length === 0 && (pct == null || pct >= 100));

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
                <span className={`status-badge ${statusTone(selected.status)}`}>{collectionStatus(selected.status)}</span>
                <span className="badge">{sourceLabel(selected.metadata.source)}</span>
                <span className="badge">{varList.length} biến khí hậu</span>
              </div>
            </div>
            <div className="toolbar">
              <a className="button" href={chartLink(selected.id)}>Xem biểu đồ</a>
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
              {qIssues.length === 0
                ? <p className="empty success-empty">✓ Không phát hiện thiếu hụt hay bất thường trong bộ dữ liệu này.</p>
                : <ul className="quality-issue-list">{qIssues.slice(0, 20).map((issue: any, idx: number) => <li key={idx}>{typeof issue === 'string' ? issue : issue.message || issue.reason || JSON.stringify(issue)}</li>)}</ul>}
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

          <SavedTable key={selected.id} entry={selected} />
        </>
      )}
    </section>
  );
}
