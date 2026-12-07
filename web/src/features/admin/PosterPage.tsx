import { useEffect, useRef, useState } from 'react';
import { ImagePlus, Moon, Move, Plus, RotateCcw, Save, Sun, Trash2, Upload, ZoomIn, ZoomOut } from 'lucide-react';
import { api } from '../../api';
import { PageSkeleton } from '../../Skeleton';
import { toast } from '../../Toast';
import {
  DEFAULT_DARK_POSTER,
  DEFAULT_LIGHT_POSTER,
  DEFAULT_POSTER_TRANSFORM,
  clamp,
  normalizeTransform,
  posterImageStyle,
  posterOverlayGradient,
  resolvePosterAsset,
  type PosterCard,
  type PosterConfig,
  type PosterThemeMode,
  type PosterTransform,
} from '../posterShared';

type AdminPoster = {
  image_url: string;
  dark_image_url: string;
  light_transform: PosterTransform;
  dark_transform: PosterTransform;
  transition_seconds: number;
  cards: PosterCard[];
};

const endpoint = '/api/v1/auth/admin/poster';
const fresh = (): PosterCard => ({ id: crypto.randomUUID().replaceAll('-', '').slice(0, 16), title: '', subtitle: '', duration_seconds: 8 });
const hydrate = (data: PosterConfig): AdminPoster => ({
  image_url: data.image_url || DEFAULT_LIGHT_POSTER,
  dark_image_url: data.dark_image_url || DEFAULT_DARK_POSTER,
  light_transform: normalizeTransform(data.light_transform),
  dark_transform: normalizeTransform(data.dark_transform),
  transition_seconds: data.transition_seconds ?? 0.75,
  cards: data.cards || [],
});

type PosterPageProps = {
  theme?: string;
  onThemeChange?: (next: string) => void;
};

export function PosterPage({ theme, onThemeChange }: PosterPageProps = {}) {
  const [poster, setPoster] = useState<AdminPoster | null>(null);
  const [savedSnapshot, setSavedSnapshot] = useState<string>('');
  const [previewIndex, setPreviewIndex] = useState(0);
  const [localTheme, setLocalTheme] = useState<PosterThemeMode>(() =>
    (theme === 'dark' || document.documentElement.dataset.theme === 'dark') ? 'dark' : 'light',
  );
  const previewTheme: PosterThemeMode = theme ? (theme === 'dark' ? 'dark' : 'light') : localTheme;
  const setPreviewTheme = (next: PosterThemeMode) => {
    setLocalTheme(next);
    onThemeChange?.(next);
  };
  const [dragging, setDragging] = useState(false);
  const [dragSlot, setDragSlot] = useState<PosterThemeMode | null>(null);
  const [uploadingSlot, setUploadingSlot] = useState<PosterThemeMode | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const dragOrigin = useRef<{ x: number; y: number; posX: number; posY: number; width: number; height: number } | null>(null);

  useEffect(() => {
    api<PosterConfig>(endpoint)
      .then(data => {
        const next = hydrate(data);
        setPoster(next);
        setSavedSnapshot(JSON.stringify(next));
      })
      .catch(e => setError(e.message));
  }, []);

  const updateCard = (index: number, value: Partial<PosterCard>) =>
    setPoster(current => current && ({ ...current, cards: current.cards.map((card, i) => i === index ? { ...card, ...value } : card) }));

  const updateTransform = (slot: PosterThemeMode, patch: Partial<PosterTransform>) =>
    setPoster(current => {
      if (!current) return current;
      const key = slot === 'dark' ? 'dark_transform' : 'light_transform';
      return { ...current, [key]: normalizeTransform({ ...current[key], ...patch }) };
    });

  async function upload(slot: PosterThemeMode, file?: File) {
    if (!file || !poster) return;
    setBusy(true); setUploadingSlot(slot); setError('');
    try {
      const response = await api<{ image_url: string }>(`${endpoint}/image`, {
        method: 'POST',
        headers: { 'Content-Type': file.type },
        body: await file.arrayBuffer(),
      });
      setPoster(current => current && (slot === 'dark'
        ? { ...current, dark_image_url: response.image_url, dark_transform: { ...DEFAULT_POSTER_TRANSFORM } }
        : { ...current, image_url: response.image_url, light_transform: { ...DEFAULT_POSTER_TRANSFORM } }));
      setPreviewTheme(slot);
      const label = slot === 'dark' ? 'giao diện tối' : 'giao diện sáng';
      toast.info(`Đã tải ảnh nền ${label} mới. Nhấn «Lưu cấu hình poster» để áp dụng.`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      setUploadingSlot(null);
    }
  }

  function resetSlot(slot: PosterThemeMode) {
    setPoster(current => current && (slot === 'dark'
      ? { ...current, dark_image_url: DEFAULT_DARK_POSTER, dark_transform: { ...DEFAULT_POSTER_TRANSFORM } }
      : { ...current, image_url: DEFAULT_LIGHT_POSTER, light_transform: { ...DEFAULT_POSTER_TRANSFORM } }));
    setPreviewTheme(slot);
    toast.info(`Đã khôi phục ảnh mặc định cho ${slot === 'dark' ? 'giao diện tối' : 'giao diện sáng'}. Nhấn «Lưu cấu hình poster» để áp dụng.`);
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!poster) return;
    setBusy(true); setError('');
    try {
      const updated = hydrate(await api<PosterConfig>(endpoint, { method: 'PUT', body: JSON.stringify(poster) }));
      setPoster(updated);
      setSavedSnapshot(JSON.stringify(updated));
      toast.success('Đã lưu cấu hình poster.');
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const dirty = Boolean(poster && savedSnapshot && JSON.stringify(poster) !== savedSnapshot);

  const safePreviewIndex = poster ? Math.min(previewIndex, Math.max(0, poster.cards.length - 1)) : 0;
  const activeCard = poster?.cards[safePreviewIndex];
  const activeTransform = poster
    ? (previewTheme === 'dark' ? poster.dark_transform : poster.light_transform)
    : DEFAULT_POSTER_TRANSFORM;
  const activePreviewImage = poster
    ? resolvePosterAsset(previewTheme === 'dark' ? poster.dark_image_url : poster.image_url, previewTheme)
    : resolvePosterAsset(DEFAULT_LIGHT_POSTER, 'light');
  const previewOverlay = posterOverlayGradient(previewTheme);
  const isDefaultTransform =
    Math.abs(activeTransform.zoom - DEFAULT_POSTER_TRANSFORM.zoom) < 0.001 &&
    Math.abs(activeTransform.position_x - DEFAULT_POSTER_TRANSFORM.position_x) < 0.1 &&
    Math.abs(activeTransform.position_y - DEFAULT_POSTER_TRANSFORM.position_y) < 0.1;

  function onPreviewPointerDown(event: React.PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || !poster) return;
    const rect = event.currentTarget.getBoundingClientRect();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragOrigin.current = {
      x: event.clientX,
      y: event.clientY,
      posX: activeTransform.position_x,
      posY: activeTransform.position_y,
      width: Math.max(rect.width, 1),
      height: Math.max(rect.height, 1),
    };
    setDragging(true);
  }

  function onPreviewPointerMove(event: React.PointerEvent<HTMLDivElement>) {
    if (!dragOrigin.current) return;
    const dx = event.clientX - dragOrigin.current.x;
    const dy = event.clientY - dragOrigin.current.y;
    const sensitivity = 100 / Math.max(activeTransform.zoom, 0.8);
    const nextX = Math.round(clamp(dragOrigin.current.posX - (dx / dragOrigin.current.width) * sensitivity, 0, 100) * 10) / 10;
    const nextY = Math.round(clamp(dragOrigin.current.posY - (dy / dragOrigin.current.height) * sensitivity, 0, 100) * 10) / 10;
    updateTransform(previewTheme, { position_x: nextX, position_y: nextY });
  }

  function onPreviewPointerUp(event: React.PointerEvent<HTMLDivElement>) {
    if (!dragOrigin.current) return;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    dragOrigin.current = null;
    setDragging(false);
  }

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {!poster ? (!error && <PageSkeleton label="Đang tải cấu hình poster…" />) : (
        <form className="stack" onSubmit={save}>
          <div className="poster-preview-block">
            <div className="section-heading poster-preview-head">
              <div>
                <h2>Xem trước trực tiếp (1:1 Trang chủ)</h2>
                <p className="muted">Kéo trực tiếp trên khung ảnh hoặc dùng thanh thu phóng bên dưới để căn góc hiển thị.</p>
              </div>
              <div className="toolbar">
                <div className="segmented" role="tablist" aria-label="Chọn giao diện xem trước">
                  <button type="button" aria-pressed={previewTheme === 'light'} onClick={() => setPreviewTheme('light')}>
                    <Sun size={14} aria-hidden="true" /> Giao diện sáng
                  </button>
                  <button type="button" aria-pressed={previewTheme === 'dark'} onClick={() => setPreviewTheme('dark')}>
                    <Moon size={14} aria-hidden="true" /> Giao diện tối
                  </button>
                </div>
                {poster.cards.length > 1 && (
                  <div className="segmented" role="tablist" aria-label="Chọn thẻ xem trước">
                    {poster.cards.map((card, i) => (
                      <button key={card.id} type="button" aria-pressed={safePreviewIndex === i} onClick={() => setPreviewIndex(i)}>
                        Thẻ {i + 1}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div
              className={`home-hero poster-admin-stage ${previewTheme === 'dark' ? 'home-hero-dark' : 'home-hero-light'}${dragging ? ' dragging' : ''}`}
              onPointerDown={onPreviewPointerDown}
              onPointerMove={onPreviewPointerMove}
              onPointerUp={onPreviewPointerUp}
              onPointerCancel={onPreviewPointerUp}
              title="Giữ và kéo chuột để căn chỉnh vị trí ảnh nền"
            >
              <div className="home-hero-media" aria-hidden="true">
                <img className="home-hero-img" src={activePreviewImage} alt="" style={posterImageStyle(activeTransform)} draggable={false} />
                <div className="home-hero-scrim" style={{ backgroundImage: previewOverlay }} />
              </div>
              <div className="home-hero-content poster-stage-content">
                <div className="home-hero-copy">
                  <h1>{activeCard?.title || 'Chưa có tiêu đề lớn'}</h1>
                  <p>{activeCard?.subtitle || 'Chưa có mô tả ngắn cho thẻ này.'}</p>
                </div>
                <div className="toolbar" aria-hidden="true">
                  <span className="button">Bắt đầu thu thập</span>
                  <span className="button home-hero-secondary">Mở kho dữ liệu</span>
                </div>
              </div>
              <span className="poster-drag-hint" aria-hidden="true">
                <Move size={13} /> Kéo ảnh để căn góc · {Math.round(activeTransform.zoom * 100)}%
              </span>
            </div>

            <div className="poster-transform-bar" aria-label="Tùy chỉnh thu phóng và vị trí ảnh">
              <div className="poster-control-group poster-zoom-control">
                <span className="poster-control-label">
                  Thu phóng ({previewTheme === 'dark' ? 'Tối' : 'Sáng'})
                  <strong>{Math.round(activeTransform.zoom * 100)}%</strong>
                </span>
                <div className="poster-slider-row">
                  <button
                    type="button"
                    className="icon-button poster-step-btn"
                    aria-label="Thu nhỏ ảnh"
                    disabled={activeTransform.zoom <= 0.8}
                    onClick={() => updateTransform(previewTheme, { zoom: Math.round((activeTransform.zoom - 0.05) * 100) / 100 })}
                  >
                    <ZoomOut size={15} aria-hidden="true" />
                  </button>
                  <input
                    type="range"
                    min="0.8"
                    max="2.5"
                    step="0.05"
                    value={activeTransform.zoom}
                    aria-label="Tỉ lệ thu phóng ảnh nền"
                    onChange={e => updateTransform(previewTheme, { zoom: Number(e.target.value) })}
                  />
                  <button
                    type="button"
                    className="icon-button poster-step-btn"
                    aria-label="Phóng to ảnh"
                    disabled={activeTransform.zoom >= 2.5}
                    onClick={() => updateTransform(previewTheme, { zoom: Math.round((activeTransform.zoom + 0.05) * 100) / 100 })}
                  >
                    <ZoomIn size={15} aria-hidden="true" />
                  </button>
                </div>
              </div>

              <label className="poster-control-group">
                <span className="poster-control-label">Vị trí ngang (X) <strong>{Math.round(activeTransform.position_x)}%</strong></span>
                <input
                  type="range"
                  min="0"
                  max="100"
                  step="1"
                  value={activeTransform.position_x}
                  onChange={e => updateTransform(previewTheme, { position_x: Number(e.target.value) })}
                />
              </label>

              <label className="poster-control-group">
                <span className="poster-control-label">Vị trí dọc (Y) <strong>{Math.round(activeTransform.position_y)}%</strong></span>
                <input
                  type="range"
                  min="0"
                  max="100"
                  step="1"
                  value={activeTransform.position_y}
                  onChange={e => updateTransform(previewTheme, { position_y: Number(e.target.value) })}
                />
              </label>

              <button
                type="button"
                className="button secondary poster-reset-btn"
                disabled={isDefaultTransform}
                onClick={() => updateTransform(previewTheme, { ...DEFAULT_POSTER_TRANSFORM })}
              >
                <RotateCcw size={14} aria-hidden="true" />
                <span>Đặt lại góc nhìn</span>
              </button>
            </div>
          </div>

          <div className="poster-workspace">
            <section className="panel">
              <div className="section-heading">
                <div>
                  <h2>Ảnh nền Poster</h2>
                  <p className="muted">Hỗ trợ PNG, JPG hoặc WebP · tối đa 5 MB mỗi ảnh.</p>
                </div>
                <ImagePlus size={18} className="muted" aria-hidden="true" />
              </div>

              <div className="stack">
                <div
                  className={`poster-theme-slot${previewTheme === 'light' ? ' active' : ''}`}
                  onClick={() => setPreviewTheme('light')}
                >
                  <div className="poster-slot-head">
                    <span className="poster-slot-label"><Sun size={15} aria-hidden="true" /> Ảnh giao diện sáng</span>
                    <button
                      type="button"
                      className="var-action-pill"
                      disabled={busy || (poster.image_url === DEFAULT_LIGHT_POSTER && poster.light_transform.zoom === 1 && poster.light_transform.position_x === 100 && poster.light_transform.position_y === 50)}
                      onClick={e => { e.stopPropagation(); resetSlot('light'); }}
                    >
                      <RotateCcw size={12} aria-hidden="true" /> Mặc định
                    </button>
                  </div>
                  <label
                    className={`poster-upload-zone${dragSlot === 'light' ? ' drag-over' : ''}${busy ? ' disabled' : ''}`}
                    onDragOver={e => { e.preventDefault(); if (!busy) setDragSlot('light'); }}
                    onDragLeave={() => setDragSlot(current => (current === 'light' ? null : current))}
                    onDrop={e => {
                      e.preventDefault();
                      setDragSlot(null);
                      if (!busy) void upload('light', e.dataTransfer.files?.[0]);
                    }}
                  >
                    <input
                      className="sr-only"
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      disabled={busy}
                      onChange={e => { void upload('light', e.target.files?.[0]); e.target.value = ''; }}
                    />
                    <span className="poster-upload-icon" aria-hidden="true"><Upload size={16} /></span>
                    <span className="poster-upload-copy">
                      <strong>{uploadingSlot === 'light' ? 'Đang tải ảnh lên…' : 'Chọn ảnh hoặc kéo thả vào đây'}</strong>
                      <small>{poster.image_url === DEFAULT_LIGHT_POSTER ? 'Đang dùng ảnh mặc định · PNG, JPG, WebP ≤ 5 MB' : 'Đang dùng ảnh tùy chỉnh · Bấm để thay ảnh khác'}</small>
                    </span>
                    <span className="poster-upload-pill">Chọn ảnh</span>
                  </label>
                  <div className="poster-thumb-frame">
                    <img
                      className="poster-admin-preview"
                      src={resolvePosterAsset(poster.image_url, 'light')}
                      style={posterImageStyle(poster.light_transform)}
                      alt="Xem trước ảnh nền giao diện sáng"
                    />
                  </div>
                </div>

                <div
                  className={`poster-theme-slot${previewTheme === 'dark' ? ' active' : ''}`}
                  onClick={() => setPreviewTheme('dark')}
                >
                  <div className="poster-slot-head">
                    <span className="poster-slot-label"><Moon size={15} aria-hidden="true" /> Ảnh giao diện tối</span>
                    <button
                      type="button"
                      className="var-action-pill"
                      disabled={busy || (poster.dark_image_url === DEFAULT_DARK_POSTER && poster.dark_transform.zoom === 1 && poster.dark_transform.position_x === 100 && poster.dark_transform.position_y === 50)}
                      onClick={e => { e.stopPropagation(); resetSlot('dark'); }}
                    >
                      <RotateCcw size={12} aria-hidden="true" /> Mặc định
                    </button>
                  </div>
                  <label
                    className={`poster-upload-zone${dragSlot === 'dark' ? ' drag-over' : ''}${busy ? ' disabled' : ''}`}
                    onDragOver={e => { e.preventDefault(); if (!busy) setDragSlot('dark'); }}
                    onDragLeave={() => setDragSlot(current => (current === 'dark' ? null : current))}
                    onDrop={e => {
                      e.preventDefault();
                      setDragSlot(null);
                      if (!busy) void upload('dark', e.dataTransfer.files?.[0]);
                    }}
                  >
                    <input
                      className="sr-only"
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      disabled={busy}
                      onChange={e => { void upload('dark', e.target.files?.[0]); e.target.value = ''; }}
                    />
                    <span className="poster-upload-icon" aria-hidden="true"><Upload size={16} /></span>
                    <span className="poster-upload-copy">
                      <strong>{uploadingSlot === 'dark' ? 'Đang tải ảnh lên…' : 'Chọn ảnh hoặc kéo thả vào đây'}</strong>
                      <small>{poster.dark_image_url === DEFAULT_DARK_POSTER ? 'Đang dùng ảnh mặc định · PNG, JPG, WebP ≤ 5 MB' : 'Đang dùng ảnh tùy chỉnh · Bấm để thay ảnh khác'}</small>
                    </span>
                    <span className="poster-upload-pill">Chọn ảnh</span>
                  </label>
                  <div className="poster-thumb-frame poster-thumb-dark">
                    <img
                      className="poster-admin-preview"
                      src={resolvePosterAsset(poster.dark_image_url, 'dark')}
                      style={posterImageStyle(poster.dark_transform)}
                      alt="Xem trước ảnh nền giao diện tối"
                    />
                  </div>
                </div>
              </div>
            </section>

            <section className="panel">
              <div className="section-heading">
                <div>
                  <h2>Nội dung luân phiên ({poster.cards.length}/12)</h2>
                  <p className="muted">Thời gian chuyển mượt mặc định 0,75 giây.</p>
                </div>
                <button className="button secondary" type="button" disabled={poster.cards.length >= 12} onClick={() => { const next = [...poster.cards, fresh()]; setPoster({ ...poster, cards: next }); setPreviewIndex(next.length - 1); }}>
                  <Plus size={15} aria-hidden="true" /><span>Thêm thẻ</span>
                </button>
              </div>
              <div className="stack">
                {poster.cards.map((card, i) => (
                  <fieldset className="poster-card-editor" key={card.id} onFocus={() => setPreviewIndex(i)}>
                    <legend>Thẻ {i + 1}</legend>
                    <div className="section-heading">
                      <span className="muted">Hiển thị {card.duration_seconds} giây</span>
                      <button className="button danger" type="button" disabled={poster.cards.length <= 1} onClick={() => setPoster({ ...poster, cards: poster.cards.filter((_, n) => n !== i) })}>
                        <Trash2 size={14} aria-hidden="true" /><span>Xóa thẻ</span>
                      </button>
                    </div>
                    <label className="field">Câu lớn <input maxLength={180} value={card.title} onChange={e => updateCard(i, { title: e.target.value })} placeholder="Tiêu đề nổi bật trên poster" /></label>
                    <label className="field">Câu nhỏ <textarea maxLength={500} value={card.subtitle} onChange={e => updateCard(i, { subtitle: e.target.value })} placeholder="Dòng giải thích ngắn gọn" /></label>
                    <label className="field">Thời gian hiển thị (giây) <input type="number" min="1" max="120" step="0.5" value={card.duration_seconds} onChange={e => updateCard(i, { duration_seconds: Number(e.target.value) })} /></label>
                  </fieldset>
                ))}
              </div>
            </section>
          </div>

          <div className="toolbar poster-save-bar">
            <button className="button" disabled={busy}>
              <Save size={16} aria-hidden="true" /><span>{busy ? 'Đang lưu…' : 'Lưu cấu hình poster'}</span>
            </button>
            {dirty && <span className="status-badge warning">Có thay đổi chưa lưu</span>}
          </div>
        </form>
      )}
    </>
  );
}
