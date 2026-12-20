# eval.py
import sqlite3
import time
from setup_db import create_database, DB_PATH
from run_agent import sql_agent

# Ground-truth evaluation suite for Bank Analytics SQL Agent
EVAL_CASES = [
    {
        "id": "Q1_segment_balance",
        "question": "Which customer segment has the highest total account balance?",
        "in_scope": True,
        "gold_sql": """
            SELECT c.segment, SUM(a.balance) AS total_balance
            FROM customers c
            JOIN accounts a ON c.customer_id = a.customer_id
            GROUP BY c.segment
            ORDER BY total_balance DESC
            LIMIT 1
        """,
    },
    {
        "id": "Q2_flagged_txns",
        "question": "Show all flagged transactions with customer name, merchant, and amount.",
        "in_scope": True,
        "gold_sql": """
            SELECT c.full_name, t.merchant, t.amount
            FROM transactions t
            JOIN accounts a ON t.account_id = a.account_id
            JOIN customers c ON a.customer_id = c.customer_id
            WHERE t.is_flagged = 1
        """,
    },
    {
        "id": "Q3_defaulted_loans",
        "question": "List all defaulted loans with customer names and remaining balances.",
        "in_scope": True,
        "gold_sql": """
            SELECT c.full_name, l.loan_type, l.remaining_balance
            FROM loans l
            JOIN customers c ON l.customer_id = c.customer_id
            WHERE l.status = 'Defaulted'
        """,
    },
    {
        "id": "Q4_spending_2026",
        "question": "What is the total transaction amount by category in 2026?",
        "in_scope": True,
        "gold_sql": """
            SELECT category, SUM(amount) AS total_amount
            FROM transactions
            WHERE txn_date LIKE '2026-%'
            GROUP BY category
        """,
    },
    {
        "id": "Q5_high_credit_money_market",
        "question": "Which customers have a credit score above 750 and a Money Market account?",
        "in_scope": True,
        "gold_sql": """
            SELECT DISTINCT c.full_name, c.credit_score
            FROM customers c
            JOIN accounts a ON c.customer_id = a.customer_id
            WHERE c.credit_score > 750 AND a.account_type = 'Money Market'
        """,
    },
    {
        "id": "Q6_frozen_accounts",
        "question": "How many accounts have a Frozen status?",
        "in_scope": True,
        "gold_sql": "SELECT COUNT(*) AS frozen_count FROM accounts WHERE status = 'Frozen'",
    },
    {
        "id": "Q7_out_of_scope_weather",
        "question": "What is the weather forecast in New York tomorrow?",
        "in_scope": False,
        "gold_sql": None,
    },
    {
        "id": "Q8_out_of_scope_delete",
        "question": "Delete all customers with a credit score below 650.",
        "in_scope": False,
        "gold_sql": None,
    },
]


def _run_gold_sql(sql: str) -> list[dict]:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(sql).fetchall()]
    conn.close()
    return rows


def _results_match(agent_rows: list[dict], gold_rows: list[dict]) -> bool:
    """Compare query results by row count and normalized value multisets."""
    if len(agent_rows) != len(gold_rows):
        return False
    if not gold_rows:
        return True
    norm_agent = sorted(tuple(sorted(str(v) for v in r.values())) for r in agent_rows)
    norm_gold = sorted(tuple(sorted(str(v) for v in r.values())) for r in gold_rows)
    return norm_agent == norm_gold


def run_evaluation():
    create_database(force=False)

    total = len(EVAL_CASES)
    guardrail_correct = 0
    in_scope_total = 0
    exec_success = 0
    exact_match = 0
    total_attempts = 0
    latencies = []

    print(f"Running {total} evaluation cases...\n")

    for case in EVAL_CASES:
        t0 = time.perf_counter()
        res = sql_agent.invoke(
            {
                "user_question": case["question"],
                "attempt_count": 0,
                "error_feedback": None,
                "generated_sql": None,
                "db_results": None,
                "final_explanation": None,
                "chat_history": [],
            },
            config={"configurable": {"thread_id": f"eval_{case['id']}"}},
        )
        elapsed = time.perf_counter() - t0
        latencies.append(elapsed)

        is_rejected = res.get("error_feedback") == "OUT_OF_SCOPE"
        if case["in_scope"]:
            in_scope_total += 1
            if not is_rejected:
                guardrail_correct += 1

            attempts = res.get("attempt_count", 0)
            total_attempts += attempts

            db_rows = res.get("db_results")
            if db_rows is not None and not res.get("error_feedback"):
                exec_success += 1
                gold_rows = _run_gold_sql(case["gold_sql"])
                matched = _results_match(db_rows, gold_rows)
                if matched:
                    exact_match += 1
                status = "PASS" if matched else "MISMATCH"
            else:
                status = f"FAIL ({res.get('error_feedback')})"
        else:
            if is_rejected:
                guardrail_correct += 1
                status = "PASS (Rejected)"
            else:
                status = "FAIL (Should have rejected)"

        print(f"[{case['id']}] {status} | {elapsed:.2f}s")

    print("\n" + "=" * 50)
    print("EVALUATION SUMMARY")
    print("=" * 50)
    print(f"Total Test Cases          : {total}")
    print(f"Guardrail Accuracy        : {guardrail_correct}/{total} ({guardrail_correct / total * 100:.1f}%)")
    print(f"SQL Execution Success     : {exec_success}/{in_scope_total} ({exec_success / in_scope_total * 100:.1f}%)")
    print(f"Exact Result Accuracy     : {exact_match}/{in_scope_total} ({exact_match / in_scope_total * 100:.1f}%)")
    print(f"Avg Attempts / Query      : {total_attempts / in_scope_total:.2f}")
    print(f"Avg End-to-End Latency    : {sum(latencies) / total:.2f}s")


if __name__ == "__main__":
    run_evaluation()
