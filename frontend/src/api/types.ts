export type StockStatus = 'out_of_stock' | 'low_stock' | 'healthy' | 'overstock' | 'no_demand';
export type Urgency = 'critical' | 'high' | 'medium';
export type POStatus = 'draft' | 'ordered' | 'received' | 'cancelled';

export interface Paged<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
}

export interface Supplier {
  id: number;
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  country: string | null;
  lead_time_days: number;
  reliability: number;
  product_count: number;
}

export interface InventoryRow {
  id: number;
  sku: string;
  name: string;
  category: string;
  unit_cost: number;
  unit_price: number;
  stock_on_hand: number;
  min_order_qty: number;
  target_days_of_cover: number;
  supplier_id: number | null;
  supplier_name: string | null;
  is_active: boolean;
  avg_daily_demand: number;
  days_of_cover: number | null;
  reorder_point: number;
  safety_stock: number;
  on_order: number;
  status: StockStatus;
  stock_value: number;
  lead_time_days: number;
}

export interface StockAdjustment {
  id: number;
  product_id: number;
  change: number;
  reason: string;
  note: string | null;
  created_at: string;
}

export interface Sale {
  id: number;
  product_id: number;
  product_name: string;
  sku: string;
  sale_date: string;
  quantity: number;
  unit_price: number;
  revenue: number;
  channel: string;
}

export interface SalesPage extends Paged<Sale> {
  units: number;
  revenue: number;
}

export interface PurchaseOrder {
  id: number;
  product_id: number;
  product_name: string;
  sku: string;
  supplier_id: number | null;
  supplier_name: string | null;
  quantity: number;
  unit_cost: number;
  total_cost: number;
  status: POStatus;
  created_date: string;
  ordered_date: string | null;
  expected_date: string | null;
  received_date: string | null;
  notes: string | null;
}

export interface POPage extends Paged<PurchaseOrder> {
  status_counts: Record<POStatus, number>;
}

export interface Dashboard {
  period_days: number;
  as_of: string;
  sales_through: string;
  kpis: {
    revenue: number;
    revenue_change_pct: number | null;
    units: number;
    units_change_pct: number | null;
    gross_margin_pct: number | null;
    gross_margin_change_pts: number | null;
    inventory_value: number;
    active_products: number;
    stock_alerts: number;
  };
  inventory_health: Record<StockStatus, number>;
  revenue_trend: { date: string; revenue: number; avg_7d: number }[];
  sales_by_category: { category: string; revenue: number; units: number }[];
  sales_by_channel: { channel: string; revenue: number }[];
  top_products: { product_id: number; name: string; sku: string; revenue: number; units: number; status: StockStatus }[];
  attention: {
    product_id: number;
    name: string;
    sku: string;
    status: StockStatus;
    stock_on_hand: number;
    days_of_cover: number | null;
    on_order: number;
  }[];
}

export interface ForecastResult {
  scope: { type: 'all' | 'product' | 'category'; label: string; product_id?: number; sku?: string };
  history: { date: string; actual: number }[];
  forecast: { date: string; forecast: number; lower: number; upper: number }[];
  total_forecast: number;
  avg_daily_forecast: number;
  recent_avg_daily: number;
  trend_pct: number | null;
  weekday_profile: number[];
  accuracy: { wape: number | null; baseline_wape: number | null; holdout_days: number };
}

export interface Recommendation {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  supplier_id: number | null;
  supplier_name: string | null;
  stock_on_hand: number;
  on_order: number;
  reorder_point: number;
  avg_daily_demand: number;
  lead_time_days: number;
  days_of_cover: number;
  stockout_date: string;
  order_by_date: string;
  recommended_qty: number;
  min_order_qty: number;
  unit_cost: number;
  estimated_cost: number;
  urgency: Urgency;
  reason: string;
}

export interface Recommendations {
  items: Recommendation[];
  total_cost: number;
  counts: Record<Urgency, number>;
}

export interface Scenario {
  demand_change_pct: number;
  demand_category: string | null;
  supplier_delay_days: number;
  delayed_supplier_id: number | null;
  horizon_days: number;
}

export interface SimulationProduct {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  supplier_name: string | null;
  stock_on_hand: number;
  incoming: number;
  baseline_daily_demand: number;
  scenario_daily_demand: number;
  baseline_stockout_date: string | null;
  scenario_stockout_date: string | null;
  baseline_lost_units: number;
  scenario_lost_units: number;
  scenario_lost_revenue: number;
  additional_lost_revenue: number;
  effective_lead_time_days: number;
  order_by_date: string | null;
  order_now_too_late: boolean;
  extra_order_qty: number;
  extra_order_cost: number;
}

export interface SimulationResult {
  scenario: Scenario;
  as_of: string;
  summary: {
    products_evaluated: number;
    baseline_stockouts: number;
    scenario_stockouts: number;
    baseline_lost_revenue: number;
    scenario_lost_revenue: number;
    additional_lost_revenue: number;
    mitigation_cost: number;
    too_late_to_order: number;
    end_in_stock_pct: number;
  };
  timeline: {
    date: string;
    baseline_in_stock_pct: number;
    scenario_in_stock_pct: number;
    baseline_lost_revenue: number;
    scenario_lost_revenue: number;
  }[];
  products: SimulationProduct[];
}

export interface AssistantAnswer {
  intent: string;
  answer: string;
  table: { columns: string[]; rows: (string | number | null)[][] } | null;
  source: 'rules' | 'ollama';
  suggestions: string[];
}

export interface AssistantStatus {
  llm: { available: boolean; model: string | null; reason: string | null };
  examples: string[];
}

export interface Insight {
  severity: 'critical' | 'warning' | 'info';
  title: string;
  detail: string;
  action: { label: string; href: string };
}

export interface AbcReport {
  period_days: number;
  total_revenue: number;
  summary: { class: 'A' | 'B' | 'C'; products: number; revenue: number; share_pct: number }[];
  items: {
    product_id: number;
    sku: string;
    name: string;
    category: string;
    revenue: number;
    units: number;
    share_pct: number;
    cumulative_pct: number;
    class: 'A' | 'B' | 'C';
  }[];
}

export interface ValuationReport {
  categories: {
    category: string;
    products: number;
    units: number;
    cost_value: number;
    retail_value: number;
    excess_value: number;
  }[];
  totals: { units: number; cost_value: number; retail_value: number; excess_value: number };
}

export interface SlowMover {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  status: StockStatus;
  stock_on_hand: number;
  days_of_cover: number | null;
  stock_value: number;
  last_sale_date: string | null;
  days_since_last_sale: number | null;
}

export interface SupplierPerformance {
  supplier_id: number;
  name: string;
  country: string | null;
  quoted_lead_time_days: number;
  avg_actual_lead_time_days: number | null;
  orders_received: number;
  on_time_rate_pct: number | null;
  open_orders: number;
  open_order_value: number;
  spend_total: number;
}

export interface MonthlySales {
  month: string;
  revenue: number;
  units: number;
  gross_profit: number;
}

// --- accounts -------------------------------------------------------------------

export type Role = 'owner' | 'manager' | 'staff';

export type Permission =
  | 'view'
  | 'record_sales'
  | 'adjust_stock'
  | 'receive_orders'
  | 'manage_catalog'
  | 'manage_purchasing'
  | 'import_data'
  | 'view_analytics'
  | 'manage_team'
  | 'manage_business';

export interface CurrencyInfo {
  code: string;
  name: string;
  symbol: string;
  decimals: number;
  featured: boolean;
}

export interface BusinessInfo {
  id: number;
  name: string;
  industry: string;
  country: string;
  country_name: string;
  currency: CurrencyInfo;
  is_demo: boolean;
  expires_at: string | null;
}

export interface Me {
  user: { id: number; email: string; full_name: string; is_demo: boolean };
  business: BusinessInfo | null;
  role: Role | null;
  permissions: Permission[];
  memberships: { business_id: number; business_name: string; role: Role; is_demo: boolean }[];
}

export interface PublicConfig {
  signup_enabled: boolean;
  demo_enabled: boolean;
  email_enabled: boolean;
  currencies: CurrencyInfo[];
  countries: { code: string; name: string; currency: string }[];
  industries: string[];
}

export interface TeamMember {
  id: number;
  user_id: number;
  full_name: string;
  email: string;
  role: Role;
  is_active: boolean;
  joined: string | null;
  is_you: boolean;
}

export interface PendingInvitation {
  id: number;
  email: string;
  role: Role;
  created_at: string;
  expires_at: string;
  invited_by: string | null;
}

export interface Team {
  members: TeamMember[];
  invitations: PendingInvitation[];
  email_enabled: boolean;
}

export interface InvitationInfo {
  business_name: string;
  email: string;
  role: Role;
  invited_by: string | null;
  account_exists: boolean;
}
