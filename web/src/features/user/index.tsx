import { lazy, Suspense } from 'react';
import { PageSkeleton } from '../../Skeleton';
import CollectPage from './CollectPage';
import LibraryPage from './LibraryPage';
import ProfilePage from './ProfilePage';

const Home = lazy(() => import('./Home'));
const Charts = lazy(() => import('./Charts'));

export default function UserPages({ page, theme }: { page: string; theme: string }) {
  if (page === 'home') return <Suspense fallback={<PageSkeleton label="Đang tải trang chủ…" />}><Home theme={theme} /></Suspense>;
  if (page === 'collect') return <CollectPage />;
  if (page === 'library') return <LibraryPage />;
  if (page === 'charts') return <Suspense fallback={<PageSkeleton label="Đang tải biểu đồ…" />}><Charts theme={theme} /></Suspense>;
  if (page === 'profile') return <ProfilePage />;
  return <section className="panel"><h1>Không tìm thấy trang</h1></section>;
}
