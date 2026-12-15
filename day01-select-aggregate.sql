-- Day 1: select, filter, aggregate
CREATE TABLE orders AS
SELECT * FROM (VALUES
  (1, 'alice', 'books',       2, 18.50, DATE '2026-11-03'),
  (2, 'bob',   'electronics', 1, 240.00, DATE '2026-11-05'),
  (3, 'alice', 'electronics', 1, 95.00,  DATE '2026-11-12'),
  (4, 'carol', 'books',       3, 12.00,  DATE '2026-11-15'),
  (5, 'bob',   'home',        1, 60.00,  DATE '2026-11-20'),
  (6, 'dan',   'books',       1, 22.00,  DATE '2026-11-28'),
  (7, 'carol', 'home',        2, 35.00,  DATE '2026-12-02'),
  (8, 'alice', 'home',        1, 48.00,  DATE '2026-12-06')
) AS t(order_id, customer, category, quantity, unit_price, order_date);

-- Exercise 1: orders in the electronics category

-- Exercise 2: order_id, customer, and revenue = quantity * unit_price

-- Exercise 3: total revenue per category, highest first

-- Exercise 4: total revenue per customer per category

-- Exercise 5: total revenue for December 2026 orders