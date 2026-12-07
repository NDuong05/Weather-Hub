import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  Bell,
  BellOff,
  Bot,
  CheckCheck,
  Globe,
  Info,
  Pin,
  User,
  Wrench,
} from 'lucide-react';
import { api } from './api';
import { useAuth } from './auth';
import { CardListSkeleton } from './Skeleton';
import { toast } from './Toast';

type NoticeTab = 'all' | 'personal' | 'global';

type NoticeItem = {
  id: number;
  title: string;
  message: string;
  level: 'info' | 'warning' | 'maintenance' | string;
  category?: string;
  pinned?: boolean;
  is_read?: boolean;
  created_at: number;
  scope?: 'global' | 'personal';
  source?: 'manual' | 'system';
  recipient_user_id?: number | null;
  event_type?: string | null;
};

type NotificationFeedResponse = {
  notifications: NoticeItem[];
  unread_count: number;
  unread_personal_count?: number;
  unread_global_count?: number;
};

const LEVEL_META: Record<string, { label: string; tone: string }> = {
  info: { label: 'Thông tin', tone: 'info' },
  warning: { label: 'Cảnh báo', tone: 'warning' },
  maintenance: { label: 'Bảo trì', tone: 'danger' },
};

function noticeScope(item: NoticeItem): 'personal' | 'global' {
  if (item.scope === 'personal' || item.recipient_user_id != null) return 'personal';
  return 'global';
}

function LevelIcon({ level }: { level: string }) {
  if (level === 'warning') return <AlertTriangle size={14} aria-hidden="true" />;
  if (level === 'maintenance') return <Wrench size={14} aria-hidden="true" />;
  return <Info size={14} aria-hidden="true" />;
}

function formatNoticeTime(epochSeconds: number) {
  const date = new Date(epochSeconds * 1000);
  if (Number.isNaN(date.getTime())) return '';
  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diffSec >= 0 && diffSec < 60) return 'Vừa xong';
  if (diffSec >= 60 && diffSec < 3600) return `${Math.floor(diffSec / 60)} phút trước`;
  if (diffSec >= 3600 && diffSec < 86400) return `${Math.floor(diffSec / 3600)} giờ trước`;
  return date.toLocaleString('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    hour: '2-digit',
    minute: '2-digit',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour12: false,
  });
}

export default function Notifications() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const feed = useQuery<NotificationFeedResponse>({
    queryKey: ['notifications', user?.id],
    queryFn: () => api('/api/v1/system/notifications', { passive: true }),
    enabled: !!user,
    refetchInterval: 60_000,
    retry: false,
  });

  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<NoticeTab>('all');
  const [marking, setMarking] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  async function markRead(ids?: number[], announce = false) {
    setMarking(true);
    try {
      await api('/api/v1/system/notifications/read', {
        method: 'POST',
        body: JSON.stringify(ids ? { notification_ids: ids } : {}),
      });
      await cache.invalidateQueries({ queryKey: ['notifications'] });
      if (announce) toast.success('Đã đánh dấu thông báo là đã đọc.');
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setMarking(false);
    }
  }

  const items = feed.data?.notifications ?? [];
  const unreadCount = feed.data?.unread_count ?? 0;
  const unreadPersonal =
    feed.data?.unread_personal_count
    ?? items.filter((n) => noticeScope(n) === 'personal' && n.is_read === false).length;
  const unreadGlobal =
    feed.data?.unread_global_count
    ?? items.filter((n) => noticeScope(n) === 'global' && n.is_read === false).length;

  const filteredItems = items.filter((item) => {
    if (tab === 'personal') return noticeScope(item) === 'personal';
    if (tab === 'global') return noticeScope(item) === 'global';
    return true;
  });

  const activeTabUnreadIds = filteredItems.filter((n) => n.is_read === false).map((n) => n.id);
  const canMarkTabRead = tab === 'all' ? unreadCount > 0 : activeTabUnreadIds.length > 0;

  if (!user) return null;

  const emptyMessage = tab === 'personal'
    ? 'Chưa có thông báo riêng nào.'
    : tab === 'global'
      ? 'Chưa có thông báo hệ thống nào.'
      : 'Chưa có thông báo nào.';

  return (
    <div className="notification-menu" ref={rootRef}>
      <button
        type="button"
        className={`notification-trigger${open ? ' open' : ''}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={unreadCount ? `Thông báo, ${unreadCount} chưa đọc` : 'Thông báo'}
        onClick={() => setOpen((prev) => !prev)}
      >
        <Bell size={19} aria-hidden="true" />
        {unreadCount > 0 && (
          <span className="notification-count">{unreadCount > 9 ? '9+' : unreadCount}</span>
        )}
      </button>

      {open && (
        <section className="panel notification-panel" role="dialog" aria-label="Thông báo">
          <header className="notification-panel-head">
            <div className="notification-panel-title">
              <h2>Thông báo</h2>
              {unreadCount > 0 && <span className="notification-new-pill">{unreadCount} mới</span>}
            </div>
            {canMarkTabRead && (
              <button
                type="button"
                className="notification-mark-btn"
                disabled={marking}
                onClick={() => void markRead(tab === 'all' ? undefined : activeTabUnreadIds, true)}
              >
                <CheckCheck size={14} aria-hidden="true" />
                <span>{marking ? 'Đang xử lý…' : 'Đánh dấu đã đọc'}</span>
              </button>
            )}
          </header>

          <div className="notification-tabs" role="tablist" aria-label="Phân loại thông báo">
            {([
              ['all', 'Tất cả', unreadCount],
              ['personal', 'Riêng tôi', unreadPersonal],
              ['global', 'Hệ thống', unreadGlobal],
            ] as const).map(([key, label, count]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                className={`notification-tab${tab === key ? ' active' : ''}`}
                onClick={() => setTab(key)}
              >
                <span>{label}</span>
                {count > 0 && <span className="notification-tab-badge">{count > 9 ? '9+' : count}</span>}
              </button>
            ))}
          </div>

          <div className="notification-list">
            {feed.isPending && (
              <div className="notification-loading">
                <CardListSkeleton count={2} label="Đang tải thông báo…" />
              </div>
            )}
            {feed.isError && (
              <p className="error notification-error" role="alert">Chưa tải được thông báo.</p>
            )}
            {!feed.isPending && !feed.isError && filteredItems.length === 0 && (
              <div className="notification-empty">
                <BellOff size={24} aria-hidden="true" />
                <p>{emptyMessage}</p>
              </div>
            )}
            {filteredItems.map((notice) => {
              const meta = LEVEL_META[notice.level] || { label: notice.level, tone: 'info' };
              const unread = notice.is_read === false;
              const isPersonal = noticeScope(notice) === 'personal';
              const isSystem = notice.source === 'system';
              return (
                <article
                  key={notice.id}
                  className={`notice-item${unread ? ' unread' : ''}`}
                  onClick={() => { if (unread && !marking) void markRead([notice.id]); }}
                >
                  <div className="notice-item-top">
                    <span className={`notice-level-icon tone-${meta.tone}`}>
                      <LevelIcon level={notice.level} />
                    </span>
                    <div className="notice-item-main">
                      <div className="notice-item-title-row">
                        <strong>{notice.title}</strong>
                        <div className="notice-item-flags">
                          {notice.pinned && (
                            <span className="notice-pin-tag" title="Thông báo được ghim">
                              <Pin size={11} aria-hidden="true" />
                            </span>
                          )}
                          {unread && <span className="notice-unread-dot" aria-label="Chưa đọc" />}
                        </div>
                      </div>
                      <p className="notice-item-body">{notice.message}</p>
                      <div className="notice-item-meta">
                        {isPersonal ? (
                          <span className="notice-scope-pill scope-personal">
                            <User size={11} aria-hidden="true" />
                            <span>Riêng tư</span>
                          </span>
                        ) : (
                          <span className="notice-scope-pill scope-global">
                            <Globe size={11} aria-hidden="true" />
                            <span>Hệ thống</span>
                          </span>
                        )}
                        {isSystem && (
                          <span className="notice-scope-pill scope-system">
                            <Bot size={11} aria-hidden="true" />
                            <span>Tự động</span>
                          </span>
                        )}
                        <span className={`notice-level-pill tone-${meta.tone}`}>{meta.label}</span>
                        <time dateTime={new Date(notice.created_at * 1000).toISOString()}>
                          {formatNoticeTime(notice.created_at)}
                        </time>
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
