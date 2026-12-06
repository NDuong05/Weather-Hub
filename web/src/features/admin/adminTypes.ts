export type AuditLog = { id: number; action: string; actor_username: string; target_type: string; target_id: string; detail?: string; created_at: number };
export type CacheStats = { unique_grids?: number; total_rows?: number; db_bytes?: number; cache_hits?: number; cache_misses?: number; gap_fills?: number; singleflight_deduped?: number; http_calls?: number };
export type Overview = { total_users?: number; active_7d_users?: number; active_sessions?: number; total_collections?: number; total_observations?: number; total_storage_bytes?: number; scheduler_status?: Record<string, unknown>; recent_audit_logs?: AuditLog[]; shared_cache?: CacheStats };
export type Job = { username?: string; place_name?: string; status?: string; collection_status?: string | null; created_at?: string; updated_at?: string };
export type Schedule = { enabled: boolean; backed_off: boolean; disabled_reason?: string | null; username?: string; place_name?: string };
export type History = { history: Job[]; totals: { total_jobs: number; completed_jobs: number; running_jobs: number; failed_jobs: number; cancelled_jobs: number } };
