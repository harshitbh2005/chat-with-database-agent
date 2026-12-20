# Bank Analytics SQL Agent

An agentic natural-language-to-SQL analytics application built with **LangGraph**, **Groq (`openai/gpt-oss-20b`)**, **SQLite**, and **Streamlit**. Users can query a relational banking database in plain English, inspect generated SQL and execution logs in real time, and run an automated evaluation suite directly from the UI.

## Architecture

The agent is implemented as a stateful **LangGraph** workflow (`run_agent.py`) with a **3-attempt self-healing retry loop**:

1. **Guardrail Node (`guardrail_node`)**: Classifies user intent against the schema to reject out-of-scope or destructive requests (`DELETE`, `DROP`, etc.) before SQL generation.
2. **SQL Generation Node (`generate_query_node`)**: Translates natural language + conversation history into read-only SQLite queries with descriptive `AS` aliases.
3. **Execution Node (`execute_query_node`)**: Enforces read-only SQLite execution (`file:bank.db?mode=ro`) and validates queries against a DML/DDL blocklist (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `PRAGMA`, etc.).
4. **Verification Node (`verify_results_node`)**: Audits the generated SQL and returned rows. If syntax or logic fails, it routes back to `generate_query_node` with error feedback (up to **3 attempts**).
5. **Explanation Node (`explain_results_node`)**: Summarizes the structured query results into concise, business-ready markdown.

## Database Schema (`bank.db`)

Initialized via `setup_db.py`:

- **`customers`**: `customer_id`, `full_name`, `email`, `age`, `city`, `segment` (`Retail`, `Affluent`, `Private`, `Small Business`), `credit_score`, `joined_date`
- **`accounts`**: `account_id`, `customer_id`, `account_type` (`Checking`, `Savings`, `Money Market`, `Business`), `balance`, `interest_rate`, `status` (`Active`, `Frozen`, `Closed`), `opened_date`
- **`transactions`**: `transaction_id`, `account_id`, `txn_date`, `txn_type`, `category`, `amount`, `merchant`, `is_flagged` (`0` or `1` for fraud/anomaly detection)
- **`loans`**: `loan_id`, `customer_id`, `loan_type` (`Mortgage`, `Auto`, `Personal`, `Business`), `principal_amount`, `remaining_balance`, `interest_rate`, `status` (`Active`, `Paid Off`, `Defaulted`), `origination_date`

## Evaluation Metrics (`eval.py`)

Measured across an 8-case benchmark (6 in-scope analytical queries + 2 out-of-scope/destructive queries):

| Metric | Result |
| :--- | :--- |
| **Guardrail Accuracy** | `100.0%` (`8/8`) |
| **SQL Execution Success** | `100.0%` (`6/6`) |
| **Exact Result Accuracy** | `66.7%` (`4/6`) |
| **Avg Attempts / Query** | `1.00` |
| **Avg End-to-End Latency** | `14.76s` |

## Tech Stack

- **Orchestration:** LangGraph (`StateGraph`, `MemorySaver`)
- **LLM Inference:** Groq API (`openai/gpt-oss-20b`)
- **Database:** SQLite3 (read-only URI mode for agent queries)
- **Frontend:** Streamlit (SQL Analyst chat + Evaluation Metrics dashboard + Database Inspector)

## Local Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Add your Groq API key to `.streamlit/secrets.toml`:
   ```toml
   GROQ_API_KEY = "your_groq_api_key"
   ```
3. Run the Streamlit app:
   ```bash
   streamlit run app.py
   ```
4. (Optional) Run the CLI evaluation suite:
   ```bash
   python eval.py
   ```
