# app.py
import os
import sqlite3
import time
import streamlit as st
from setup_db import create_database, DB_PATH
from run_agent import sql_agent
from eval import EVAL_CASES, _run_gold_sql, _results_match

# Page Configuration (must be the first Streamlit call)
st.set_page_config(
    page_title="Bank Analytics SQL Agent",
    layout="wide",
)

# Initialize database only if it does not exist yet
create_database(force=False)

st.title("Bank Analytics SQL Agent")
st.markdown(
    "Natural-language analytics for **customers, accounts, transactions, fraud flags, and loans** "
    "powered by **Groq & LangGraph** over SQLite."
)

# Session State initialization
if "web_history" not in st.session_state:
    st.session_state.web_history = []
if "graph_history" not in st.session_state:
    st.session_state.graph_history = []
if "pending_question" not in st.session_state:
    st.session_state.pending_question = None

SAMPLE_QUESTIONS = [
    "Which customer segment has the highest total account balance?",
    "Show all flagged transactions with customer name, merchant, and amount.",
    "List all active or defaulted loans with customer names and remaining balances.",
    "What is the total spending by transaction category in 2026?",
    "Which customers have a credit score above 750 and a Money Market account?",
]

# Sidebar: Navigation at the very top, followed by Database Inspector & Controls
with st.sidebar:
    page = st.radio("Navigation", ["SQL Analyst", "Evaluation Metrics"])
    st.divider()

    st.header("Bank Database Inspector")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("Reset DB", use_container_width=True):
            create_database(force=True)
            st.success("Database reset.")
            st.rerun()
    with col2:
        if st.button("Clear Chat", use_container_width=True):
            st.session_state.web_history = []
            st.session_state.graph_history = []
            st.rerun()

    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            tables = [
                ("Customers", "customers"),
                ("Accounts", "accounts"),
                ("Transactions", "transactions"),
                ("Loans", "loans"),
            ]
            for label, table_name in tables:
                rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table_name}").fetchall()]
                with st.expander(f"{label} ({len(rows)})"):
                    st.dataframe(rows, use_container_width=True)
            conn.close()
        except Exception as e:
            st.error(f"DB Inspector Error: {e}")

    st.divider()
    st.subheader("Sample Questions")
    for q in SAMPLE_QUESTIONS:
        if st.button(q, use_container_width=True):
            st.session_state.pending_question = q

if page == "Evaluation Metrics":
    st.subheader("Agent Evaluation Suite")
    st.markdown(
        "Run the 8-case benchmark against `bank.db` to measure **Guardrail Accuracy**, "
        "**SQL Execution Success**, **Exact Result Accuracy**, and **Latency**."
    )
    if st.button("Run Evaluation Suite", type="primary"):
        results_rows = []
        guardrail_correct = 0
        in_scope_total = 0
        exec_success = 0
        exact_match = 0
        total_attempts = 0
        latencies = []

        progress = st.progress(0, text="Running evaluation cases...")
        for idx, case in enumerate(EVAL_CASES):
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
                config={"configurable": {"thread_id": f"ui_eval_{case['id']}"}},
            )
            elapsed = time.perf_counter() - t0
            latencies.append(elapsed)

            is_rejected = res.get("error_feedback") == "OUT_OF_SCOPE"
            if case["in_scope"]:
                in_scope_total += 1
                if not is_rejected:
                    guardrail_correct += 1
                total_attempts += res.get("attempt_count", 0)
                db_rows = res.get("db_results")
                if db_rows is not None and not res.get("error_feedback"):
                    exec_success += 1
                    matched = _results_match(db_rows, _run_gold_sql(case["gold_sql"]))
                    if matched:
                        exact_match += 1
                    status = "PASS" if matched else "MISMATCH"
                else:
                    status = "FAIL"
            else:
                if is_rejected:
                    guardrail_correct += 1
                    status = "PASS (Rejected)"
                else:
                    status = "FAIL (Not Rejected)"

            results_rows.append({
                "Case ID": case["id"],
                "Question": case["question"],
                "Status": status,
                "Attempts": res.get("attempt_count", 0),
                "Latency (s)": round(elapsed, 2),
            })
            progress.progress((idx + 1) / len(EVAL_CASES), text=f"Completed {idx + 1}/{len(EVAL_CASES)}")

        total = len(EVAL_CASES)
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Guardrail Accuracy", f"{guardrail_correct / total * 100:.1f}%")
        m2.metric("SQL Exec Success", f"{exec_success / in_scope_total * 100:.1f}%")
        m3.metric("Exact Accuracy", f"{exact_match / in_scope_total * 100:.1f}%")
        m4.metric("Avg Attempts", f"{total_attempts / in_scope_total:.2f}")
        m5.metric("Avg Latency", f"{sum(latencies) / total:.2f}s")
        st.dataframe(results_rows, use_container_width=True)
    st.stop()

# Render Chat History
for message in st.session_state.web_history:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("data"):
            with st.expander(f"View Data ({len(message['data'])} rows)"):
                st.dataframe(message["data"], use_container_width=True)
        if message.get("sql"):
            st.code(message["sql"], language="sql")

# Accept input from chat box or sample question button
user_question = st.chat_input("Ask about accounts, flagged transactions, loans, or customer segments...")
if not user_question and st.session_state.pending_question:
    user_question = st.session_state.pending_question
    st.session_state.pending_question = None

if user_question:
    with st.chat_message("user"):
        st.markdown(user_question)
    st.session_state.web_history.append({"role": "user", "content": user_question})

    with st.chat_message("assistant"):
        verbose_expander = st.expander("Agent Processing Logs", expanded=True)
        explanation_placeholder = st.empty()
        data_placeholder = st.empty()
        sql_placeholder = st.empty()

        initial_state = {
            "user_question": user_question,
            "attempt_count": 0,
            "error_feedback": None,
            "generated_sql": None,
            "db_results": None,
            "final_explanation": None,
            "chat_history": st.session_state.graph_history,
        }

        unique_id = f"turn_{len(st.session_state.web_history)}"
        config = {"configurable": {"thread_id": unique_id}}
        output = {}

        with verbose_expander:
            status_logs = st.container()
            for event in sql_agent.stream(initial_state, config=config, stream_mode="updates"):
                for node_name, node_output in event.items():
                    if node_output:
                        output.update(node_output)

                    if node_name == "guardrail":
                        if node_output.get("error_feedback") == "OUT_OF_SCOPE":
                            status_logs.error("**Guardrail Node**: Question evaluated as OUT OF SCOPE.")
                        else:
                            status_logs.success("**Guardrail Node**: Question approved.")

                    elif node_name == "generate_query":
                        attempt = node_output.get("attempt_count", 1)
                        status_logs.info(f"**Generation Node (Attempt {attempt}/3)**: Drafting SQLite query...")
                        status_logs.code(node_output.get("generated_sql"), language="sql")

                    elif node_name == "execute_query":
                        if node_output.get("error_feedback"):
                            status_logs.warning(
                                f"**Execution Node**: `{node_output.get('error_feedback')}`"
                            )
                        else:
                            status_logs.success(
                                f"**Execution Node**: Returned {len(node_output.get('db_results', []))} rows."
                            )

                    elif node_name == "verify_results":
                        if node_output.get("error_feedback"):
                            status_logs.warning(
                                f"**Verification Node**: {node_output.get('error_feedback')} — retrying..."
                            )
                        else:
                            status_logs.success("**Verification Node**: Query logic verified.")

                    elif node_name == "explain_results":
                        status_logs.info("**Explanation Node**: Formatting final answer...")

        # Render Final Output
        if output.get("error_feedback") == "OUT_OF_SCOPE":
            refusal_text = (
                "This request cannot be answered with the current bank database schema. "
                "Please ask about customers, accounts, transactions, or loans."
            )
            explanation_placeholder.markdown(refusal_text)
            st.session_state.web_history.append({"role": "assistant", "content": refusal_text})

        elif output.get("error_feedback") and output.get("attempt_count", 0) >= 3:
            err_msg = (
                f"**Self-Healing Exhausted**: Failed after 3 attempts. "
                f"Last error: `{output.get('error_feedback')}`"
            )
            explanation_placeholder.error(err_msg)
            st.session_state.web_history.append({"role": "assistant", "content": err_msg})

        elif output.get("final_explanation"):
            final_ans = output["final_explanation"]
            final_sql = output.get("generated_sql")
            db_rows = output.get("db_results") or []

            explanation_placeholder.markdown(final_ans)
            if db_rows:
                with data_placeholder.expander(f"View Data ({len(db_rows)} rows)"):
                    st.dataframe(db_rows, use_container_width=True)
            if final_sql:
                sql_placeholder.code(final_sql, language="sql")

            st.session_state.web_history.append({
                "role": "assistant",
                "content": final_ans,
                "data": db_rows,
                "sql": final_sql,
            })
            st.session_state.graph_history.append({
                "question": user_question,
                "sql": final_sql,
            })
