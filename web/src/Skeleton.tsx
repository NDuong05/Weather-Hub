export function PageSkeleton({ label = 'Đang tải giao diện…' }: { label?: string }) {
  return (
    <div className="skeleton-page" role="status" aria-busy="true" aria-label={label}>
      <span className="sr-only">{label}</span>
      <div className="panel skeleton-hero-card">
        <div className="skeleton-line lg" style={{ width: '42%' }} />
        <div className="skeleton-line" style={{ width: '68%' }} />
        <div className="skeleton-row">
          <div className="skeleton-pill" style={{ width: 132 }} />
          <div className="skeleton-pill" style={{ width: 120 }} />
        </div>
      </div>
      <div className="skeleton-grid-2">
        <div className="panel skeleton-stack">
          <div className="skeleton-line md" style={{ width: '48%' }} />
          <div className="skeleton-box" style={{ height: 180 }} />
        </div>
        <div className="panel skeleton-stack">
          <div className="skeleton-line md" style={{ width: '42%' }} />
          <div className="skeleton-box" style={{ height: 54 }} />
          <div className="skeleton-box" style={{ height: 54 }} />
          <div className="skeleton-box" style={{ height: 54 }} />
        </div>
      </div>
    </div>
  );
}

export function CardListSkeleton({ count = 3, label = 'Đang tải danh sách…' }: { count?: number; label?: string }) {
  return (
    <div className="skeleton-stack" role="status" aria-busy="true" aria-label={label}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: count }, (_, idx) => (
        <div className="skeleton-card" key={idx}>
          <div className="skeleton-row-between">
            <div className="skeleton-line md" style={{ width: `${52 - (idx % 2) * 8}%` }} />
            <div className="skeleton-row">
              <div className="skeleton-pill sm" style={{ width: 68 }} />
              <div className="skeleton-pill sm" style={{ width: 84 }} />
            </div>
          </div>
          <div className="skeleton-line sm" style={{ width: '74%' }} />
          <div className="skeleton-row">
            <div className="skeleton-pill" style={{ width: 108 }} />
            <div className="skeleton-pill" style={{ width: 96 }} />
            <div className="skeleton-pill" style={{ width: 82 }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export function ChartSkeleton({ height = 275, label = 'Đang tải biểu đồ…' }: { height?: number; label?: string }) {
  return (
    <div className="skeleton-chart" style={{ height }} role="status" aria-busy="true" aria-label={label}>
      <span className="sr-only">{label}</span>
      <div className="skeleton-chart-bars" aria-hidden="true">
        {[38, 62, 54, 78, 66, 88, 72, 58, 82, 46, 68, 52].map((pct, idx) => (
          <span key={idx} style={{ height: `${pct}%` }} />
        ))}
      </div>
    </div>
  );
}

export function MetricsSkeleton({ count = 4, label = 'Đang tải chỉ số…' }: { count?: number; label?: string }) {
  return (
    <div className="metrics skeleton-metrics" role="status" aria-busy="true" aria-label={label}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: count }, (_, idx) => (
        <div className="skeleton-metric-item" key={idx}>
          <div className="skeleton-line sm" style={{ width: '58%' }} />
          <div className="skeleton-line lg" style={{ width: '44%' }} />
        </div>
      ))}
    </div>
  );
}

export function TableSkeleton({ rows = 5, label = 'Đang tải dữ liệu bảng…' }: { rows?: number; label?: string }) {
  return (
    <div className="skeleton-table" role="status" aria-busy="true" aria-label={label}>
      <span className="sr-only">{label}</span>
      <div className="skeleton-table-head">
        <div className="skeleton-line sm" style={{ width: '24%' }} />
        <div className="skeleton-line sm" style={{ width: '16%' }} />
        <div className="skeleton-line sm" style={{ width: '18%' }} />
        <div className="skeleton-line sm" style={{ width: '20%' }} />
      </div>
      {Array.from({ length: rows }, (_, idx) => (
        <div className="skeleton-table-row" key={idx}>
          <div className="skeleton-line" style={{ width: `${30 + (idx % 3) * 8}%` }} />
          <div className="skeleton-pill sm" style={{ width: 72 }} />
          <div className="skeleton-line sm" style={{ width: '18%' }} />
          <div className="skeleton-line sm" style={{ width: '22%' }} />
        </div>
      ))}
    </div>
  );
}
