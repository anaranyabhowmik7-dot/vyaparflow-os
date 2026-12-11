-- ============================================================================
-- VyaparFlow OS — Multi-Tenant PostgreSQL Database Schema (Clean Production)
-- ============================================================================

CREATE TABLE IF NOT EXISTS shops (
    id SERIAL PRIMARY KEY,
    shop_name VARCHAR(255) NOT NULL,
    gstin VARCHAR(15) NOT NULL,
    state_code VARCHAR(2) NOT NULL DEFAULT '37',
    address VARCHAR(300) NOT NULL,
    phone VARCHAR(30) NOT NULL,
    upi_id VARCHAR(120) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    phone VARCHAR(20),
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'OWNER' CHECK (role IN ('OWNER', 'MANAGER', 'STAFF')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS parties (
    id SERIAL PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    party_type VARCHAR(20) NOT NULL DEFAULT 'CUSTOMER' CHECK (party_type IN ('CUSTOMER', 'AGENCY')),
    phone VARCHAR(20) NOT NULL,
    upi_id VARCHAR(120),
    gstin VARCHAR(15),
    state_code VARCHAR(2) NOT NULL DEFAULT '37',
    address VARCHAR(255),
    opening_balance NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    credit_limit NUMERIC(12, 2) NOT NULL DEFAULT 100000.00,
    credit_days INTEGER NOT NULL DEFAULT 30,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS stock_items (
    id SERIAL PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    sku VARCHAR(64) NOT NULL,
    name VARCHAR(255) NOT NULL,
    hsn_code VARCHAR(16) NOT NULL DEFAULT '1512',
    gst_rate NUMERIC(5, 2) NOT NULL DEFAULT 5.00,
    base_unit VARCHAR(20) NOT NULL DEFAULT 'kg',
    pack_unit VARCHAR(20) NOT NULL DEFAULT 'bag',
    units_per_pack NUMERIC(12, 3) NOT NULL DEFAULT 1.000,
    stock_in_base_units NUMERIC(12, 3) NOT NULL DEFAULT 0.000,
    reorder_level NUMERIC(12, 3) NOT NULL DEFAULT 10.000,
    purchase_price NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    wholesale_price NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    CONSTRAINT uq_shop_sku UNIQUE (shop_id, sku)
);

CREATE TABLE IF NOT EXISTS invoices (
    id SERIAL PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    invoice_number VARCHAR(64) NOT NULL,
    invoice_type VARCHAR(20) NOT NULL DEFAULT 'SALE' CHECK (invoice_type IN ('SALE', 'PURCHASE')),
    party_id INTEGER NOT NULL REFERENCES parties(id) ON DELETE RESTRICT,
    subtotal NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    cgst_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    sgst_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    igst_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    grand_total NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    amount_paid NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    is_interstate BOOLEAN NOT NULL DEFAULT FALSE,
    eway_bill_required BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(20) NOT NULL DEFAULT 'UNPAID' CHECK (status IN ('PAID', 'PARTIAL', 'UNPAID')),
    due_date TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_shop_invoice_no UNIQUE (shop_id, invoice_number)
);

CREATE TABLE IF NOT EXISTS invoice_items (
    id SERIAL PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES stock_items(id) ON DELETE RESTRICT,
    product_name VARCHAR(255) NOT NULL,
    hsn_code VARCHAR(16) NOT NULL,
    gst_rate NUMERIC(5, 2) NOT NULL,
    qty NUMERIC(12, 3) NOT NULL CHECK (qty > 0),
    unit_type VARCHAR(20) NOT NULL DEFAULT 'pack' CHECK (unit_type IN ('pack', 'base')),
    base_units_total NUMERIC(12, 3) NOT NULL,
    unit_price NUMERIC(12, 2) NOT NULL,
    taxable_value NUMERIC(12, 2) NOT NULL,
    tax_amount NUMERIC(12, 2) NOT NULL,
    line_total NUMERIC(12, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id SERIAL PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    party_id INTEGER NOT NULL REFERENCES parties(id) ON DELETE CASCADE,
    invoice_id INTEGER REFERENCES invoices(id) ON DELETE SET NULL,
    entry_type VARCHAR(10) NOT NULL CHECK (entry_type IN ('DEBIT', 'CREDIT')),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    payment_mode VARCHAR(30) NOT NULL DEFAULT 'CREDIT_BILL',
    notes VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id SERIAL PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES stock_items(id) ON DELETE CASCADE,
    change_qty NUMERIC(12, 3) NOT NULL,
    reason VARCHAR(64) NOT NULL,
    reference_invoice_id INTEGER REFERENCES invoices(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
