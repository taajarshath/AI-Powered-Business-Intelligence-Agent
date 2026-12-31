CREATE DATABASE `adventureworks_bi` CHARACTER SET utf8mb4;
USE `adventureworks_bi`;

CREATE TABLE categories (
    category_id INT PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE subcategories (
    subcategory_id INT PRIMARY KEY,
    category_id INT NOT NULL,
    subcategory_name VARCHAR(100) NOT NULL,
    FOREIGN KEY (category_id)
        REFERENCES categories(category_id)
) ENGINE=InnoDB;

CREATE TABLE products (
    product_id INT PRIMARY KEY,
    product_name VARCHAR(150) NOT NULL,
    product_number VARCHAR(50) NOT NULL,
    subcategory_id INT NULL,
    standard_cost DECIMAL(19,4) NOT NULL,
    list_price DECIMAL(19,4) NOT NULL,
    FOREIGN KEY (subcategory_id)
        REFERENCES subcategories(subcategory_id)
) ENGINE=InnoDB;

CREATE TABLE sales_territories (
    territory_id INT PRIMARY KEY,
    territory_name VARCHAR(100) NOT NULL,
    country_code VARCHAR(10) NOT NULL,
    territory_group VARCHAR(100) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE customers (
    customer_id INT PRIMARY KEY,
    territory_id INT NULL,
    FOREIGN KEY (territory_id)
        REFERENCES sales_territories(territory_id)
) ENGINE=InnoDB;

CREATE TABLE sales_orders (
    order_id INT PRIMARY KEY,
    order_date DATETIME(3) NOT NULL,
    due_date DATETIME(3) NOT NULL,
    ship_date DATETIME(3) NULL,
    status TINYINT NOT NULL,
    online_order_flag BOOLEAN NOT NULL,
    customer_id INT NOT NULL,
    territory_id INT NULL,
    currency_rate_id INT NULL,
    subtotal DECIMAL(19,4) NOT NULL,
    tax_amount DECIMAL(19,4) NOT NULL,
    freight DECIMAL(19,4) NOT NULL,
    FOREIGN KEY (customer_id)
        REFERENCES customers(customer_id),
    FOREIGN KEY (territory_id)
        REFERENCES sales_territories(territory_id),
    INDEX idx_order_date (order_date)
) ENGINE=InnoDB;

CREATE TABLE order_details (
    order_id INT NOT NULL,
    order_detail_id INT NOT NULL,
    quantity INT NOT NULL,
    product_id INT NOT NULL,
    unit_price DECIMAL(19,4) NOT NULL,
    unit_price_discount DECIMAL(12,8) NOT NULL,
    PRIMARY KEY (order_id, order_detail_id),
    FOREIGN KEY (order_id)
        REFERENCES sales_orders(order_id),
    FOREIGN KEY (product_id)
        REFERENCES products(product_id)
) ENGINE=InnoDB;

CREATE TABLE product_cost_history (
    product_id INT NOT NULL,
    start_date DATETIME(3) NOT NULL,
    end_date DATETIME(3) NULL,
    standard_cost DECIMAL(19,4) NOT NULL,
    PRIMARY KEY (product_id, start_date),
    FOREIGN KEY (product_id)
        REFERENCES products(product_id)
) ENGINE=InnoDB;
