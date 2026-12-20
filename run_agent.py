# run_agent.py
import re
import sqlite3
import datetime
import streamlit as st
from groq import Groq
from typing import TypedDict, Optional, List, Any
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

DB_PATH = "bank.db"
MODEL_NAME = "openai/gpt-oss-20b"

client = Groq(api_key=st.secrets["GROQ_API_KEY"])

# DATABASE SCHEMA DEFINITION USED BY ALL MODEL NODES
DATABASE_SCHEMA = """
Table: customers
  - customer_id (INTEGER PRIMARY KEY)
  - full_name (TEXT)
  - email (TEXT)
  - age (INTEGER)
  - city (TEXT)
  - segment (TEXT) -- 'Retail', 'Affluent', 'Private', 'Small Business'
  - credit_score (INTEGER)
  - joined_date (DATE) -- YYYY-MM-DD

Table: accounts
  - account_id (INTEGER PRIMARY KEY)
  - customer_id (INTEGER FOREIGN KEY -> customers.customer_id)
  - account_type (TEXT) -- 'Checking', 'Savings', 'Money Market', 'Business'
  - balance (REAL)
  - interest_rate (REAL)
  - status (TEXT) -- 'Active', 'Frozen', 'Closed'
  - opened_date (DATE) -- YYYY-MM-DD

Table: transactions
  - transaction_id (INTEGER PRIMARY KEY)
  - account_id (INTEGER FOREIGN KEY -> accounts.account_id)
  - txn_date (DATE) -- YYYY-MM-DD
  - txn_type (TEXT) -- 'Deposit', 'Withdrawal', 'Transfer', 'Payment', 'Fee'
  - category (TEXT) -- e.g., 'Salary', 'Travel', 'Investment', 'Dining', 'Utilities', 'Groceries', 'Business Revenue', 'Software', 'Rent', 'Healthcare', 'Dividend', 'Overdraft'
  - amount (REAL)
  - merchant (TEXT)
  - is_flagged (INTEGER) -- 1 = flagged for fraud/anomaly, 0 = normal

Table: loans
  - loan_id (INTEGER PRIMARY KEY)
  - customer_id (INTEGER FOREIGN KEY -> customers.customer_id)
  - loan_type (TEXT) -- 'Mortgage', 'Auto', 'Personal', 'Business'
  - principal_amount (REAL)
  - remaining_balance (REAL)
  - interest_rate (REAL)
  - status (TEXT) -- 'Active', 'Paid Off', 'Defaulted'
  - origination_date (DATE) -- YYYY-MM-DD
"""


def _clean_sql(raw_sql: str) -> str:
    """Strip markdown code fences and whitespace from LLM-generated SQL."""
    cleaned = re.sub(r"^```(?:sql)?\s*", "", raw_sql.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return cleaned


def _is_read_only_sql(sql: str) -> bool:
    """Ensure the SQL statement is strictly read-only (SELECT or WITH)."""
    stripped = sql.lstrip().upper()
    if not (stripped.startswith("SELECT") or stripped.startswith("WITH")):
        return False
    forbidden = r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA)\b"
    return not re.search(forbidden, stripped)


# ==========================================
# 1. CORE LLM FUNCTIONS
# ==========================================
def classify_user_intent(user_question: str) -> str:
    system_prompt = f"""You are a Database Security Guardrail for a Banking Analytics Assistant.
Inspect the user's question against the available schema:
{DATABASE_SCHEMA}

Rules:
- Respond with 'APPROVED' if the question can be answered using the tables and columns above (including aggregations, joins, filtering, fraud/flagged transactions, loans, accounts, customer segments, cities, credit scores, etc.).
- Respond with 'REJECTED' ONLY if the question asks to modify/delete data, or asks about completely unrelated external topics/columns that do not exist in the schema (e.g. weather, stock market prices, employee salaries, shipping tracking).
Respond with a single word: APPROVED or REJECTED."""

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_question},
        ],
        temperature=0.0,
    )
    return response.choices[0].message.content.strip().upper()


def get_sql_from_llm(
    user_question: str, error_feedback: Optional[str] = None, history: Optional[list] = None
) -> str:
    today = datetime.date.today().isoformat()
    current_year = datetime.date.today().year

    system_prompt = f"""You are an expert SQLite Data Assistant for a Retail & Commercial Bank.
Convert the user's natural language question into valid, executable, read-only SQLite syntax based on the schema below.

### CURRENT DATE ENVIRONMENT:
- Today's date: {today} (year: {current_year}).
- Dates are stored as 'YYYY-MM-DD' TEXT. Use `strftime('%Y', col)` or `col LIKE '{current_year}-%'` for year filtering.

### DATABASE SCHEMA:
{DATABASE_SCHEMA}

### CRITICAL RULES:
1. READ-ONLY: Only generate SELECT or WITH queries.
2. DESCRIPTIVE ALIASES: Whenever you use an aggregate function (COUNT, SUM, AVG, MIN, MAX), you MUST give it a clear `AS` alias (e.g., `SUM(balance) AS total_balance`).
3. NO COLUMN HALLUCINATIONS: Use ONLY exact table and column names from the schema.
4. NO UNNECESSARY LIMIT: For comparison breakdowns (e.g., by segment, city, category), do NOT add `LIMIT` unless the user asks for top N.
5. RAW SQL ONLY: Return ONLY raw SQL text. Never wrap output in markdown backticks or ```sql.
"""

    messages = [{"role": "system", "content": system_prompt}]

    if history:
        for turn in history[-5:]:
            messages.append({"role": "user", "content": turn.get("question", "")})
            messages.append({"role": "assistant", "content": turn.get("sql", "")})

    messages.append({"role": "user", "content": user_question})

    if error_feedback:
        messages.append({
            "role": "user",
            "content": f"CRITICAL REWRITE REQUIRED: Your previous query failed. Fix instruction: {error_feedback}",
        })

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        temperature=0.0,
    )
    return _clean_sql(response.choices[0].message.content)


def verify_sql_logic(user_question: str, generated_sql: str, db_results: list) -> str:
    system_prompt = """You are a QA Database Auditor.
Check if the generated SQLite query safely and accurately answers the user's question using valid columns and descriptive 'AS' aliases for aggregates.
Note: An empty result list `[]` is valid if no records match the filter criteria — do NOT fail a query just because 0 rows were returned.
Respond with exactly 'PASSED' if the query logic is sound. Otherwise, briefly describe what to fix."""

    user_content = (
        f"Question: {user_question}\n"
        f"Generated SQL: {generated_sql}\n"
        f"Returned Rows ({len(db_results)}): {str(db_results[:10])}"
    )
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        temperature=0.0,
    )
    return response.choices[0].message.content.strip()


def get_english_explanation(user_question: str, generated_sql: str, db_results: list) -> str:
    if not db_results:
        return "No matching records were found in the bank database for your query."

    system_prompt = """You are a concise, accurate Banking Analytics Consultant.
Review the SQL query and structured column-value records carefully and answer the user's question.

CRITICAL INSTRUCTIONS:
1. State the key answer or exact figure in your very first sentence.
2. Read column names carefully (e.g., `total_accounts` is a count, not a dollar amount; `balance` or `amount` is currency in `$`).
3. Use short sentences and clean markdown bullet points. Never display raw Python brackets or dictionary syntax."""

    user_content = (
        f"User Question: {user_question}\n"
        f"Executed SQL: {generated_sql}\n"
        f"Structured Data Results: {str(db_results)}"
    )
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        temperature=0.1,
    )
    return response.choices[0].message.content.strip()


# ==========================================
# 2. STATE & GRAPH DEFINITIONS
# ==========================================
class AgentState(TypedDict):
    user_question: str
    generated_sql: Optional[str]
    error_feedback: Optional[str]
    attempt_count: int
    db_results: Optional[List[Any]]
    final_explanation: Optional[str]
    chat_history: List[dict]


def guardrail_node(state: AgentState) -> dict:
    status = classify_user_intent(state["user_question"])
    if "REJECTED" in status:
        return {"error_feedback": "OUT_OF_SCOPE"}
    return {"error_feedback": None}


def generate_query_node(state: AgentState) -> dict:
    attempt = state.get("attempt_count", 0) + 1
    sql = get_sql_from_llm(
        state["user_question"],
        state.get("error_feedback"),
        state.get("chat_history", []),
    )
    return {"generated_sql": sql, "attempt_count": attempt, "error_feedback": None}


def execute_query_node(state: AgentState) -> dict:
    cleaned_sql = _clean_sql(state.get("generated_sql", ""))
    if not _is_read_only_sql(cleaned_sql):
        return {
            "error_feedback": "Security Policy: Only read-only SELECT queries are permitted.",
            "db_results": None,
            "generated_sql": cleaned_sql,
        }

    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        raw_rows = cursor.execute(cleaned_sql).fetchall()
        structured_results = [dict(row) for row in raw_rows]
        conn.close()
        return {
            "db_results": structured_results,
            "error_feedback": None,
            "generated_sql": cleaned_sql,
        }
    except Exception as e:
        return {
            "error_feedback": f"SQLite Syntax Error: {str(e)}",
            "db_results": None,
            "generated_sql": cleaned_sql,
        }


def verify_results_node(state: AgentState) -> dict:
    if state.get("error_feedback"):
        return {}
    validation = verify_sql_logic(
        state["user_question"], state["generated_sql"], state["db_results"]
    )
    if "PASSED" not in validation.upper():
        return {"error_feedback": validation}
    return {"error_feedback": None}


def explain_results_node(state: AgentState) -> dict:
    explanation = get_english_explanation(
        state["user_question"], state["generated_sql"], state["db_results"]
    )
    return {"final_explanation": explanation}


# ==========================================
# 3. GRAPH CONFIGURATION
# ==========================================
builder = StateGraph(AgentState)
builder.add_node("guardrail", guardrail_node)
builder.add_node("generate_query", generate_query_node)
builder.add_node("execute_query", execute_query_node)
builder.add_node("verify_results", verify_results_node)
builder.add_node("explain_results", explain_results_node)

builder.set_entry_point("guardrail")


def route_after_guardrail(state: AgentState) -> str:
    if state.get("error_feedback") == "OUT_OF_SCOPE":
        return "stop_unsupported"
    return "proceed_to_sql"


builder.add_conditional_edges(
    "guardrail",
    route_after_guardrail,
    {"stop_unsupported": END, "proceed_to_sql": "generate_query"},
)
builder.add_edge("generate_query", "execute_query")
builder.add_edge("execute_query", "verify_results")


def route_after_verification(state: AgentState) -> str:
    if state.get("error_feedback"):
        if state.get("attempt_count", 0) < 3:
            return "retry"
        return "fail"
    return "success"


builder.add_conditional_edges(
    "verify_results",
    route_after_verification,
    {"retry": "generate_query", "fail": END, "success": "explain_results"},
)
builder.add_edge("explain_results", END)

sql_agent = builder.compile(checkpointer=MemorySaver())
