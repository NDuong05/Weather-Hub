import { useMemo } from 'react';
import { Printer, Sparkles } from 'lucide-react';
import { toast } from '../../Toast';
import { computeClimateInsights, type InsightSeriesInput } from './climateInsightsUtils';
import { formatUtc7 } from './variableCatalog';

function formatStat(value: number): string {
  if (!Number.isFinite(value)) return '—';
  const cleaned = Math.abs(value) < 1e-9 ? 0 : value;
  if (cleaned === 0) return '0';
  if (Math.abs(cleaned) < 0.1) return cleaned.toFixed(2);
  return cleaned.toFixed(1);
}

type ClimateInsightsProps = {
  title: string;
  rangeLabel: string;
  metaLine?: string;
  series: InsightSeriesInput[];
};

function esc(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

export default function ClimateInsights({ title, rangeLabel, metaLine, series }: ClimateInsightsProps) {
  const summary = useMemo(() => computeClimateInsights(series), [series]);

  if (!summary.variables.length) return null;

  function openPrintReport() {
    const win = window.open('', '_blank', 'width=960,height=760');
    if (!win) {
      toast.warning('Trình duyệt đang chặn cửa sổ bật lên. Vui lòng cho phép popup để in báo cáo PDF.');
      return;
    }

    const generatedAt = new Date().toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
    const rowsHtml = summary.variables.map(v => `
      <tr>
        <td><strong>${esc(v.label)}</strong>${v.unit ? ` <span class="u">(${esc(v.unit)})</span>` : ''}</td>
        <td>${formatStat(v.max)}<div class="t">${esc(formatUtc7(v.maxTime))}</div></td>
        <td>${v.isPrecipitation && v.min === 0 ? '—' : `${formatStat(v.min)}<div class="t">${esc(formatUtc7(v.minTime))}</div>`}</td>
        <td>${formatStat(v.mean)}</td>
        <td>${v.isPrecipitation ? `Tổng ${formatStat(v.sum)}${v.unit ? ` ${esc(v.unit)}` : ''}` : formatStat(v.spread)}</td>
        <td>${v.coveragePct.toFixed(1)}% (${v.validPoints}/${v.totalPoints})</td>
      </tr>
    `).join('');

    const highlightsHtml = summary.highlights.map(item => `<li>${esc(item)}</li>`).join('');

    win.document.write(`<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <title>Báo cáo khí hậu · ${esc(title)}</title>
  <style>
    body { font-family: "Segoe UI", Inter, Arial, sans-serif; color: #142e2a; margin: 28px 34px; line-height: 1.5; }
    .head { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #0f766e; padding-bottom: 12px; margin-bottom: 18px; }
    .brand { font-size: 18px; font-weight: 800; color: #18332f; }
    .brand span { background: #237845; color: #fff; padding: 2px 7px; border-radius: 6px; margin-left: 3px; }
    h1 { font-size: 20px; margin: 4px 0 2px; }
    .muted { color: #4b6560; font-size: 13px; margin: 0; }
    h2 { font-size: 15px; margin: 20px 0 8px; color: #0f766e; }
    ul { margin: 0; padding-left: 20px; }
    li { margin-bottom: 6px; font-size: 13.5px; }
    table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }
    th, td { border: 1px solid #cde0da; padding: 8px 10px; text-align: left; vertical-align: top; }
    th { background: #eef5f2; font-size: 12px; text-transform: uppercase; letter-spacing: 0.03em; }
    .u { color: #4b6560; font-weight: 500; }
    .t { color: #4b6560; font-size: 11.5px; margin-top: 2px; }
    .foot { margin-top: 24px; padding-top: 10px; border-top: 1px solid #cde0da; font-size: 11.5px; color: #4b6560; display: flex; justify-content: space-between; }
    @media print { body { margin: 14mm; } }
  </style>
</head>
<body>
  <div class="head">
    <div>
      <div class="brand">Weather<span>Hub</span></div>
      <h1>Báo cáo tóm tắt khí tượng · ${esc(title)}</h1>
      <p class="muted">Khoảng thời gian: ${esc(rangeLabel)}${metaLine ? ` · ${esc(metaLine)}` : ''}</p>
    </div>
    <p class="muted">Xuất lúc: ${esc(generatedAt)} (UTC+7)</p>
  </div>
  <h2>Nhận định nổi bật</h2>
  <ul>${highlightsHtml}</ul>
  <h2>Bảng thống kê cực trị theo biến</h2>
  <table>
    <thead>
      <tr>
        <th>Biến khí hậu</th>
        <th>Cao nhất</th>
        <th>Thấp nhất</th>
        <th>Trung bình</th>
        <th>Biên độ</th>
        <th>Độ phủ</th>
      </tr>
    </thead>
    <tbody>${rowsHtml}</tbody>
  </table>
  <div class="foot">
    <span>Hệ thống Weather-Hub · Báo cáo trích xuất tự động</span>
    <span>Múi giờ hiển thị: Việt Nam (UTC+7)</span>
  </div>
  <script>window.onload = function() { window.print(); };</script>
</body>
</html>`);
    win.document.close();
  }

  return (
    <section className="panel insights-panel" aria-label="Tóm tắt cực trị và nhận định khí hậu">
      <div className="section-heading">
        <div>
          <h2 className="insights-heading">
            <Sparkles size={17} className="insights-icon" aria-hidden="true" />
            <span>Tóm tắt cực trị &amp; nhận định khí hậu</span>
          </h2>
          <p className="muted">Tổng hợp tự động các mốc cực trị, biên độ dao động và chất lượng dữ liệu.</p>
        </div>
        <button type="button" className="button secondary" onClick={openPrintReport}>
          <Printer size={15} aria-hidden="true" />
          <span>In / Xuất báo cáo PDF</span>
        </button>
      </div>

      <ul className="insights-highlights">
        {summary.highlights.map((text, idx) => (
          <li key={idx}>{text}</li>
        ))}
      </ul>

      <div className="table-wrap" tabIndex={0} role="region" aria-label="Bảng cực trị khí hậu">
        <table>
          <thead>
            <tr>
              <th>Biến khí hậu</th>
              <th>Cao nhất</th>
              <th>Thấp nhất</th>
              <th>Trung bình</th>
              <th>Biên độ / Tổng</th>
              <th>Độ phủ</th>
            </tr>
          </thead>
          <tbody>
            {summary.variables.map(item => (
              <tr key={item.variable}>
                <td>
                  <strong>{item.label}</strong>
                  {item.unit && <span className="muted"> ({item.unit})</span>}
                </td>
                <td>
                  <strong className="insight-val-high">{formatStat(item.max)}</strong>
                  <div className="muted insight-time">{formatUtc7(item.maxTime)}</div>
                </td>
                <td>
                  {item.isPrecipitation && item.min === 0 ? (
                    <span className="muted">—</span>
                  ) : (
                    <>
                      <strong className="insight-val-low">{formatStat(item.min)}</strong>
                      <div className="muted insight-time">{formatUtc7(item.minTime)}</div>
                    </>
                  )}
                </td>
                <td className="table-time-cell">{formatStat(item.mean)}</td>
                <td className="table-time-cell">
                  {item.isPrecipitation ? (
                    <span>Tổng <strong>{formatStat(item.sum)}</strong>{item.unit ? ` ${item.unit}` : ''}</span>
                  ) : (
                    formatStat(item.spread)
                  )}
                </td>
                <td>
                  <span className={`status-badge ${item.coveragePct >= 99 ? 'success' : 'warning'}`}>
                    {item.coveragePct.toFixed(1)}%
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
