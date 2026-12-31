-- dataset_period
SELECT MIN(order_date) AS start_date,
               MAX(order_date) AS end_date
        FROM sales_orders;

-- order_status_distribution
SELECT status, COUNT(*) AS order_count
        FROM sales_orders
        GROUP BY status
        ORDER BY status;

-- operational_kpis
SELECT
            COUNT(DISTINCT o.order_id) AS total_orders,
            COUNT(DISTINCT o.customer_id) AS total_customers,
            SUM(d.quantity) AS total_units_sold
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5;

-- currency_scope
SELECT
            COUNT(*) AS shipped_orders,
            SUM(currency_rate_id IS NULL) AS no_fx_orders,
            SUM(currency_rate_id IS NOT NULL) AS fx_orders
        FROM sales_orders
        WHERE status = 5;

-- monetary_kpis
SELECT
            COUNT(DISTINCT o.order_id) AS scoped_orders,
            ROUND(SUM(
                d.quantity * d.unit_price *
                (1 - d.unit_price_discount)
            ), 2) AS net_revenue,
            ROUND(
                SUM(
                    d.quantity * d.unit_price *
                    (1 - d.unit_price_discount)
                ) / NULLIF(COUNT(DISTINCT o.order_id), 0),
                2
            ) AS average_order_value
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5
          AND o.currency_rate_id IS NULL;

-- monthly_revenue
SELECT
            DATE_FORMAT(o.order_date, '%Y-%m') AS month,
            ROUND(SUM(
                d.quantity * d.unit_price *
                (1 - d.unit_price_discount)
            ), 2) AS net_revenue
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5
          AND o.currency_rate_id IS NULL
        GROUP BY DATE_FORMAT(o.order_date, '%Y-%m')
        ORDER BY month;

-- top_products
SELECT
            p.product_id,
            p.product_name,
            SUM(d.quantity) AS units_sold
        FROM order_details d
        JOIN products p
            ON d.product_id = p.product_id
        JOIN sales_orders o
            ON d.order_id = o.order_id
        WHERE o.status = 5
        GROUP BY p.product_id, p.product_name
        ORDER BY units_sold DESC, p.product_id
        LIMIT 10;

-- territory_performance
SELECT
            COALESCE(t.territory_name, 'Unknown') AS territory,
            COUNT(DISTINCT o.order_id) AS total_orders,
            SUM(d.quantity) AS units_sold
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        LEFT JOIN sales_territories t
            ON o.territory_id = t.territory_id
        WHERE o.status = 5
        GROUP BY t.territory_id, t.territory_name
        ORDER BY units_sold DESC;

-- top_customers_no_fx
SELECT
            o.customer_id,
            ROUND(SUM(
                d.quantity * d.unit_price *
                (1 - d.unit_price_discount)
            ), 2) AS historical_revenue
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5
          AND o.currency_rate_id IS NULL
        GROUP BY o.customer_id
        ORDER BY historical_revenue DESC, o.customer_id
        LIMIT 10;

-- subtotal_reconciliation
WITH detail_totals AS (
            SELECT
                order_id,
                SUM(
                    quantity * unit_price *
                    (1 - unit_price_discount)
                ) AS detail_total
            FROM order_details
            GROUP BY order_id
        )
        SELECT
            COUNT(*) AS compared_orders,
            SUM(dt.order_id IS NULL) AS missing_detail_orders,
            SUM(
                ABS(o.subtotal - dt.detail_total) > 0.01
            ) AS mismatched_orders,
            MAX(
                ABS(o.subtotal - dt.detail_total)
            ) AS maximum_difference
        FROM sales_orders o
        LEFT JOIN detail_totals dt
            ON o.order_id = dt.order_id;

-- historical_cost_coverage
WITH line_cost AS (
            SELECT
                d.order_id,
                d.order_detail_id,
                d.quantity,
                d.quantity * d.unit_price *
                    (1 - d.unit_price_discount) AS revenue,
                COUNT(h.product_id) AS cost_matches,
                MAX(h.standard_cost) AS historical_unit_cost
            FROM order_details d
            JOIN sales_orders o
                ON d.order_id = o.order_id
            LEFT JOIN product_cost_history h
                ON d.product_id = h.product_id
                AND o.order_date >= h.start_date
                AND (
                    h.end_date IS NULL
                    OR o.order_date <= h.end_date
                )
            WHERE o.status = 5
              AND o.currency_rate_id IS NULL
            GROUP BY
                d.order_id,
                d.order_detail_id,
                d.quantity,
                d.unit_price,
                d.unit_price_discount
        )
        SELECT
            COUNT(*) AS total_lines,
            SUM(cost_matches = 1) AS covered_lines,
            SUM(cost_matches = 0) AS missing_cost_lines,
            SUM(cost_matches > 1) AS ambiguous_cost_lines,
            ROUND(
                100 * SUM(cost_matches = 1)
                / NULLIF(COUNT(*), 0), 2
            ) AS cost_coverage_pct,
            ROUND(SUM(
                CASE WHEN cost_matches = 1
                THEN revenue END
            ), 2) AS covered_revenue,
            ROUND(SUM(
                CASE WHEN cost_matches = 1
                THEN quantity * historical_unit_cost END
            ), 2) AS estimated_cost,
            ROUND(SUM(
                CASE WHEN cost_matches = 1
                THEN revenue - quantity * historical_unit_cost END
            ), 2) AS estimated_covered_gross_profit
        FROM line_cost;
