export type InsightSeriesInput = {
  variable: string;
  label: string;
  unit: string;
  data: { time: string; value: number | null }[];
};

export type VariableInsight = {
  variable: string;
  label: string;
  unit: string;
  totalPoints: number;
  validPoints: number;
  coveragePct: number;
  min: number;
  minTime: string;
  max: number;
  maxTime: string;
  mean: number;
  sum: number;
  spread: number;
  isPrecipitation: boolean;
};

export type ClimateInsightsSummary = {
  variables: VariableInsight[];
  highlights: string[];
};

function formatVnShortTime(iso: string): string {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return iso;
  const shifted = new Date(ms + 7 * 3600000);
  const hh = String(shifted.getUTCHours()).padStart(2, '0');
  const mi = String(shifted.getUTCMinutes()).padStart(2, '0');
  const dd = String(shifted.getUTCDate()).padStart(2, '0');
  const mm = String(shifted.getUTCMonth() + 1).padStart(2, '0');
  const yyyy = shifted.getUTCFullYear();
  return `${hh}:${mi} ${dd}/${mm}/${yyyy}`;
}

function isPrecipitationVar(code: string): boolean {
  const k = code.toLowerCase();
  return k.includes('precip') || k.includes('rain') || k.includes('snowfall') || k === 'tp';
}

function isTemperatureVar(code: string): boolean {
  const k = code.toLowerCase();
  return (k.includes('temperature') || k === 't2m') && !k.includes('dewpoint');
}

function isWindSpeedVar(code: string): boolean {
  const k = code.toLowerCase();
  return k.includes('wind_speed') || k.includes('wind_gust') || k === 'windspeed';
}

export function computeClimateInsights(seriesList: InsightSeriesInput[]): ClimateInsightsSummary {
  const variables: VariableInsight[] = [];
  const highlights: string[] = [];

  for (const s of seriesList) {
    const totalPoints = s.data.length;
    const valid = s.data.filter(
      (p): p is { time: string; value: number } => typeof p.value === 'number' && Number.isFinite(p.value),
    );
    if (!valid.length) continue;

    let minPt = valid[0];
    let maxPt = valid[0];
    let sum = 0;
    for (const pt of valid) {
      if (pt.value < minPt.value) minPt = pt;
      if (pt.value > maxPt.value) maxPt = pt;
      sum += pt.value;
    }
    const mean = sum / valid.length;
    const spread = maxPt.value - minPt.value;
    const coveragePct = totalPoints > 0 ? Math.round((valid.length / totalPoints) * 1000) / 10 : 0;
    const precip = isPrecipitationVar(s.variable);

    variables.push({
      variable: s.variable,
      label: s.label,
      unit: s.unit,
      totalPoints,
      validPoints: valid.length,
      coveragePct,
      min: minPt.value,
      minTime: minPt.time,
      max: maxPt.value,
      maxTime: maxPt.time,
      mean,
      sum,
      spread,
      isPrecipitation: precip,
    });

    const unitSuffix = s.unit ? ` ${s.unit}` : '';

    if (isTemperatureVar(s.variable)) {
      const hotCount = valid.filter(p => p.value >= 35).length;
      highlights.push(
        `${s.label}: cao nhất ${maxPt.value.toFixed(1)}${unitSuffix} (${formatVnShortTime(maxPt.time)}), thấp nhất ${minPt.value.toFixed(1)}${unitSuffix}, biên độ ${spread.toFixed(1)}${unitSuffix}${hotCount > 0 ? `, có ${hotCount} mốc nắng nóng ≥ 35°C` : ''}.`,
      );
    } else if (isPrecipitationVar(s.variable)) {
      const wetCount = valid.filter(p => p.value > 0.1).length;
      const heavyCount = valid.filter(p => p.value >= 10).length;
      if (wetCount > 0) {
        highlights.push(
          `${s.label}: tổng ${sum.toFixed(1)}${unitSuffix} qua ${wetCount} mốc có mưa, cực đại ${maxPt.value.toFixed(1)}${unitSuffix} (${formatVnShortTime(maxPt.time)})${heavyCount > 0 ? `, có ${heavyCount} mốc mưa lớn ≥ 10 mm` : ''}.`,
        );
      } else {
        highlights.push(`${s.label}: hầu như không mưa trong giai đoạn này (tổng ${sum.toFixed(1)}${unitSuffix}).`);
      }
    } else if (isWindSpeedVar(s.variable)) {
      highlights.push(
        `${s.label}: mạnh nhất ${maxPt.value.toFixed(1)}${unitSuffix} (${formatVnShortTime(maxPt.time)}), trung bình ${mean.toFixed(1)}${unitSuffix}.`,
      );
    }
  }

  if (variables.length > 0 && highlights.length === 0) {
    const first = variables[0];
    const u = first.unit ? ` ${first.unit}` : '';
    highlights.push(
      `${first.label}: dao động từ ${first.min.toFixed(1)}${u} đến ${first.max.toFixed(1)}${u} (trung bình ${first.mean.toFixed(1)}${u}).`,
    );
  }

  if (variables.length > 0) {
    const minCoverage = Math.min(...variables.map(v => v.coveragePct));
    highlights.push(
      minCoverage >= 99.5
        ? `Độ phủ dữ liệu hợp lệ đạt ${minCoverage.toFixed(0)}%, sẵn sàng cho phân tích và báo cáo.`
        : `Độ phủ dữ liệu thấp nhất đạt ${minCoverage.toFixed(1)}% — lưu ý các mốc thiếu khi diễn giải xu hướng.`,
    );
  }

  return { variables, highlights };
}
