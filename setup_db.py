import os
import sqlite3

DB_PATH = "bank.db"


def create_database(force: bool = False) -> None:
    """Create and seed the bank.db SQLite database with realistic banking data."""
    if os.path.exists(DB_PATH) and not force:
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")

    # Drop existing tables in dependency order
    cursor.execute("DROP TABLE IF EXISTS transactions;")
    cursor.execute("DROP TABLE IF EXISTS loans;")
    cursor.execute("DROP TABLE IF EXISTS accounts;")
    cursor.execute("DROP TABLE IF EXISTS customers;")

    cursor.execute("""
    CREATE TABLE customers (
        customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        age INTEGER NOT NULL,
        city TEXT NOT NULL,
        segment TEXT NOT NULL,
        credit_score INTEGER NOT NULL,
        joined_date DATE NOT NULL
    );
    """)

    cursor.execute("""
    CREATE TABLE accounts (
        account_id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER NOT NULL,
        account_type TEXT NOT NULL,
        balance REAL NOT NULL,
        interest_rate REAL NOT NULL,
        status TEXT NOT NULL,
        opened_date DATE NOT NULL,
        FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
    );
    """)

    cursor.execute("""
    CREATE TABLE transactions (
        transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id INTEGER NOT NULL,
        txn_date DATE NOT NULL,
        txn_type TEXT NOT NULL,
        category TEXT NOT NULL,
        amount REAL NOT NULL,
        merchant TEXT NOT NULL,
        is_flagged INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (account_id) REFERENCES accounts(account_id)
    );
    """)

    cursor.execute("""
    CREATE TABLE loans (
        loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER NOT NULL,
        loan_type TEXT NOT NULL,
        principal_amount REAL NOT NULL,
        remaining_balance REAL NOT NULL,
        interest_rate REAL NOT NULL,
        status TEXT NOT NULL,
        origination_date DATE NOT NULL,
        FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
    );
    """)

    customers_data = [
        ("Aarav Mehta", "aarav.mehta@example.com", 34, "Mumbai", "Private", 810, "2022-03-14"),
        ("Sarah Jenkins", "sarah.jenkins@example.com", 41, "New York", "Affluent", 775, "2021-11-02"),
        ("Marcus Vance", "marcus.vance@example.com", 29, "Chicago", "Retail", 640, "2024-01-19"),
        ("Priya Nair", "priya.nair@example.com", 37, "San Francisco", "Small Business", 745, "2023-06-08"),
        ("Elena Rostova", "elena.rostova@example.com", 45, "Austin", "Private", 825, "2020-09-25"),
        ("David Kim", "david.kim@example.com", 26, "Seattle", "Retail", 690, "2025-02-11"),
        ("Fatima Al-Mansoor", "fatima.m@example.com", 39, "Boston", "Affluent", 760, "2022-08-30"),
    ]
    cursor.executemany("""
    INSERT INTO customers (full_name, email, age, city, segment, credit_score, joined_date)
    VALUES (?, ?, ?, ?, ?, ?, ?);
    """, customers_data)

    accounts_data = [
        (1, "Checking", 48500.00, 0.50, "Active", "2022-03-14"),
        (1, "Money Market", 320000.00, 4.25, "Active", "2022-05-01"),
        (2, "Checking", 22400.00, 0.40, "Active", "2021-11-02"),
        (2, "Savings", 145000.00, 3.80, "Active", "2021-11-10"),
        (3, "Checking", 1850.00, 0.10, "Active", "2024-01-19"),
        (4, "Business", 94000.00, 1.25, "Active", "2023-06-08"),
        (4, "Savings", 38000.00, 3.50, "Active", "2023-07-01"),
        (5, "Money Market", 510000.00, 4.50, "Active", "2020-09-25"),
        (6, "Checking", 4200.00, 0.10, "Frozen", "2025-02-11"),
        (7, "Savings", 112000.00, 3.90, "Active", "2022-08-30"),
    ]
    cursor.executemany("""
    INSERT INTO accounts (customer_id, account_type, balance, interest_rate, status, opened_date)
    VALUES (?, ?, ?, ?, ?, ?);
    """, accounts_data)

    transactions_data = [
        (1, "2026-01-15", "Deposit", "Salary", 18000.00, "Apex Capital Payroll", 0),
        (1, "2026-02-03", "Payment", "Travel", 4200.00, "Emirates Airlines", 0),
        (2, "2026-03-10", "Transfer", "Investment", 25000.00, "Vanguard Brokerage", 0),
        (3, "2026-01-20", "Deposit", "Salary", 9500.00, "TechCorp Inc", 0),
        (3, "2026-02-14", "Payment", "Dining", 320.00, "Le Bernardin", 0),
        (4, "2026-03-01", "Withdrawal", "Utilities", 410.00, "ConEdison", 0),
        (5, "2026-02-18", "Payment", "Groceries", 185.50, "Whole Foods", 0),
        (5, "2026-03-22", "Withdrawal", "Travel", 1450.00, "Unknown Overseas ATM", 1),
        (6, "2026-01-05", "Deposit", "Business Revenue", 32000.00, "Stripe Payout", 0),
        (6, "2026-02-28", "Payment", "Software", 1200.00, "AWS Cloud", 0),
        (6, "2026-03-15", "Payment", "Rent", 4500.00, "Downtown Properties", 0),
        (8, "2026-03-19", "Transfer", "Investment", 50000.00, "Fidelity Wealth", 0),
        (9, "2026-03-05", "Withdrawal", "Transfer", 3900.00, "Unverified Crypto Exchange", 1),
        (9, "2026-03-06", "Fee", "Overdraft", 35.00, "Bank Fee", 0),
        (10, "2026-02-11", "Payment", "Healthcare", 680.00, "Mass General", 0),
        (10, "2026-03-25", "Deposit", "Dividend", 2400.00, "BlackRock Fund", 0),
    ]
    cursor.executemany("""
    INSERT INTO transactions (account_id, txn_date, txn_type, category, amount, merchant, is_flagged)
    VALUES (?, ?, ?, ?, ?, ?, ?);
    """, transactions_data)

    loans_data = [
        (1, "Mortgage", 650000.00, 490000.00, 5.25, "Active", "2022-06-01"),
        (2, "Auto", 45000.00, 12000.00, 4.90, "Active", "2023-04-15"),
        (3, "Personal", 15000.00, 14200.00, 11.50, "Defaulted", "2024-03-10"),
        (4, "Business", 120000.00, 75000.00, 6.75, "Active", "2023-08-20"),
        (5, "Mortgage", 800000.00, 0.00, 3.85, "Paid Off", "2020-10-01"),
        (7, "Auto", 38000.00, 21500.00, 5.10, "Active", "2024-07-12"),
    ]
    cursor.executemany("""
    INSERT INTO loans (customer_id, loan_type, principal_amount, remaining_balance, interest_rate, status, origination_date)
    VALUES (?, ?, ?, ?, ?, ?, ?);
    """, loans_data)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    create_database(force=True)
    print(f"Database '{DB_PATH}' created successfully with banking sample data!")
