import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowUp,
  BookOpen,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Eye,
  EyeOff,
  Loader2,
  RefreshCw,
  SquarePen,
  TrendingUp,
  X,
} from 'lucide-react';
import { api } from '../../api';
import {
  closeEraDrawer,
  getEraChartState,
  openEraDrawer,
  setEraAnomalies,
  setShowEraAnomalies,
  subscribeEraChart,
  type EraChartContext,
} from './eraChartStore';

type AnalyzeResponse = {
  context: EraChartContext;
  narrative: string;
  engine: string;
  latency_ms: number;
  suggested_questions: string[];
};

type EraStatus = {
  mode?: string;
  ml_ready?: boolean;
  llm_ready?: boolean;
  llm_model?: string;
  knowledge_cards_count?: number;
};

type MatchedCard = { id: string; title: string };
type ChatTurn = {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  matched_cards?: MatchedCard[];
  engine?: string;
  latency_ms?: number;
};
type ChatResponse = {
  reply?: string;
  matched_cards?: MatchedCard[];
  engine?: string;
  latency_ms?: number;
};

const STARTER_PROMPTS = [
  { title: 'Dự báo 3 ngày tới', prompt: 'Trong 3 ngày tới có mưa không?' },
  { title: 'Đọc hạng độ phủ A–D', prompt: 'Cách đọc độ phủ dữ liệu hạng A, B, C, D?' },
  { title: 'Tự động cập nhật & Ghim', prompt: 'Hướng dẫn bật tự động cập nhật & ghim Trang chủ?' },
  { title: 'Cảnh báo ngưỡng thời tiết', prompt: 'Cảnh báo ngưỡng thời tiết hoạt động thế nào?' },
];

const DEFAULT_SUGGESTIONS = [
  'Trong 3 ngày tới có mưa không?',
  'Cách đọc độ phủ dữ liệu?',
  'Hướng dẫn đặt cảnh báo ngưỡng?',
];

const TREND_LABELS: Record<string, string> = {
  increasing_strong: 'Tăng rõ rệt',
  increasing_slight: 'Tăng nhẹ',
  decreasing_strong: 'Giảm rõ rệt',
  decreasing_slight: 'Giảm nhẹ',
  stable: 'Ổn định',
  circular: 'Hướng góc 360°',
  insufficient_data: 'Chưa đủ mẫu',
};

function parseGridCoordinates(grid: string): { latitude: number | null; longitude: number | null } {
  const values = grid.match(/-?\d+(?:\.\d+)?/g)?.map(Number) ?? [];
  return { latitude: values[0] ?? null, longitude: values[1] ?? null };
}

function toVietnamIso(value?: string): string | undefined {
  if (!value) return undefined;
  return /(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}:00+07:00`;
}

function fmtNum(value: number | null | undefined): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(1) : '—';
}

function renderInlineMd(text: string): ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g);
  return tokens.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return <code key={idx} className="era-inline-code">{part.slice(1, -1)}</code>;
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <em key={idx}>{part.slice(1, -1)}</em>;
    }
    return part;
  });
}

function renderMarkdown(text: string): ReactNode {
  const lines = text.replace(/<[^>]*>/g, '').replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let listType: 'ul' | 'ol' | null = null;
  let listItems: ReactNode[] = [];

  const flushList = (keyPrefix: number) => {
    if (!listType || !listItems.length) return;
    blocks.push(
      listType === 'ul'
        ? <ul className="era-md-list" key={`ul-${keyPrefix}`}>{listItems}</ul>
        : <ol className="era-md-list" key={`ol-${keyPrefix}`}>{listItems}</ol>,
    );
    listType = null;
    listItems = [];
  };

  lines.forEach((raw, idx) => {
    const line = raw.trim();
    if (!line) {
      flushList(idx);
      return;
    }
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      flushList(idx);
      blocks.push(<h4 className="era-md-heading" key={`h-${idx}`}>{renderInlineMd(heading[2])}</h4>);
      return;
    }
    const ulMatch = line.match(/^(?:[-•]|\*(?!\*))\s+(.+)$/);
    if (ulMatch) {
      if (listType !== 'ul') { flushList(idx); listType = 'ul'; }
      listItems.push(<li key={`li-${idx}`}>{renderInlineMd(ulMatch[1])}</li>);
      return;
    }
    const olMatch = line.match(/^\d+[.)]\s+(.+)$/);
    if (olMatch) {
      if (listType !== 'ol') { flushList(idx); listType = 'ol'; }
      listItems.push(<li key={`li-${idx}`}>{renderInlineMd(olMatch[1])}</li>);
      return;
    }
    flushList(idx);
    blocks.push(<p key={`p-${idx}`}>{renderInlineMd(line)}</p>);
  });
  flushList(lines.length);
  return blocks;
}

const CHAT_STORAGE_KEY = 'weatherhub.era.chat.v1';
const FAB_POS_KEY = 'weatherhub.era.fab.pos.v1';

function loadFabPos(): { x: number; y: number } | null {
  try {
    const raw = localStorage.getItem(FAB_POS_KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    if (typeof p?.x === 'number' && typeof p?.y === 'number') return p;
    return null;
  } catch {
    return null;
  }
}

function loadSavedMessages(): ChatTurn[] {
  try {
    const raw = localStorage.getItem(CHAT_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(item => item && item.id !== 'welcome' && item.content).slice(-40);
  } catch {
    return [];
  }
}

function engineLabel(engine?: string): string {
  if (!engine) return '';
  return engine === 'era_llm' ? 'ERA-3B' : 'ML Core';
}

function sanitizeStreamingSlice(raw: string): string {
  let out = raw;
  const boldMatches = out.match(/\*\*/g);
  if (boldMatches && boldMatches.length % 2 === 1) {
    out = out.replace(/\*\*([^*]*)$/, '$1');
  }
  const codeMatches = out.match(/`/g);
  if (codeMatches && codeMatches.length % 2 === 1) {
    out = out.replace(/`([^`]*)$/, '$1');
  }
  return out;
}

function EraMascot({ awake, size = 30 }: { awake: boolean; size?: number }) {
  return (
    <svg
      className={`era-mascot${awake ? ' is-awake' : ' is-sleeping'}`}
      width={size}
      height={size}
      viewBox="0 0 44 38"
      fill="none"
      aria-hidden="true"
    >
      <ellipse cx="19" cy="35" rx="9" ry="1.8" fill="currentColor" opacity="0.14" />
      {awake ? (
        <g className="era-sun-group">
          <circle cx="29.5" cy="12" r="5.5" fill="#FCD34D" />
          <path
            d="M29.5 3.2v2.2M29.5 18.6v2.2M20.7 12h2.2M36.1 12h2.2M23.3 5.8l1.6 1.6M34.1 16.6l1.6 1.6M35.7 5.8l-1.6 1.6M24.9 16.6l-1.6 1.6"
            stroke="#F59E0B"
            strokeWidth="1.9"
            strokeLinecap="round"
          />
        </g>
      ) : (
        <g className="era-moon-group">
          <path
            d="M31.2 5.4a6.2 6.2 0 1 0 4.3 10.3A5 5 0 0 1 31.2 5.4Z"
            fill="#FDE68A"
            stroke="#F59E0B"
            strokeWidth="1.1"
            strokeLinejoin="round"
          />
          <circle cx="36.2" cy="6.2" r="1.1" fill="#FCD34D" />
          <text x="33.5" y="13.5" fill="#94A3B8" fontSize="6" fontWeight="700" fontFamily="sans-serif">z</text>
        </g>
      )}
      <path
        d="M11 30h16.5a6.2 6.2 0 0 0 .8-12.34A8.2 8.2 0 0 0 12.8 15a6.6 6.6 0 0 0-1.8 15Z"
        fill={awake ? '#F0FDFA' : '#EFF6FF'}
        stroke={awake ? '#5EA8A0' : '#64748B'}
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <ellipse cx="12.2" cy="24.2" rx="2.1" ry="1.15" fill="#F9A8D4" opacity="0.7" />
      <ellipse cx="26.2" cy="24.2" rx="2.1" ry="1.15" fill="#F9A8D4" opacity="0.7" />
      {awake ? (
        <>
          <circle cx="15.2" cy="21.8" r="1.45" fill="#1E3A3A" />
          <circle cx="23.2" cy="21.8" r="1.45" fill="#1E3A3A" />
          <path d="M17.4 23.8c.7 1.3 2.9 1.3 3.6 0" stroke="#1E3A3A" strokeWidth="1.5" strokeLinecap="round" />
        </>
      ) : (
        <>
          <path d="M13.7 22.2c.7.9 2.2.9 2.9 0" stroke="#334155" strokeWidth="1.5" strokeLinecap="round" />
          <path d="M21.8 22.2c.7.9 2.2.9 2.9 0" stroke="#334155" strokeWidth="1.5" strokeLinecap="round" />
          <path d="M18.2 24.4h2" stroke="#334155" strokeWidth="1.3" strokeLinecap="round" />
        </>
      )}
    </svg>
  );
}

export default function EraDrawer({ enabled = true }: { enabled?: boolean }) {
  const state = useSyncExternalStore(subscribeEraChart, getEraChartState, getEraChartState);
  const [status, setStatus] = useState<EraStatus>({});
  const [context, setContext] = useState<EraChartContext | null>(null);
  const [contextExpanded, setContextExpanded] = useState(false);
  const [suggested, setSuggested] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [messages, setMessages] = useState<ChatTurn[]>(loadSavedMessages);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [streaming, setStreaming] = useState<{ id: string; shown: number } | null>(null);
  const [copiedId, setCopiedId] = useState('');
  const [fabPos, setFabPos] = useState<{ x: number; y: number } | null>(loadFabPos);
  const [fabHovered, setFabHovered] = useState(false);
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number; moved: boolean } | null>(null);
  const sleepTimerRef = useRef<number | null>(null);
  const streamingTextRef = useRef<string>('');
  const lastHandledNonce = useRef(0);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const target = state.target;
  const activeAwake = state.drawerOpen || Boolean(target) || fabHovered;
  const [isAwake, setIsAwake] = useState(activeAwake);

  useEffect(() => {
    if (state.drawerOpen) setFabHovered(false);
  }, [state.drawerOpen]);

  useEffect(() => {
    if (sleepTimerRef.current !== null) {
      window.clearTimeout(sleepTimerRef.current);
      sleepTimerRef.current = null;
    }
    if (activeAwake) {
      setIsAwake(true);
      return;
    }
    sleepTimerRef.current = window.setTimeout(() => {
      setIsAwake(false);
      sleepTimerRef.current = null;
    }, 2000);
    return () => {
      if (sleepTimerRef.current !== null) {
        window.clearTimeout(sleepTimerRef.current);
        sleepTimerRef.current = null;
      }
    };
  }, [activeAwake]);

  useEffect(() => {
    if (!state.drawerOpen) return;
    void api<EraStatus>('/api/v1/era/status', { passive: true })
      .then(setStatus)
      .catch(() => setStatus({}));
  }, [state.drawerOpen]);

  useEffect(() => {
    setContext(null);
    setContextExpanded(false);
    setSuggested([]);
    setError('');
  }, [target?.collectionId, target?.variable, target?.start, target?.end, target?.frequency, target?.mode, target?.compareCollectionId]);

  useEffect(() => {
    try {
      localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(messages.slice(-40)));
    } catch {
      /* Storage optional */
    }
  }, [messages]);

  const pushAssistantMessage = useCallback((turn: ChatTurn) => {
    setMessages(current => [...current, turn]);
    if (turn.content.length > 16) {
      streamingTextRef.current = turn.content;
      setStreaming({ id: turn.id, shown: 0 });
    } else {
      streamingTextRef.current = '';
      setStreaming(null);
    }
  }, []);

  useEffect(() => {
    const streamId = streaming?.id;
    if (!streamId) return;
    const fullText = streamingTextRef.current;
    const total = fullText.length;
    if (!total) {
      setStreaming(null);
      return;
    }
    const baseStep = total <= 180 ? 2 : total <= 500 ? 3 : 5;
    const timer = window.setInterval(() => {
      setStreaming(prev => {
        if (!prev || prev.id !== streamId) return prev;
        const next = Math.min(total, prev.shown + baseStep);
        if (next >= total) {
          window.clearInterval(timer);
          return null;
        }
        return { id: streamId, shown: next };
      });
    }, 28);
    return () => window.clearInterval(timer);
  }, [streaming?.id]);

  useEffect(() => {
    if (state.drawerOpen) {
      messagesEndRef.current?.scrollIntoView({ behavior: streaming ? 'auto' : 'smooth', block: 'end' });
    }
  }, [messages, sending, loading, state.drawerOpen, streaming?.shown]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 128)}px`;
  }, [input]);

  const analyze = useCallback(async () => {
    if (!target) return;
    const coords = parseGridCoordinates(target.grid);
    const compareCoords = target.compareGrid ? parseGridCoordinates(target.compareGrid) : null;
    const isCompare = target.mode === 'compare' && Boolean(target.compareCollectionId);
    setLoading(true);
    setError('');
    try {
      const result = await api<AnalyzeResponse>('/api/v1/era/analyze-chart', {
        method: 'POST',
        body: JSON.stringify({
          collection_id: target.collectionId,
          variable: target.variable,
          latitude: coords.latitude,
          longitude: coords.longitude,
          start: toVietnamIso(target.start),
          end: toVietnamIso(target.end),
          frequency: target.frequency,
          aggregation: target.aggregation,
          mode: isCompare ? 'compare' : 'single',
          ...(isCompare
            ? {
                compare_collection_id: target.compareCollectionId,
                compare_latitude: compareCoords?.latitude ?? null,
                compare_longitude: compareCoords?.longitude ?? null,
              }
            : {}),
        }),
      });
      setContext(result.context);
      setSuggested(result.suggested_questions || []);
      setEraAnomalies(target.variable, result.context.anomalies || [], true);
      if (result.narrative) {
        pushAssistantMessage({
          id: `analyze-${Date.now()}`,
          role: 'assistant',
          content: result.narrative,
          engine: result.engine,
          latency_ms: result.latency_ms,
        });
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Không thể phân tích biểu đồ.');
    } finally {
      setLoading(false);
    }
  }, [pushAssistantMessage, target]);

  useEffect(() => {
    if (state.drawerOpen && state.autoAnalyzeNonce > lastHandledNonce.current && target) {
      lastHandledNonce.current = state.autoAnalyzeNonce;
      void analyze();
    }
  }, [analyze, state.autoAnalyzeNonce, state.drawerOpen, target]);

  const suggestions = useMemo(
    () => (suggested.length ? suggested : DEFAULT_SUGGESTIONS),
    [suggested],
  );

  const sendMessage = useCallback(
    async (text: string) => {
      const clean = text.trim();
      if (!clean || sending) return;
      const userTurn: ChatTurn = { id: `user-${Date.now()}`, role: 'user', content: clean };
      setStreaming(null);
      setMessages(current => [...current, userTurn]);
      setInput('');
      setSending(true);
      try {
        const targetCoords = target ? parseGridCoordinates(target.grid) : null;
        const result = await api<ChatResponse>('/api/v1/era/chat', {
          method: 'POST',
          body: JSON.stringify({
            message: clean,
            history: [...messages, userTurn].slice(-6).map(t => ({ role: t.role, content: t.content })),
            chart_context: context,
            latitude: targetCoords?.latitude ?? null,
            longitude: targetCoords?.longitude ?? null,
            place_name: target?.placeTitle ?? null,
          }),
        });
        pushAssistantMessage({
          id: `era-${Date.now()}`,
          role: 'assistant',
          content: result.reply || 'ERA chưa có phản hồi phù hợp.',
          matched_cards: result.matched_cards,
          engine: result.engine,
          latency_ms: result.latency_ms,
        });
      } catch (reason) {
        pushAssistantMessage({
          id: `err-${Date.now()}`,
          role: 'assistant',
          content: reason instanceof Error ? reason.message : 'Không thể kết nối ERA.',
        });
      } finally {
        setSending(false);
      }
    },
    [context, messages, pushAssistantMessage, sending, target],
  );

  const copyMessage = useCallback(async (turn: ChatTurn) => {
    try {
      await navigator.clipboard.writeText(turn.content);
      setCopiedId(turn.id);
      window.setTimeout(() => setCopiedId(prev => (prev === turn.id ? '' : prev)), 1800);
    } catch {
      /* Clipboard unavailable */
    }
  }, []);

  const resetChat = useCallback(() => {
    setStreaming(null);
    streamingTextRef.current = '';
    setMessages([]);
    setError('');
    try { localStorage.removeItem(CHAT_STORAGE_KEY); } catch { /* ignore */ }
  }, []);

  const handleTextareaKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void sendMessage(input);
    }
  };

  useEffect(() => {
    if (!state.drawerOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeEraDrawer();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [state.drawerOpen]);

  if (!enabled) return null;

  const isHybrid = status.mode === 'hybrid';
  const gradeTone =
    context?.quality.grade === 'A' || context?.quality.grade === 'B'
      ? 'ok'
      : context?.quality.grade === 'C'
        ? 'warn'
        : 'danger';

  return (
    <>
      <button
        className={`era-fab${isAwake ? ' is-awake' : ' is-sleeping'}`}
        type="button"
        aria-label="Mở trợ lý AI ERA"
        title={isAwake ? 'ERA đã sẵn sàng phân tích (kéo để di chuyển)' : 'Trợ lý AI Khí tượng ERA (kéo để di chuyển)'}
        style={fabPos ? { left: fabPos.x, top: fabPos.y, right: 'auto', bottom: 'auto' } : undefined}
        onMouseEnter={() => setFabHovered(true)}
        onMouseLeave={() => setFabHovered(false)}
        onFocus={() => setFabHovered(true)}
        onBlur={() => setFabHovered(false)}
        onPointerDown={event => {
          if (event.button !== 0) return;
          const rect = event.currentTarget.getBoundingClientRect();
          event.currentTarget.setPointerCapture(event.pointerId);
          dragRef.current = {
            startX: event.clientX,
            startY: event.clientY,
            origX: rect.left,
            origY: rect.top,
            moved: false,
          };
        }}
        onPointerMove={event => {
          const d = dragRef.current;
          if (!d) return;
          const dx = event.clientX - d.startX;
          const dy = event.clientY - d.startY;
          if (!d.moved && Math.hypot(dx, dy) < 6) return;
          d.moved = true;
          const size = 84;
          const nextX = Math.max(8, Math.min(window.innerWidth - size, d.origX + dx));
          const nextY = Math.max(8, Math.min(window.innerHeight - size, d.origY + dy));
          setFabPos({ x: nextX, y: nextY });
        }}
        onPointerUp={event => {
          const d = dragRef.current;
          dragRef.current = null;
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            event.currentTarget.releasePointerCapture(event.pointerId);
          }
          if (d?.moved && fabPos) {
            try { localStorage.setItem(FAB_POS_KEY, JSON.stringify(fabPos)); } catch { /* ignore */ }
            return;
          }
          if (!d?.moved) openEraDrawer(false);
        }}
      >
        <EraMascot awake={isAwake} size={72} />
      </button>

      {state.drawerOpen && (
        <>
          <div className="era-drawer-backdrop" onClick={closeEraDrawer} aria-hidden="true" />
          <aside
            className="era-drawer era-agent-shell"
            role="dialog"
            aria-modal="true"
            aria-label="Trợ lý AI Khí tượng ERA"
          >
            <header className="era-drawer-header era-header-compact">
              <div className="era-header-brand">
                <span className={`era-badge${isAwake ? ' is-awake' : ''}`} aria-hidden="true">
                  <EraMascot awake={isAwake} size={36} />
                </span>
                <strong className="era-header-title">ERA</strong>
                <span className={`era-status${isHybrid ? ' hybrid' : ''}`}>
                  <span className="era-status-dot" aria-hidden="true" />
                  {isHybrid ? 'ERA-3B cục bộ' : 'ERA ML Core'}
                </span>
              </div>
              <div className="era-header-actions">
                {messages.length > 0 && (
                  <button
                    type="button"
                    className="icon-button"
                    aria-label="Cuộc trò chuyện mới"
                    title="Cuộc trò chuyện mới"
                    onClick={resetChat}
                  >
                    <SquarePen size={15} aria-hidden="true" />
                  </button>
                )}
                <button
                  type="button"
                  className="icon-button"
                  aria-label="Đóng trợ lý ERA"
                  title="Đóng (Esc)"
                  onClick={closeEraDrawer}
                >
                  <X size={17} aria-hidden="true" />
                </button>
              </div>
            </header>

            {target && (
              <div className="era-context-strip">
                <div className="era-context-bar">
                  <button
                    type="button"
                    className="era-context-summary"
                    onClick={() => context && setContextExpanded(prev => !prev)}
                    disabled={!context}
                    title={context ? 'Bấm để xem/thu gọn chỉ số ML' : undefined}
                  >
                    <span className="era-context-place">
                      {target.mode === 'compare' && target.comparePlaceTitle
                        ? `${target.placeTitle || 'Trạm A'} vs ${target.comparePlaceTitle}`
                        : (target.placeTitle || 'Trạm quan trắc')}
                    </span>
                    <span className="era-context-sep">·</span>
                    <span className="era-context-var">{target.variableLabel}</span>
                    {context && (
                      <span className={`era-kpi-pill tone-${gradeTone}`}>
                        {context.quality.grade} · {context.quality.coverage_pct.toFixed(0)}%
                      </span>
                    )}
                    {context && (contextExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />)}
                  </button>
                  <button
                    type="button"
                    className="button era-analyze-btn"
                    onClick={() => void analyze()}
                    disabled={loading}
                  >
                    {loading ? <RefreshCw size={13} className="spin-icon" aria-hidden="true" /> : <Activity size={13} aria-hidden="true" />}
                    <span>{loading ? 'Đang chạy…' : 'Phân tích'}</span>
                  </button>
                </div>

                {error && <p className="error era-inline-err" role="alert">{error}</p>}

                {context && contextExpanded && (
                  <div className="era-context-details">
                    <div className="era-kpis">
                      <span className="era-kpi-pill">
                        <TrendingUp size={12} aria-hidden="true" />
                        {TREND_LABELS[context.trend.direction] || context.trend.direction}
                      </span>
                      <span className={`era-kpi-pill${context.anomalies.length ? ' tone-warn' : ''}`}>
                        <AlertTriangle size={12} aria-hidden="true" />
                        {context.anomalies.length} bất thường
                      </span>
                      {context.anomalies.length > 0 && (
                        <button
                          type="button"
                          className={`era-kpi-pill era-kpi-btn${state.showAnomalies ? ' active' : ''}`}
                          onClick={() => setShowEraAnomalies(!state.showAnomalies)}
                        >
                          {state.showAnomalies ? <Eye size={12} /> : <EyeOff size={12} />}
                          <span>{state.showAnomalies ? 'Đang chấm đỏ' : 'Hiện chấm đỏ'}</span>
                        </button>
                      )}
                    </div>
                    {context.comparison && (
                      <div className="era-forecast">
                        <Activity size={13} aria-hidden="true" />
                        <span>
                          {context.comparison.summary_vi}
                          {context.comparison.correlation_r != null ? ` · r = ${context.comparison.correlation_r.toFixed(2)}` : ''}
                        </span>
                      </div>
                    )}
                    {context.ml_forecast_24h?.available && (
                      <div className="era-forecast">
                        <BookOpen size={13} aria-hidden="true" />
                        <span>
                          Dự báo ML 24h:{' '}
                          <strong>
                            {fmtNum(context.ml_forecast_24h.next_24h_min)} – {fmtNum(context.ml_forecast_24h.next_24h_max)}
                            {context.unit ? ` ${context.unit}` : ''}
                          </strong>
                          {context.ml_forecast_24h.peak_time_vn ? ` · đỉnh ${context.ml_forecast_24h.peak_time_vn}` : ''}
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            <div className="era-agent-body">
              <section className="era-agent-stream" aria-live="polite">
                {messages.length === 0 && !loading && !sending ? (
                  <div className="era-welcome">
                    <EraMascot awake size={68} />
                    <h3>Xin chào, mình là ERA</h3>
                    <p className="muted">
                      Trợ lý khí tượng tự huấn luyện của Weather-Hub — sẵn sàng phân tích biểu đồ, phát hiện bất thường và xem dự báo 7 ngày.
                    </p>
                    <div className="era-starter-grid">
                      {STARTER_PROMPTS.map(item => (
                        <button
                          key={item.title}
                          type="button"
                          className="era-starter-card"
                          onClick={() => void sendMessage(item.prompt)}
                        >
                          <strong>{item.title}</strong>
                          <span>{item.prompt}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  <>
                    {messages.map(msg => {
                      if (msg.role === 'user') {
                        return (
                          <div className="era-turn era-turn-user" key={msg.id}>
                            <div className="era-user-bubble">{msg.content}</div>
                          </div>
                        );
                      }
                      const isStreamingThis = streaming?.id === msg.id && streaming.shown < msg.content.length;
                      const visibleContent = isStreamingThis
                        ? sanitizeStreamingSlice(msg.content.slice(0, streaming.shown))
                        : msg.content;
                      return (
                        <article className="era-turn era-turn-agent" key={msg.id}>
                          <div className="era-agent-avatar" aria-hidden="true">
                            <EraMascot awake size={26} />
                          </div>
                          <div className="era-agent-col">
                            <div className={`era-agent-prose${isStreamingThis ? ' is-streaming' : ''}`}>
                              {renderMarkdown(visibleContent)}
                            </div>
                            <div className="era-agent-footer">
                              {isStreamingThis ? (
                                <button
                                  type="button"
                                  className="era-skip-stream-btn"
                                  onClick={() => setStreaming(null)}
                                >
                                  Hiện ngay
                                </button>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    className="era-copy-btn"
                                    onClick={() => void copyMessage(msg)}
                                    aria-label="Sao chép"
                                    title="Sao chép câu trả lời"
                                  >
                                    {copiedId === msg.id ? <Check size={13} /> : <Copy size={13} />}
                                  </button>
                                  {msg.engine && (
                                    <span className="era-engine-tag">
                                      {engineLabel(msg.engine)}
                                      {msg.latency_ms ? ` · ${msg.latency_ms < 1000 ? `${msg.latency_ms}ms` : `${(msg.latency_ms / 1000).toFixed(1)}s`}` : ''}
                                    </span>
                                  )}
                                  {msg.matched_cards?.map(card => (
                                    <button
                                      type="button"
                                      className="era-card-badge"
                                      key={card.id}
                                      disabled={sending}
                                      title={`Hỏi nhanh về ${card.title}`}
                                      onClick={() => void sendMessage(`Giải thích chi tiết về ${card.title}`)}
                                    >
                                      {card.title}
                                    </button>
                                  ))}
                                </>
                              )}
                            </div>
                          </div>
                        </article>
                      );
                    })}
                  </>
                )}

                {(sending || loading) && (
                  <div className="era-turn era-turn-agent era-agent-working">
                    <div className="era-agent-avatar" aria-hidden="true">
                      <EraMascot awake size={26} />
                    </div>
                    <div className="era-working-pill">
                      <Loader2 size={14} className="spin-icon" aria-hidden="true" />
                      <span>{loading ? 'Đang chạy ML Core phân tích biểu đồ…' : isHybrid ? 'ERA-3B đang suy luận…' : 'ERA đang tổng hợp…'}</span>
                    </div>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </section>

              <footer className="era-composer-dock">
                {messages.length > 0 && (
                  <div className="era-quick-row" aria-label="Gợi ý nhanh">
                    {suggestions.slice(0, 3).map(question => (
                      <button
                        type="button"
                        key={question}
                        className="era-quick-chip"
                        disabled={sending}
                        onClick={() => void sendMessage(question)}
                      >
                        {question}
                      </button>
                    ))}
                  </div>
                )}

                <form
                  className="era-composer-box"
                  onSubmit={event => {
                    event.preventDefault();
                    void sendMessage(input);
                  }}
                >
                  <textarea
                    ref={textareaRef}
                    rows={1}
                    value={input}
                    onChange={event => setInput(event.target.value)}
                    onKeyDown={handleTextareaKeyDown}
                    placeholder="Nhắn cho ERA… (Shift+Enter để xuống dòng)"
                    aria-label="Câu hỏi cho ERA"
                    disabled={sending}
                  />
                  <button
                    type="submit"
                    className="era-composer-send"
                    aria-label="Gửi tin nhắn"
                    disabled={sending || !input.trim()}
                  >
                    <ArrowUp size={17} aria-hidden="true" />
                  </button>
                </form>
                <p className="era-composer-hint">ERA sử dụng dữ liệu trên Weather-Hub · Enter để gửi</p>
              </footer>
            </div>
          </aside>
        </>
      )}
    </>
  );
}
