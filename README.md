# Restaurant POS

## Stock Deduction Policy

Recipe stock is reserved when an order is created or edited, and consumed once,
atomically, when it becomes `COMPLETED`. The consumption is protected by an
order-level idempotency record keyed by `order-fulfilled:<order_id>`.

- Active branch recipes are resolved by `branch_id` and `menu_item_id`.
- Recipe quantities are multiplied by order quantity, recipe yield, and waste percentage.
- Reservations cover active order lines only, block stock from other orders, and are
  reconciled when lines change or the order is cancelled.
- `Ingredient.current_stock` is reduced for every recipe ingredient.
- If an ingredient is linked to an existing `inventory_items` row, that stock is also
  reduced and an `inventory_movements` row is created with a dedupe key. The linked
  ingredient and inventory balances stay synchronized on receipt, transfer, and manual
  stock adjustment; a newly linked ingredient inherits the inventory opening balance.
- Completing an order converts its reservations to consumed records in the same transaction;
  reservations belonging to other orders remain protected.
- There is no direct order-line-to-inventory-item mapping, so direct inventory items are not
  deducted independently; recipe-linked inventory rows are deducted alongside ingredients.
- A stock transfer becomes `in_transit` after source stock is deducted, then adds stock to its
  mapped destination SKU only when received. Both steps create idempotent movement records.
- Inventory barcodes are unique within each branch; CSV export is branch-scoped.
- Insufficient stock aborts the transaction and does not create an audit-complete consumption.
- Completion, cancellation, refund, cash shift, stock, and delivery mutations emit
  `audit_logs` entries for traceability.

## Reports and Exports

Sales periods use the `Asia/Vientiane` calendar. Daily and weekly dates use
`YYYY-MM-DD` (weeks start on Monday), monthly dates use `YYYY-MM`, and yearly
dates use `YYYY`. Sales reports can be narrowed by cashier, payment method,
menu item, and category. Item/category filters allocate invoice totals in
proportion to each active line's net item amount; menu rows themselves show the
line net amount. Refund totals are recorded in the period in which the refund
was completed. Cash shifts are included when their open interval overlaps the
report period.

The branch-scoped P&L counts paid invoice subtotals less discounts, adds service
charges and delivery fees, and subtracts completed refunds. Collected tax is
reported separately and excluded from recognized revenue; the refund's tax
portion is estimated pro rata against the original order total and shown
separately. Recipe ingredient costs are snapshotted when stock is consumed. Older consumption snapshots
without a cost, or completed orders without a consumption snapshot, are flagged
so the reported gross profit is not presented as complete.

Excel exports contain Lao text as Unicode. PDF exports require
`REPORT_FONT_PATH` to name a Lao-capable TrueType font available to the backend;
the PDF renderer uses HarfBuzz shaping. In Docker, mount the font into the
backend container and set `REPORT_FONT_PATH` to its in-container path. PDF
exports return an explicit service-unavailable error if the path is unset or
does not identify a file.

## Single-server deployment

The Compose stack runs PostgreSQL 16, the FastAPI backend, and the React frontend.
From the repository root, create a private environment file and set unique
credentials before starting the services:

```sh
cp .env.example .env
chmod 600 .env
```

Set `POSTGRES_PASSWORD`, `JWT_SECRET`, and `SEED_ADMIN_PASSWORD` to different
random values. Hex-encoded random strings work well for the database URL. Set
`CORS_ORIGINS` to the exact browser origins used by the deployment. Keep `.env`
and all database backups out of source control.

Validate and start the stack:

```sh
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

The backend container applies `alembic upgrade head` before starting the API.
For local backend development, run `alembic upgrade head` from `backend/` before
starting the application. The database, backend, and frontend host ports bind to
loopback (`5433`, `8000`, and `8080` by default); PostgreSQL is not exposed on a
public interface. Put a TLS-terminating reverse proxy in front of the frontend
for remote access, and do not change the database bind to a public address.
PostgreSQL data persists in the `postgres_data` Compose volume.

### Backup and restore

Run a consistent custom-format database backup while PostgreSQL is running:

```sh
bash scripts/backup-postgres.sh
```

Backups are stored in the ignored `backups/` directory by default with
owner-only permissions. Set `BACKUP_DIR` to use another directory. Schedule
backups according to the recovery-point objective and protect them like
production data; the script does not encrypt archives.

Restore replaces database objects from the selected archive. Stop the backend
first so it cannot write during restore, then explicitly confirm replacement:

```sh
docker compose stop backend
bash scripts/restore-postgres.sh backups/restaurant_pos_<timestamp>.dump --confirm-replace
docker compose up -d backend
```

Use an archive created from a compatible PostgreSQL version. Keep a separate
copy of important backups before running restore; the confirmation flag is
required because restore replaces existing data.

### Lao font configuration

The same optional host directory is mounted for backend PDF generation and
frontend font serving. Place a licensed Lao-capable TrueType font at
`frontend/public/fonts/Phetsarath_OT.ttf` (font files are intentionally ignored
by Git). For Compose, `REPORT_FONT_HOST_DIR` selects the host directory and
`REPORT_FONT_PATH` defaults to `/app/fonts/Phetsarath_OT.ttf` in the backend.
For local backend development, set `REPORT_FONT_PATH` in `backend/.env` to
`../frontend/public/fonts/Phetsarath_OT.ttf`. PDF export reports an explicit
error if the configured backend font file is unavailable.

### Tests and operational safeguards

Run backend tests from `backend/` with `pytest`; the test fixture creates and
drops a unique PostgreSQL schema when using `DATABASE_URL`. If `TEST_DATABASE_URL`
is set, use a dedicated disposable test database because migrations and test
data are created directly in it. Run frontend checks with:

```sh
cd frontend
npm ci
npm run test:ws
npm run build
```

Use a unique JWT secret and admin password per deployment, rotate credentials
when staff or operators change, and restrict `CORS_ORIGINS` to trusted sites.
Keep the application behind HTTPS in production and retain backups in access-
controlled storage, preferably with a separately encrypted copy.
