import { Download, PackageSearch, Plus, Search } from 'lucide-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { buildUrl } from '../api/client';
import type { InventoryRow, Paged, StockStatus, Supplier } from '../api/types';
import { Page, useNavCounts } from '../components/Layout';
import { ProductDrawer } from '../components/ProductDrawer';
import { ProductForm } from '../components/ProductForm';
import {
  Button,
  EmptyState,
  ErrorState,
  LoadingBlock,
  Pagination,
  STATUS_META,
  SortHeader,
  type SortState,
  StatusBadge,
} from '../components/ui';
import { dec1, int, money } from '../lib/format';
import { useApi, useDebounced } from '../lib/useApi';
import { useAuth } from '../auth/AuthContext';

const PAGE_SIZE = 25;

function CoverMeter({ row }: { row: InventoryRow }) {
  if (row.days_of_cover === null) return <span className="muted">—</span>;
  const target = row.lead_time_days + row.target_days_of_cover;
  const ratio = Math.min(row.days_of_cover / (target * 2), 1);
  return (
    <div className="row" style={{ justifyContent: 'flex-end', gap: 10, flexWrap: 'nowrap' }}>
      <span className="num">{dec1(row.days_of_cover)}</span>
      <div className="meter" style={{ width: 64 }} aria-hidden>
        <span style={{ width: `${ratio * 100}%`, background: STATUS_META[row.status].color }} />
      </div>
    </div>
  );
}

export function InventoryPage() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get('q') ?? '');
  const category = params.get('category') ?? '';
  const status = (params.get('status') ?? '') as StockStatus | '';
  const supplier = params.get('supplier') ?? '';
  const showArchived = params.get('archived') === '1';
  const [sort, setSort] = useState<SortState>({ key: 'name', order: 'asc' });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const [version, setVersion] = useState(0);
  const [editing, setEditing] = useState<InventoryRow | null | undefined>(undefined);
  const debounced = useDebounced(search.trim());
  const refreshCounts = useNavCounts();

  const query = {
    search: debounced,
    category,
    status,
    supplier_id: supplier,
    include_inactive: showArchived,
    sort: sort.key,
    order: sort.order,
    page,
    page_size: PAGE_SIZE,
  };
  const list = useApi<Paged<InventoryRow>>('/api/products', query);
  const categories = useApi<string[]>('/api/products/categories');
  const suppliers = useApi<Supplier[]>('/api/suppliers');

  const setFilter = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
    setPage(1);
  };
  const changed = () => {
    list.reload();
    categories.reload();
    refreshCounts();
    setVersion((v) => v + 1);
  };
  const filtersActive = Boolean(debounced || category || status || supplier);

  return (
    <Page
      title="Inventory"
      subtitle="Stock levels, demand and reorder points"
      actions={
        <>
          <a
            className="btn"
            href={buildUrl('/api/products/export.csv', { search: debounced, category, status, include_inactive: showArchived })}
            download
          >
            <Download size={15} /> Export CSV
          </a>
          {can('manage_catalog') && (
            <Button variant="primary" icon={<Plus size={16} />} onClick={() => setEditing(null)}>
              Add product
            </Button>
          )}
        </>
      }
    >
      <div className="card">
        <div className="card-body" style={{ paddingBottom: 14 }}>
          <div className="toolbar" role="search">
            <div className="input-group">
              <Search size={15} />
              <input
                className="input"
                type="search"
                placeholder="Search name or SKU"
                aria-label="Search products"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </div>
            <select
              className="select"
              aria-label="Filter by category"
              value={category}
              onChange={(e) => setFilter('category', e.target.value)}
            >
              <option value="">All categories</option>
              {categories.data?.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
            <select
              className="select"
              aria-label="Filter by status"
              value={status}
              onChange={(e) => setFilter('status', e.target.value)}
            >
              <option value="">All statuses</option>
              {(Object.keys(STATUS_META) as StockStatus[]).map((s) => (
                <option key={s} value={s}>
                  {STATUS_META[s].label}
                </option>
              ))}
            </select>
            <select
              className="select"
              aria-label="Filter by supplier"
              value={supplier}
              onChange={(e) => setFilter('supplier', e.target.value)}
            >
              <option value="">All suppliers</option>
              {suppliers.data?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <label className="row small" style={{ gap: 6, marginLeft: 4 }}>
              <input
                type="checkbox"
                checked={showArchived}
                onChange={(e) => setFilter('archived', e.target.checked ? '1' : '')}
              />
              Show archived
            </label>
            {filtersActive && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSearch('');
                  setParams(showArchived ? { archived: '1' } : {}, { replace: true });
                  setPage(1);
                }}
              >
                Clear filters
              </Button>
            )}
          </div>
        </div>

        {list.error && !list.data ? (
          <div className="card-body">
            <ErrorState error={list.error} onRetry={list.reload} />
          </div>
        ) : list.loading || !list.data ? (
          <div className="card-body">
            <LoadingBlock rows={10} label="Loading inventory" />
          </div>
        ) : list.data.items.length === 0 ? (
          <EmptyState
            icon={<PackageSearch size={30} />}
            title={filtersActive ? 'No products match these filters' : 'No products yet'}
          >
            {filtersActive ? 'Try a different search or clear the filters.' : 'Add your first product to start tracking stock.'}
          </EmptyState>
        ) : (
          <div className={list.refreshing ? 'refreshing' : undefined}>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <SortHeader label="Product" sortKey="name" sort={sort} onSort={setSort} />
                    <SortHeader label="Category" sortKey="category" sort={sort} onSort={setSort} />
                    <SortHeader label="Status" sortKey="status" sort={sort} onSort={setSort} />
                    <SortHeader label="On hand" sortKey="stock_on_hand" sort={sort} onSort={setSort} numeric />
                    <th className="num">On order</th>
                    <SortHeader label="Daily demand" sortKey="avg_daily_demand" sort={sort} onSort={setSort} numeric />
                    <SortHeader label="Days of cover" sortKey="days_of_cover" sort={sort} onSort={setSort} numeric />
                    <th className="num">Reorder point</th>
                    <SortHeader label="Stock value" sortKey="stock_value" sort={sort} onSort={setSort} numeric />
                  </tr>
                </thead>
                <tbody>
                  {list.data.items.map((r) => (
                    <tr key={r.id} className="clickable" onClick={() => setSelected(r.id)}>
                      <td>
                        <button
                          className="sort-btn cell-title"
                          style={{ all: 'unset', cursor: 'pointer', fontWeight: 550 }}
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelected(r.id);
                          }}
                        >
                          {r.name}
                        </button>
                        <div className="cell-sub">
                          <span className="mono">{r.sku}</span>
                          {r.supplier_name && ` · ${r.supplier_name}`}
                          {!r.is_active && ' · Archived'}
                        </div>
                      </td>
                      <td className="nowrap">{r.category}</td>
                      <td>
                        <StatusBadge status={r.status} />
                      </td>
                      <td className="num">{int(r.stock_on_hand)}</td>
                      <td className="num">{r.on_order ? int(r.on_order) : '—'}</td>
                      <td className="num">{dec1(r.avg_daily_demand)}</td>
                      <td className="num">
                        <CoverMeter row={r} />
                      </td>
                      <td className="num">{int(r.reorder_point)}</td>
                      <td className="num">{money(r.stock_value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={PAGE_SIZE} total={list.data.total} onPage={setPage} noun="products" />
          </div>
        )}
      </div>

      <ProductDrawer
        productId={editing !== undefined ? null : selected}
        version={version}
        onClose={() => setSelected(null)}
        onEdit={(p) => setEditing(p)}
        onChanged={changed}
      />
      <ProductForm
        open={editing !== undefined}
        product={editing}
        categories={categories.data ?? []}
        onClose={() => setEditing(undefined)}
        onSaved={changed}
      />
    </Page>
  );
}
