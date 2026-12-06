import { lazy, Suspense } from 'react';
import CollectPage from './CollectPage';
import LibraryPage from './LibraryPage';

const Home = lazy(() => import('./Home'));
const Charts = lazy(() => import('./Charts'));

export default function UserPages({ page, theme }: { page: string; theme: string }) {
  if (page === 'home') return <Suspense fallback={<p role="status">Đang tải trang chủ…</p>}><Home theme={theme} /></Suspense>;
  if (page === 'collect') return <CollectPage />;
  if (page === 'library') return <LibraryPage />;
  if (page === 'charts') return <Suspense fallback={<p role="status">Đang tải biểu đồ…</p>}><Charts theme={theme} /></Suspense>;
  return <section className="panel"><h1>Không tìm thấy trang</h1></section>;
}
