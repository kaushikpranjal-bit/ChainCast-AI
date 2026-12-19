import { ClipboardList } from 'lucide-react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiError, api } from '../api/client';
import type { POPage, POStatus, PurchaseOrder } from '../api/types';
import { ConfirmDialog } from '../components/Dialog';
import { Page, useNavCounts } from '../components/Layout';
import { useToast } from '../components/Toast';
import { Badge, Button, EmptyState, ErrorState, LoadingBlock, Pagination } from '../components/ui';
import { date, daysFromToday, int, money } from '../lib/format';
import { useApi } from '../lib/useApi';
import { useAuth } from '../auth/AuthContext';

const PAGE_SIZE = 25;
const STATUS_TONE: Record<POStatus, string> = { draft: 'neutral', ordered: 'info', received: 'good', cancelled: 'critical' };
const STATUS_LABEL: Record<POStatus, string> = {
  draft: 'Draft',
  ordered: 'Ordered',
  received: 'Received',
  cancelled: 'Cancelled',
};
const TABS: { value: POStatus | ''; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'draft', label: 'Drafts' },
  { value: 'ordered', label: 'In transit' },
  { value: 'received', label: 'Received' },
  { value: 'cancelled', label: 'Cancelled' },
];

type Action = { po: PurchaseOrder; kind: 'ordered' | 'received' | 'cancelled' | 'delete' };

const ACTION_COPY: Record<
  Action['kind'],
  { title: string; label: string; message: (po: PurchaseOrder) => string; danger?: boolean }
> = {
  ordered: {
    title: 'Place this order?',
    label: 'Place order',
    message: (po) =>
      `${int(po.quantity)} × ${po.product_name} from ${po.supplier_name ?? 'no supplier'} for ${money(po.total_cost)}. The expected delivery date is set from the supplier's lead time.`,
  },
  received: {
    title: 'Mark as received?',
    label: 'Receive stock',
    message: (po) => `${int(po.quantity)} units will be added to ${po.product_name} stock on hand, and the receipt is logged.`,
  },
  cancelled: {
    title: 'Cancel this order?',
    label: 'Cancel order',
    danger: true,
    message: (po) => `The order for ${int(po.quantity)} × ${po.product_name} will be cancelled. This cannot be undone.`,
  },
  delete: {
    title: 'Delete this draft?',
    label: 'Delete draft',
    danger: true,
    message: (po) => `The draft for ${int(po.quantity)} × ${po.product_name} will be permanently deleted.`,
  },
};

export function PurchaseOrdersPage() {
  const { can } = useAuth();
  const canPurchase = can('manage_purchasing');
  const [params, setParams] = useSearchParams();
  const status = (params.get('status') ?? '') as POStatus | '';
  const [page, setPage] = useState(1);
  const [action, setAction] = useState<Action | null>(null);
  const [busy, setBusy] = useState(false);
  const notify = useToast();
  const refreshCounts = useNavCounts();
  const list = useApi<POPage>('/api/purchase-orders', { status, page, page_size: PAGE_SIZE });

  async function run() {
    if (!action) return;
    setBusy(true);
    const { po, kind } = action;
    try {
      if (kind === 'delete') await api.del(`/api/purchase-orders/${po.id}`);
      else await api.patch(`/api/purchase-orders/${po.id}`, { status: kind });
      notify(
        kind === 'ordered'
          ? `PO #${po.id} placed with ${po.supplier_name ?? 'supplier'}`
          : kind === 'received'
            ? `${int(po.quantity)} units of ${po.product_name} received`
            : kind === 'cancelled'
              ? `PO #${po.id} cancelled`
              : `Draft #${po.id} deleted`,
      );
      list.reload();
      refreshCounts();
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not update the order', 'error');
    } finally {
      setBusy(false);
      setAction(null);
    }
  }

  const counts = list.data?.status_counts;
  return (
    <Page title="Purchase orders" subtitle="Draft, place and receive replenishment orders">
      <div className="card">
        <div className="tabs" role="tablist" aria-label="Order status" style={{ padding: '0 12px' }}>
          {TABS.map((t) => (
            <button
              key={t.value}
              role="tab"
              className="tab"
              aria-selected={status === t.value}
              onClick={() => {
                setParams(t.value ? { status: t.value } : {}, { replace: true });
                setPage(1);
              }}
            >
              {t.label}
              {counts && t.value && <span className="muted"> {counts[t.value]}</span>}
            </button>
          ))}
        </div>
        {list.error && !list.data ? (
          <div className="card-body">
            <ErrorState error={list.error} onRetry={list.reload} />
          </div>
        ) : !list.data ? (
          <div className="card-body">
            <LoadingBlock rows={8} label="Loading purchase orders" />
          </div>
        ) : list.data.items.length === 0 ? (
          <EmptyState
            icon={<ClipboardList size={30} />}
            title={status ? `No ${STATUS_LABEL[status].toLowerCase()} orders` : 'No purchase orders yet'}
          >
            {canPurchase ? (
              <>
                Create orders from the <Link to="/reorder">Reorder planner</Link> or from a product in Inventory.
              </>
            ) : (
              'A manager or owner creates purchase orders; deliveries to receive will show here.'
            )}
          </EmptyState>
        ) : (
          <div className={list.refreshing ? 'refreshing' : undefined}>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>PO</th>
                    <th>Product</th>
                    <th>Supplier</th>
                    <th>Status</th>
                    <th className="num">Qty</th>
                    <th className="num">Total</th>
                    <th>Created</th>
                    <th>Expected</th>
                    <th className="right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data.items.map((po) => {
                    const overdue = po.status === 'ordered' && po.expected_date && daysFromToday(po.expected_date) < 0;
                    return (
                      <tr key={po.id}>
                        <td className="mono nowrap">#{po.id}</td>
                        <td>
                          <div className="cell-title">{po.product_name}</div>
                          <div className="cell-sub mono">{po.sku}</div>
                          {po.notes && <div className="cell-sub">{po.notes}</div>}
                        </td>
                        <td>{po.supplier_name ?? '—'}</td>
                        <td>
                          <Badge tone={STATUS_TONE[po.status]}>{STATUS_LABEL[po.status]}</Badge>
                          {overdue && (
                            <div style={{ marginTop: 4 }}>
                              <Badge tone="critical">Overdue</Badge>
                            </div>
                          )}
                        </td>
                        <td className="num">{int(po.quantity)}</td>
                        <td className="num">{money(po.total_cost)}</td>
                        <td className="nowrap">{date(po.created_date)}</td>
                        <td className="nowrap">
                          {po.status === 'received' ? (
                            <span className="muted">Received {date(po.received_date)}</span>
                          ) : (
                            date(po.expected_date)
                          )}
                        </td>
                        <td className="right nowrap">
                          {po.status === 'draft' && canPurchase && (
                            <>
                              <Button size="sm" variant="primary" onClick={() => setAction({ po, kind: 'ordered' })}>
                                Place order
                              </Button>{' '}
                              <Button size="sm" variant="ghost" onClick={() => setAction({ po, kind: 'delete' })}>
                                Delete
                              </Button>
                            </>
                          )}
                          {po.status === 'ordered' && (
                            <>
                              {can('receive_orders') && (
                                <Button size="sm" variant="primary" onClick={() => setAction({ po, kind: 'received' })}>
                                  Receive
                                </Button>
                              )}{' '}
                              {canPurchase && (
                                <Button size="sm" variant="ghost" onClick={() => setAction({ po, kind: 'cancelled' })}>
                                  Cancel
                                </Button>
                              )}
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={PAGE_SIZE} total={list.data.total} onPage={setPage} noun="orders" />
          </div>
        )}
      </div>
      {action && (
        <ConfirmDialog
          open
          title={ACTION_COPY[action.kind].title}
          message={ACTION_COPY[action.kind].message(action.po)}
          confirmLabel={ACTION_COPY[action.kind].label}
          danger={ACTION_COPY[action.kind].danger}
          busy={busy}
          onConfirm={run}
          onCancel={() => setAction(null)}
        />
      )}
    </Page>
  );
}
