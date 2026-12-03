-- Идемпотентная схема демо-бота кофейни «Зерно».
-- Все суммы — целые рубли. Даты — ISO 8601 в UTC.

CREATE TABLE IF NOT EXISTS categories (
    id          INTEGER PRIMARY KEY,
    slug        TEXT    NOT NULL UNIQUE,
    title       TEXT    NOT NULL,
    emoji       TEXT,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    is_active   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    slug        TEXT    NOT NULL UNIQUE,
    title       TEXT    NOT NULL,
    description TEXT,
    price_rub   INTEGER NOT NULL CHECK (price_rub >= 0),
    image_url   TEXT,
    is_active   INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS variants (
    id          INTEGER PRIMARY KEY,
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    title       TEXT    NOT NULL,
    price_rub   INTEGER NOT NULL CHECK (price_rub >= 0),
    is_default  INTEGER NOT NULL DEFAULT 0,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_variants_product_title
    ON variants(product_id, title);

CREATE TABLE IF NOT EXISTS addons (
    id          INTEGER PRIMARY KEY,
    slug        TEXT    NOT NULL UNIQUE,
    title       TEXT    NOT NULL,
    price_rub   INTEGER NOT NULL CHECK (price_rub >= 0),
    is_active   INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS product_addons (
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    addon_id    INTEGER NOT NULL REFERENCES addons(id) ON DELETE CASCADE,
    PRIMARY KEY (product_id, addon_id)
);

CREATE TABLE IF NOT EXISTS cart_items (
    id             INTEGER PRIMARY KEY,
    user_id        INTEGER NOT NULL,
    product_id     INTEGER NOT NULL REFERENCES products(id),
    variant_id     INTEGER REFERENCES variants(id),
    addons_json    TEXT    NOT NULL DEFAULT '[]',
    qty            INTEGER NOT NULL CHECK (qty > 0),
    unit_price_rub INTEGER NOT NULL CHECK (unit_price_rub >= 0),
    created_at     TEXT    NOT NULL,
    UNIQUE(user_id, product_id, variant_id, addons_json)
);

CREATE TABLE IF NOT EXISTS orders (
    id                INTEGER PRIMARY KEY,
    code              TEXT    NOT NULL UNIQUE,
    user_id           INTEGER NOT NULL,
    customer_name     TEXT    NOT NULL,
    phone             TEXT    NOT NULL,
    delivery_type     TEXT    NOT NULL CHECK (delivery_type IN ('pickup', 'delivery')),
    address           TEXT,
    desired_at        TEXT    NOT NULL,
    comment           TEXT,
    promo_code        TEXT,
    subtotal_rub      INTEGER NOT NULL,
    discount_rub      INTEGER NOT NULL DEFAULT 0,
    delivery_fee_rub  INTEGER NOT NULL DEFAULT 0,
    total_rub         INTEGER NOT NULL,
    payment_method    TEXT    NOT NULL CHECK (payment_method IN ('card', 'cash')),
    status            TEXT    NOT NULL DEFAULT 'new'
                      CHECK (status IN ('new', 'accepted', 'preparing', 'ready',
                                        'delivering', 'completed', 'cancelled')),
    created_at        TEXT    NOT NULL,
    updated_at        TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
    id             INTEGER PRIMARY KEY,
    order_id       INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_title  TEXT    NOT NULL,
    variant_title  TEXT,
    addons_text    TEXT,
    qty            INTEGER NOT NULL,
    unit_price_rub INTEGER NOT NULL,
    line_total_rub INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS order_status_history (
    id          INTEGER PRIMARY KEY,
    order_id    INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    old_status  TEXT,
    new_status  TEXT    NOT NULL,
    changed_by  INTEGER,
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS promo_codes (
    id               INTEGER PRIMARY KEY,
    code             TEXT    NOT NULL UNIQUE,
    discount_percent INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 100),
    min_total_rub    INTEGER NOT NULL DEFAULT 0,
    valid_until      TEXT,
    is_active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    vk_id      INTEGER PRIMARY KEY,
    first_name TEXT,
    last_name  TEXT,
    phone      TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_products_category_active_sort
    ON products(category_id, is_active, sort_order);

CREATE INDEX IF NOT EXISTS idx_cart_items_user
    ON cart_items(user_id);

CREATE INDEX IF NOT EXISTS idx_orders_user_created
    ON orders(user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_orders_status_created
    ON orders(status, created_at);

CREATE INDEX IF NOT EXISTS idx_order_items_order
    ON order_items(order_id);

CREATE INDEX IF NOT EXISTS idx_promo_codes_code
    ON promo_codes(code);

PRAGMA user_version = 1;
