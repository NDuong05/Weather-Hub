import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

export type MapMarker = {
  id: string;
  label: string;
  subtitle?: string;
  latitude: number;
  longitude: number;
  pinned?: boolean;
};

type WeatherMapProps =
  | {
      mode: 'picker';
      latitude: number;
      longitude: number;
      onPick: (latitude: number, longitude: number) => void;
      height?: number;
      ariaLabel?: string;
    }
  | {
      mode: 'markers';
      markers: MapMarker[];
      activeId?: string;
      onSelect?: (id: string) => void;
      height?: number;
      ariaLabel?: string;
    };

const LIGHT_TILES = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}';
const DARK_BASE_TILES = 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}';
const DARK_LABELS_TILES = 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}';
const TILE_ATTRIBUTION = '&copy; Esri';

function readTheme(): 'dark' | 'light' {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

function makePinIcon(active: boolean, pinned = false) {
  return L.divIcon({
    className: `weather-map-pin${active ? ' active' : ''}${pinned ? ' pinned' : ''}`,
    html: '<span class="weather-map-pin-dot"></span>',
    iconSize: active ? [22, 22] : [16, 16],
    iconAnchor: active ? [11, 11] : [8, 8],
  });
}

export default function WeatherMap(props: WeatherMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const tileRef = useRef<L.TileLayer | null>(null);
  const labelTileRef = useRef<L.TileLayer | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const pickerMarkerRef = useRef<L.Marker | null>(null);
  const [theme, setTheme] = useState<'dark' | 'light'>(readTheme);
  const onPickRef = useRef(props.mode === 'picker' ? props.onPick : undefined);
  const onSelectRef = useRef(props.mode === 'markers' ? props.onSelect : undefined);

  onPickRef.current = props.mode === 'picker' ? props.onPick : undefined;
  onSelectRef.current = props.mode === 'markers' ? props.onSelect : undefined;

  useEffect(() => {
    const observer = new MutationObserver(() => {
      setTheme(readTheme());
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || mapRef.current) return;

    const initialCenter: [number, number] =
      props.mode === 'picker'
        ? [props.latitude, props.longitude]
        : props.markers[0]
          ? [props.markers[0].latitude, props.markers[0].longitude]
          : [16.0544, 108.2022];

    const map = L.map(el, {
      center: initialCenter,
      zoom: props.mode === 'picker' ? 7 : 6,
      zoomControl: true,
      scrollWheelZoom: true,
    });
    map.attributionControl.setPrefix(false);

    const isDark = readTheme() === 'dark';
    const tile = L.tileLayer(isDark ? DARK_BASE_TILES : LIGHT_TILES, {
      attribution: TILE_ATTRIBUTION,
      maxZoom: 18,
    }).addTo(map);
    const labelTile = L.tileLayer(DARK_LABELS_TILES, {
      maxZoom: 18,
      opacity: isDark ? 1 : 0,
    }).addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    tileRef.current = tile;
    labelTileRef.current = labelTile;
    layerRef.current = group;

    if (props.mode === 'picker') {
      map.on('click', (event: L.LeafletMouseEvent) => {
        const lat = Math.round(event.latlng.lat * 10000) / 10000;
        const lon = Math.round(event.latlng.lng * 10000) / 10000;
        onPickRef.current?.(lat, lon);
      });
    }

    const observer = new ResizeObserver(() => {
      map.invalidateSize({ animate: false });
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      map.remove();
      mapRef.current = null;
      tileRef.current = null;
      labelTileRef.current = null;
      layerRef.current = null;
      pickerMarkerRef.current = null;
    };
  }, [props.mode]);

  // Live theme switch for Esri Light / Dark tiles
  useEffect(() => {
    const tile = tileRef.current;
    const labelTile = labelTileRef.current;
    if (!tile) return;
    const isDark = theme === 'dark';
    tile.setUrl(isDark ? DARK_BASE_TILES : LIGHT_TILES);
    labelTile?.setOpacity(isDark ? 1 : 0);
  }, [theme]);

  // Sync picker marker & view
  useEffect(() => {
    if (props.mode !== 'picker') return;
    const map = mapRef.current;
    const group = layerRef.current;
    if (!map || !group) return;
    if (!Number.isFinite(props.latitude) || !Number.isFinite(props.longitude)) return;

    const pos: [number, number] = [props.latitude, props.longitude];
    if (!pickerMarkerRef.current) {
      const marker = L.marker(pos, {
        draggable: true,
        icon: makePinIcon(true),
        alt: 'Điểm tọa độ đã chọn',
        title: 'Kéo để đổi tọa độ',
      });
      marker.on('dragend', () => {
        const ll = marker.getLatLng();
        onPickRef.current?.(Math.round(ll.lat * 10000) / 10000, Math.round(ll.lng * 10000) / 10000);
      });
      marker.addTo(group);
      pickerMarkerRef.current = marker;
    } else {
      pickerMarkerRef.current.setLatLng(pos);
    }
    const center = map.getCenter();
    if (Math.hypot(center.lat - props.latitude, center.lng - props.longitude) > 0.005) {
      map.panTo(pos, { animate: true, duration: 0.35 });
    }
  }, [props.mode === 'picker' ? props.latitude : null, props.mode === 'picker' ? props.longitude : null, props.mode]);

  // Sync saved locations markers
  const markersKey = props.mode === 'markers'
    ? props.markers.map(m => `${m.id}:${m.latitude}:${m.longitude}:${m.pinned ? 1 : 0}`).join('|')
    : '';
  const activeId = props.mode === 'markers' ? props.activeId : undefined;

  useEffect(() => {
    if (props.mode !== 'markers') return;
    const map = mapRef.current;
    const group = layerRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const coords: [number, number][] = [];

    for (const item of props.markers) {
      if (!Number.isFinite(item.latitude) || !Number.isFinite(item.longitude)) continue;
      const isActive = item.id === props.activeId;
      coords.push([item.latitude, item.longitude]);
      const marker = L.marker([item.latitude, item.longitude], {
        icon: makePinIcon(isActive, item.pinned),
        zIndexOffset: isActive ? 500 : item.pinned ? 200 : 0,
        alt: item.label,
        title: item.label,
      });
      const tooltipHtml = `<strong>${escapeHtml(item.label)}</strong>${item.subtitle ? `<br/><span>${escapeHtml(item.subtitle)}</span>` : ''}`;
      marker.bindTooltip(tooltipHtml, { direction: 'top', offset: [0, -10], className: 'weather-map-tooltip' });
      marker.on('click', () => {
        onSelectRef.current?.(item.id);
      });
      marker.addTo(group);
    }

    if (coords.length === 1) {
      map.setView(coords[0], 8, { animate: false });
    } else if (coords.length > 1) {
      const bounds = L.latLngBounds(coords);
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 9, animate: false });
    }
  }, [markersKey, activeId, props.mode]);

  return (
    <div className="weather-map-wrap" style={{ height: `${props.height ?? 300}px` }}>
      <div
        ref={containerRef}
        className="weather-map-canvas"
        role="application"
        aria-label={props.ariaLabel || 'Bản đồ tương tác địa điểm khí tượng'}
      />
    </div>
  );
}

function escapeHtml(value: string) {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}
