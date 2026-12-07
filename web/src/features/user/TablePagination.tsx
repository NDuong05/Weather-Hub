import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from 'lucide-react';
import CustomSelect from '../../CustomSelect';
import { buildPageItems, clampPage, formatTableCellNumber, TABLE_PAGE_SIZES } from './tablePaginationUtils';

export { buildPageItems, clampPage, formatTableCellNumber, TABLE_PAGE_SIZES };

type TablePaginationProps = {
  totalItems: number;
  page: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
  ariaLabel?: string;
};

export default function TablePagination({
  totalItems,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange,
  ariaLabel = 'Phân trang bảng dữ liệu',
}: TablePaginationProps) {
  if (totalItems <= 0) return null;

  const { totalPages, safePage, startIndex, endIndex } = clampPage(page, totalItems, pageSize);
  const startRow = startIndex + 1;
  const endRow = endIndex;
  const items = buildPageItems(safePage, totalPages);

  return (
    <div className="table-pagination" role="region" aria-label={ariaLabel}>
      <div className="table-pagination-info">
        <span className="muted">
          Hiển thị <strong>{startRow.toLocaleString('vi-VN')}–{endRow.toLocaleString('vi-VN')}</strong> / {totalItems.toLocaleString('vi-VN')} dòng
        </span>
        <label className="table-page-size">
          <span className="muted">Mỗi trang</span>
          <CustomSelect
            compact
            searchable={false}
            ariaLabel="Số dòng mỗi trang"
            value={String(pageSize)}
            options={TABLE_PAGE_SIZES.map(size => ({ value: String(size), label: String(size) }))}
            onChange={value => {
              const nextSize = Number(value);
              onPageSizeChange(nextSize);
              onPageChange(1);
            }}
          />
        </label>
      </div>

      {totalPages > 1 && (
        <nav className="table-pagination-nav" aria-label={ariaLabel}>
          <button
            type="button"
            className="table-page-btn"
            aria-label="Trang đầu"
            title="Trang đầu"
            disabled={safePage <= 1}
            onClick={() => onPageChange(1)}
          >
            <ChevronsLeft size={15} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="table-page-btn"
            aria-label="Trang trước"
            title="Trang trước"
            disabled={safePage <= 1}
            onClick={() => onPageChange(safePage - 1)}
          >
            <ChevronLeft size={15} aria-hidden="true" />
          </button>

          {items.map((item, idx) =>
            item === 'ellipsis' ? (
              <span key={`e-${idx}`} className="table-page-ellipsis" aria-hidden="true">…</span>
            ) : (
              <button
                key={item}
                type="button"
                className={`table-page-btn${item === safePage ? ' active' : ''}`}
                aria-label={`Trang ${item}`}
                aria-current={item === safePage ? 'page' : undefined}
                onClick={() => onPageChange(item)}
              >
                {item}
              </button>
            ),
          )}

          <button
            type="button"
            className="table-page-btn"
            aria-label="Trang sau"
            title="Trang sau"
            disabled={safePage >= totalPages}
            onClick={() => onPageChange(safePage + 1)}
          >
            <ChevronRight size={15} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="table-page-btn"
            aria-label="Trang cuối"
            title="Trang cuối"
            disabled={safePage >= totalPages}
            onClick={() => onPageChange(totalPages)}
          >
            <ChevronsRight size={15} aria-hidden="true" />
          </button>
        </nav>
      )}
    </div>
  );
}
