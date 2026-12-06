import type { CSSProperties } from 'react';

export type PosterCard = {
  id: string;
  title: string;
  subtitle: string;
  duration_seconds: number;
};

export type PosterTransform = {
  zoom: number;
  position_x: number;
  position_y: number;
};

export type PosterConfig = {
  image_url: string;
  dark_image_url?: string;
  light_transform?: PosterTransform;
  dark_transform?: PosterTransform;
  transition_seconds: number;
  cards: PosterCard[];
};

export type PosterThemeMode = 'light' | 'dark';

export const DEFAULT_LIGHT_POSTER = '/era5_home_poster.webp';
export const DEFAULT_DARK_POSTER = '/era5_home_poster_night.webp';
export const DEFAULT_POSTER_TRANSFORM: PosterTransform = {
  zoom: 1,
  position_x: 100,
  position_y: 50,
};

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function normalizeTransform(value?: Partial<PosterTransform> | null): PosterTransform {
  return {
    zoom: clamp(Number.isFinite(value?.zoom) ? Number(value?.zoom) : DEFAULT_POSTER_TRANSFORM.zoom, 0.8, 2.5),
    position_x: clamp(Number.isFinite(value?.position_x) ? Number(value?.position_x) : DEFAULT_POSTER_TRANSFORM.position_x, 0, 100),
    position_y: clamp(Number.isFinite(value?.position_y) ? Number(value?.position_y) : DEFAULT_POSTER_TRANSFORM.position_y, 0, 100),
  };
}

export function resolvePosterAsset(url?: string | null, mode: PosterThemeMode = 'light'): string {
  const chosen = url || (mode === 'dark' ? DEFAULT_DARK_POSTER : DEFAULT_LIGHT_POSTER);
  return (chosen === DEFAULT_LIGHT_POSTER || chosen === DEFAULT_DARK_POSTER) ? `${chosen}?v=2` : chosen;
}

export function posterOverlayGradient(mode: PosterThemeMode): string {
  return mode === 'dark'
    ? 'linear-gradient(90deg, #07162bf2 0%, #07162bc8 33%, #07162b26 50%, transparent 64%)'
    : 'linear-gradient(90deg, #072220f0 0%, #072220c4 33%, #07222024 50%, transparent 64%)';
}

export function posterImageStyle(transform?: Partial<PosterTransform> | null): CSSProperties {
  const t = normalizeTransform(transform);
  return {
    objectPosition: `${t.position_x}% ${t.position_y}%`,
    transform: `scale(${t.zoom})`,
    transformOrigin: `${t.position_x}% ${t.position_y}%`,
  };
}
