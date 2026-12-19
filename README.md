# ChainCast AI

Inventory and supply chain decision support for small and mid-sized businesses. ChainCast forecasts demand from your sales history, flags products that are running low or tying up cash, recommends what to reorder and how much, and lets you test what happens if demand spikes or a supplier runs late.

Each business gets its own private workspace with its own team, roles and currency. Everything runs on free, local software. The optional AI assistant uses [Ollama](https://ollama.com) on your own machine; without it, every feature (including the assistant) still works.

## Features

| Area | What it does |
|---|---|
| **Dashboard** | Revenue, units, gross margin and inventory value with period-over-period change; 90-day revenue trend; inventory health; top products; prioritised insights. |
| **Inventory** | Products with search, filters, sorting and CSV export. Stock status per product: healthy, low, out of stock, overstock, no demand. Stock adjustments with a reason and an audit trail. |
| **Suppliers** | Lead time, reliability and contact details. Delivery performance computed from received purchase orders. |
| **Sales** | Record sales (stock is deducted, overselling is blocked), filter history, import CSV with per-row error reporting. |
| **Purchase orders** | Draft → ordered → received / cancelled. Receiving an order adds stock and logs an adjustment. |
| **Reorder planner** | Products at or below their reorder point after stock already on order, with urgency, order-by date and a quantity rounded to the supplier's minimum order. Selected lines become draft purchase orders in one step. |
| **Demand forecast** | Per product, per category or overall. Damped-trend exponential smoothing with day-of-week seasonality, an 80% prediction interval and a backtest against a seasonal-naive baseline. |
| **What-if simulator** | Apply a demand change (all or one category) and a supplier delay (all or one supplier) over 30–90 days. Compares lost revenue and stockouts with the baseline and lists the extra units to buy now. |
| **Reports** | ABC analysis, inventory valuation, slow movers, supplier performance, monthly sales; every report exports to CSV. |
| **Accounts and teams** | Sign-up, sign-in, password reset, and business onboarding (name, industry, country, currency). Owners invite staff by link, change roles and deactivate access. One person can belong to several businesses and switch between them. |
| **Currencies** | INR, USD, GBP, EUR and AED up front, about 40 more built in, and extra codes through configuration. Amounts are shown in the business's currency with local grouping (₹12,34,567). |
| **Assistant** | Plain-English questions ("What should I reorder?", "Revenue for Audio last month", "Forecast for the USB-C hub"). Answers are computed from the database by a rule-based engine. If Ollama is running, it rephrases the answer, and any reply that introduces a number not present in the data is discarded. |

### How the numbers are calculated

- **Demand rate** comes from the forecast model and is shared by every screen, so the dashboard, planner, simulator and assistant always agree.
- **Safety stock** = 1.645 × σ(daily demand) × √(lead time), for a 95% service level.
- **Reorder point** = daily demand × lead time + safety stock.
- **Order-up-to level** = safety stock + daily demand × (lead time + target days of cover).
- **Overstock**: days of cover exceed max(90, 2 × (lead time + target cover)). **No demand**: no sales in 56 days.
- Sales periods cover complete days only; the current day is excluded until it is over.

### Roles

Permissions are enforced by the API; the interface only hides what a role cannot use.

| | Staff | Manager | Owner |
|---|:-:|:-:|:-:|
| View stock, products, suppliers, orders, forecasts | ✓ | ✓ | ✓ |
| Record sales, adjust stock, receive deliveries | ✓ | ✓ | ✓ |
| Edit products and suppliers, plan and place purchase orders, import CSV | | ✓ | ✓ |
| Reports, simulator, reorder planner, supplier performance | | ✓ | ✓ |
| Invite and manage the team, edit business settings | | | ✓ |

### Data isolation

Every inventory table carries a `business_id`. Database sessions are bound to one business when a request is authorised, and SQLAlchemy hooks then add that business to every query and stamp it on every new row. A query against business data from a session with no business bound is refused rather than run unfiltered, so a forgotten filter fails loudly instead of leaking. The test suite includes a canary that runs every report, forecast and assistant answer with a second business present and checks that none of its data appears.

## Tech stack

- **Frontend:** React 19, TypeScript, Vite, React Router, Recharts, and a hand-written CSS design system.
- **Backend:** FastAPI, SQLAlchemy 2, SQLite (WAL), pandas and NumPy.
- **AI (optional):** Ollama `/api/chat`, default model `llama3.2`.
- **Tests:** pytest, Vitest with Testing Library, and Playwright end-to-end tests.

```
frontend/   React app (src/pages, src/components, src/api)
backend/
  app/
    routers/    HTTP endpoints (auth, businesses, team, products, suppliers, sales, purchase-orders, analytics, assistant)
    services/   accounts, demo workspaces, email, forecasting, inventory, analytics, reports, simulator, assistant
    database.py engine, sessions and tenant isolation    security.py  password hashing, tokens, rate limits
    permissions.py  role → permission map    models.py  SQLAlchemy models    schemas.py  request validation
    manage.py   admin command line    seed.py  sample data generator
  migrations/   Alembic migrations (run automatically on start)
  tests/        unit, API, security and regression tests; e2e/blackbox.py
Dockerfile  render.yaml
```

In production, the backend serves the built frontend, so the whole app is a single service on a single port.

## Running locally

Requirements: Python 3.14 and Node.js 24 (the versions the project is tested on).

```bash
# Backend
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows: .venv\Scripts\pip
.venv/bin/uvicorn app.main:app --reload --port 8000

# Frontend (second terminal)
cd frontend
npm ci
npm run dev                                         # http://localhost:5173
```

On start, the database is created or migrated to the latest schema. Open the app and either create an account, or choose **Explore with sample data** to get a private sample shop (6 fictional suppliers, 40 products, a year of sales) that is deleted after 24 hours. Sample shops are kept apart from real accounts and cannot invite anyone.

Without email configured, password-reset and invitation emails are not sent. Invitation links are always shown to the owner to share. To recover an account, use the admin commands:

```bash
python -m app.manage list-businesses
python -m app.manage reset-password --email someone@example.com   # prints a one-time reset link
python -m app.manage add-owner --business-id 3 --email someone@example.com --name "Their name"
python -m app.manage cleanup-demos
```

API documentation is at http://localhost:8000/api/docs.

### Optional: local AI

```bash
ollama pull llama3.2
ollama serve
```

The sidebar shows whether the model is reachable. Ollama's status is checked every 30 seconds, and the assistant falls back to rule-based answers when Ollama is unavailable.

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `CHAINCAST_DATABASE_URL` | `sqlite:///backend/data/chaincast.db` | SQLAlchemy database URL |
| `CHAINCAST_ENV` | `development` | `production` turns on secure cookies and hides email bodies from logs |
| `CHAINCAST_PUBLIC_URL` | `RENDER_EXTERNAL_URL`, else `http://localhost:5173` | Base URL used in reset and invitation links |
| `CHAINCAST_CLIENT_IP_HEADER` | unset | Header holding the real visitor IP, set by a trusted proxy (`CF-Connecting-IP` on Render); used for rate limits. `X-Forwarded-For` is never trusted |
| `CHAINCAST_SIGNUP_ENABLED` | `true` | Allow new accounts to sign up |
| `CHAINCAST_SESSION_DAYS` | `14` | How long a sign-in lasts |
| `CHAINCAST_DEMO_ENABLED` / `CHAINCAST_DEMO_HOURS` / `CHAINCAST_DEMO_MAX` | `true` / `24` / `50` | Sample workspaces: on/off, lifetime, how many at once |
| `CHAINCAST_EXTRA_CURRENCIES` | empty | Extra ISO currency codes, comma-separated (e.g. `XOF,MNT`); shown with the code as the symbol |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS` | unset | Any SMTP server, for reset and invitation emails |
| `CHAINCAST_CORS_ORIGINS` | `http://localhost:5173,…` | Allowed origins for the dev server |
| `CHAINCAST_FRONTEND_DIST` | `../frontend/dist` | Built frontend served by the API |
| `OLLAMA_ENABLED` | `true` | Use Ollama to rephrase assistant answers |
| `OLLAMA_URL` / `OLLAMA_MODEL` | `http://localhost:11434` / `llama3.2` | Ollama endpoint and model |

## Testing

```bash
cd backend
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest --cov=app             # unit, API, security, regression
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/e2e/blackbox.py http://127.0.0.1:8000   # against a running app (CHAINCAST_ENV=production, fresh database)

cd ../frontend
npm test                                           # component and utility tests
npm run typecheck
```

| Suite | Result |
|---|---|
| Backend (pytest) | 255 passed, 96% line coverage |
| Frontend (Vitest) | 30 passed |
| End-to-end (Playwright, 23 workflows on desktop and mobile) | 23 / 23 passed, no 5xx responses |
| `pip-audit`, `npm audit --omit=dev` | no known vulnerabilities |

The account and tenancy tests cover: every endpoint refusing anonymous requests; the full role × endpoint permission matrix; one business never seeing or changing another's data (through the API and directly through the database layer); sessions, CSRF, rate limits, password reset (single use, newest link only, expiry), invitations and deactivation; and migrations producing exactly the model schema while upgrading an existing single-business database without losing data.

The security tests also cover SQL injection, stored XSS, CSV formula injection, security headers (CSP, frame denial, nosniff), CORS, request-size limits, path traversal and validation errors that do not echo input.

## Deployment

The repository includes a `Dockerfile` (it builds the frontend, then runs the API and serves the built files as a non-root user) and a `render.yaml` Blueprint for a free [Render](https://render.com) web service:

1. Push the repository to GitHub.
2. In Render, choose **New → Blueprint** and select the repository.
3. Render builds the image and checks `/api/health`.

Links in emails use the address Render assigns (`RENDER_EXTERNAL_URL`); set `CHAINCAST_PUBLIC_URL` only for a custom domain. Add the `SMTP_*` variables in the Render dashboard if you want reset and invitation emails.

**The free plan's disk is ephemeral: the database, including every account, is lost on each restart or redeploy.** That is acceptable for a public demo, not for real customers. Before onboarding businesses, attach a persistent disk (a paid Render feature) and point `CHAINCAST_DATABASE_URL` at it, and back that file up.

## Limitations

- SQLite and the in-memory rate limiter assume a single server process. Running several instances needs a shared database (e.g. PostgreSQL) and a shared rate-limit store.
- Email addresses are not verified at sign-up, and sign-up reports when an email is already registered (rate-limited). Password reset needs SMTP; otherwise use `python -m app.manage reset-password`.
- Changing a business's currency changes how amounts are labelled; it does not convert stored amounts.
- Forecasts are statistical and assume the future resembles the past year. Promotions and new products with little history are less accurate; every forecast shows its backtest error.
- Product pickers load at most 200 products, so very large catalogues would need a searchable picker.
