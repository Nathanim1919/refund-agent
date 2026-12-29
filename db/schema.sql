-- Money is whole cents. Times are timestamptz.

CREATE TABLE customers (
    id    text PRIMARY KEY,
    name  text NOT NULL,
    email text NOT NULL UNIQUE
);

CREATE TABLE orders (
    id               text PRIMARY KEY,
    customer_id      text NOT NULL REFERENCES customers(id),
    card_fingerprint text NOT NULL,           -- never the card number
    shipping_address text NOT NULL,
    placed_at        timestamptz NOT NULL,
    delivered_at     timestamptz,             -- NULL = not delivered yet
    CHECK (delivered_at >= placed_at)
);
CREATE INDEX ON orders (customer_id);
CREATE INDEX ON orders (card_fingerprint);
CREATE INDEX ON orders (shipping_address);

-- One row per physical item: buying two mugs creates two rows.
CREATE TABLE order_units (
    id          text PRIMARY KEY,
    order_id    text NOT NULL REFERENCES orders(id),
    product     text NOT NULL,
    price_cents integer NOT NULL CHECK (price_cents > 0),  -- price at purchase
    UNIQUE (id, price_cents)                  -- target for refund_items below
);
CREATE INDEX ON order_units (order_id);

CREATE TYPE refund_status AS ENUM (
    'PROPOSED', 'PENDING_REVIEW', 'APPROVED', 'EXECUTING', 'SUCCEEDED',
    'UNKNOWN',    -- the money may have moved
    'FAILED',     -- certain that no money moved
    'DENIED',     -- by policy
    'REJECTED'    -- by a person
);

-- One request is one claim. Its id is also the payment idempotency key.
CREATE TABLE refund_requests (
    id                 text PRIMARY KEY DEFAULT 'req_' || gen_random_uuid(),
    claimed_by         text NOT NULL REFERENCES customers(id),  -- may not own the order
    reason             text NOT NULL,
    status             refund_status NOT NULL DEFAULT 'PROPOSED',
    matched_rules      text[] NOT NULL DEFAULT '{}',
    decided_by         text CHECK (decided_by IN ('AUTO', 'HUMAN')),
    reviewer           text,
    provider_refund_id text UNIQUE,
    created_at         timestamptz NOT NULL DEFAULT now(),
    decided_at         timestamptz,
    paid_at            timestamptz,
    -- A human decision always names the human.
    CHECK ((decided_by IS NOT DISTINCT FROM 'HUMAN') = (reviewer IS NOT NULL)),
    -- Every status after the decision has a decision behind it.
    CHECK ((status IN ('PROPOSED', 'PENDING_REVIEW')) = (decided_by IS NULL)),
    CHECK ((decided_by IS NULL) = (decided_at IS NULL)),
    CHECK (status <> 'REJECTED' OR decided_by = 'HUMAN'),
    CHECK ((status = 'SUCCEEDED') = (paid_at IS NOT NULL))
);
CREATE INDEX ON refund_requests (claimed_by, created_at);
CREATE INDEX ON refund_requests (status, created_at);

CREATE TABLE refund_items (
    request_id    text NOT NULL REFERENCES refund_requests(id),
    order_unit_id text NOT NULL,
    amount_cents  integer NOT NULL,
    active        boolean NOT NULL,           -- set by triggers, not by the app
    PRIMARY KEY (request_id, order_unit_id),
    -- The refund must equal the price paid. Nobody can invent an amount.
    FOREIGN KEY (order_unit_id, amount_cents) REFERENCES order_units (id, price_cents)
);

-- A unit can have only one live or completed refund.
CREATE UNIQUE INDEX one_active_refund_per_unit
    ON refund_items (order_unit_id) WHERE active;

-- History. Rows are added, never changed.
CREATE TABLE refund_events (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id  text NOT NULL REFERENCES refund_requests(id),
    from_status refund_status,                -- NULL = request created
    to_status   refund_status NOT NULL,
    actor       text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON refund_events (request_id, id);

CREATE FUNCTION holds_unit(s refund_status) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$ SELECT s NOT IN ('DENIED', 'REJECTED', 'FAILED') $$;

-- New item: derive "active", and refuse a live refund on someone else's order.
CREATE FUNCTION refund_item_before_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    req refund_requests;
BEGIN
    SELECT * INTO req FROM refund_requests WHERE id = NEW.request_id FOR SHARE;
    NEW.active := holds_unit(req.status);
    IF NEW.active AND NOT EXISTS (
        SELECT 1 FROM order_units u JOIN orders o ON o.id = u.order_id
        WHERE u.id = NEW.order_unit_id AND o.customer_id = req.claimed_by
    ) THEN
        RAISE EXCEPTION 'unit % does not belong to %', NEW.order_unit_id, req.claimed_by
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER refund_item_before_insert BEFORE INSERT ON refund_items
    FOR EACH ROW EXECUTE FUNCTION refund_item_before_insert();

-- Status change: release or hold the units in the same transaction.
CREATE FUNCTION refund_request_sync_items() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE refund_items SET active = holds_unit(NEW.status) WHERE request_id = NEW.id;
    RETURN NULL;
END $$;
CREATE TRIGGER refund_request_sync_items AFTER UPDATE OF status ON refund_requests
    FOR EACH ROW WHEN (holds_unit(OLD.status) <> holds_unit(NEW.status))
    EXECUTE FUNCTION refund_request_sync_items();

CREATE FUNCTION refund_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'refund_events is append-only';
END $$;
CREATE TRIGGER refund_events_append_only BEFORE UPDATE OR DELETE ON refund_events
    FOR EACH ROW EXECUTE FUNCTION refund_events_append_only();
