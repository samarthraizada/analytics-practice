"""SQL Practice Lab: a local practice environment for SQL on DuckDB.

Run from the project folder with the venv active:
    python sql_lab.py
then open http://127.0.0.1:5000

Left pane: master tables. Right pane: problem, editor, results and test cases.
Submit runs your query and a reference query on the same master data, then
checks columns, row count, values and ordering, and explains each failure.
"""

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import re

import duckdb
from flask import Flask, jsonify, request

DB_PATH = Path(__file__).resolve().parent / "sql_lab.duckdb"

SEED = """
CREATE OR REPLACE TABLE customers AS SELECT * FROM (VALUES
 (1,'Alice','West',DATE '2025-01-10','consumer'),
 (2,'Bob','East',DATE '2025-02-03','business'),
 (3,'Carol','West',DATE '2025-02-20','consumer'),
 (4,'Dan',NULL,DATE '2025-03-05','business'),
 (5,'Eve','South',DATE '2025-04-12','consumer'),
 (6,'Frank','East',DATE '2025-05-30','consumer')
) t(customer_id,name,region,signup_date,segment);
CREATE OR REPLACE TABLE products AS SELECT * FROM (VALUES
 (1,'Notebook','stationery',3.50),(2,'Pen','stationery',1.25),(3,'Headphones','electronics',89.99),
 (4,'Charger','electronics',19.99),(5,'Desk Lamp','home',34.00),(6,'Mug','home',9.50)
) t(product_id,name,category,list_price);
CREATE OR REPLACE TABLE orders AS SELECT * FROM (VALUES
 (101,1,DATE '2025-06-01','completed',0),(102,2,DATE '2025-06-03','completed',10),
 (103,1,DATE '2025-06-15','cancelled',0),(104,3,DATE '2025-07-02','completed',NULL),
 (105,4,DATE '2025-07-09','returned',5),(106,5,DATE '2025-08-21','completed',0),
 (107,2,DATE '2025-08-30','completed',10),(108,6,DATE '2025-09-04','completed',0),
 (109,3,DATE '2025-09-18','completed',0),(110,1,DATE '2025-10-02','completed',20)
) t(order_id,customer_id,order_date,status,discount_pct);
CREATE OR REPLACE TABLE order_items AS SELECT * FROM (VALUES
 (1,101,1,4,3.50),(2,101,2,2,1.25),(3,102,3,1,89.99),(4,102,4,2,19.99),(5,103,5,1,34.00),
 (6,104,6,3,9.50),(7,105,2,10,1.25),(8,106,5,1,34.00),(9,106,6,2,9.50),(10,107,3,1,89.99),
 (11,108,1,1,3.50),(12,109,4,1,19.99),(13,109,2,4,1.25),(14,110,6,1,9.50)
) t(order_item_id,order_id,product_id,quantity,unit_price);
CREATE OR REPLACE TABLE events AS SELECT * FROM (VALUES
 (1,TIMESTAMP '2025-06-01 09:00:00','page_view'),(1,TIMESTAMP '2025-06-01 09:02:00','add_to_cart'),
 (1,TIMESTAMP '2025-06-01 09:03:00','purchase'),(1,TIMESTAMP '2025-06-01 14:00:00','page_view'),
 (1,TIMESTAMP '2025-06-01 14:01:00','page_view'),(2,TIMESTAMP '2025-06-03 10:00:00','page_view'),
 (2,TIMESTAMP '2025-06-03 10:05:00','add_to_cart'),(3,TIMESTAMP '2025-07-02 08:00:00','page_view'),
 (3,TIMESTAMP '2025-07-02 08:02:00','purchase'),(3,TIMESTAMP '2025-07-02 08:30:00','page_view'),
 (4,TIMESTAMP '2025-07-09 12:00:00','add_to_cart'),(4,TIMESTAMP '2025-07-09 12:10:00','purchase')
) t(user_id,event_ts,event_type);
CREATE OR REPLACE TABLE employees AS SELECT * FROM (VALUES
 (1,'Grace',NULL,'Exec',250000),(2,'Heidi',1,'Sales',150000),(3,'Ivan',2,'Sales',95000),
 (4,'Judy',2,'Sales',91000),(5,'Ken',3,'Sales',70000),(6,'Liam',1,'Ops',120000),
 (7,'Mia',6,'Ops',80000)
) t(employee_id,name,manager_id,dept,salary);
"""

PROBLEMS = [
    {
        "id": "b1", "level": "Basic", "title": "Customers in the West region",
        "prompt": "Return customer_id, name, region and signup_date for every customer in the West region, sorted by signup_date with the newest first.",
        "hint": "Filter with WHERE region = 'West' and sort with ORDER BY signup_date DESC.",
        "explain": "WHERE filters rows and ORDER BY sets the output order. DESC puts the newest first. Without ORDER BY, the database may return rows in any order, so never rely on the order you inserted them.",
        "ref": "SELECT customer_id, name, region, signup_date FROM customers WHERE region = 'West' ORDER BY signup_date DESC",
        "requires_order": True,
    },
    {
        "id": "b2", "level": "Basic", "title": "Revenue by category",
        "prompt": "Using only completed orders, return each category's revenue, where revenue is quantity x unit_price from order_items. Name the columns category and revenue, round revenue to two decimals, and sort highest first.",
        "hint": "Join order_items to orders for the status and to products for the category, filter first, then GROUP BY category.",
        "explain": "Revenue needs three tables: order_items for quantity and price, orders for status, products for category. The status filter belongs in WHERE, before the aggregation. Use unit_price from order_items, not list_price from products.",
        "ref": "SELECT p.category, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS revenue FROM order_items oi JOIN orders o ON o.order_id = oi.order_id JOIN products p ON p.product_id = oi.product_id WHERE o.status = 'completed' GROUP BY p.category ORDER BY revenue DESC",
        "requires_order": True,
    },
    {
        "id": "b3", "level": "Basic", "title": "Customers with no completed order",
        "prompt": "Return customer_id and name for customers who have no completed order. Customers whose only orders were cancelled or returned still count.",
        "hint": "Use NOT EXISTS with a subquery that checks status = 'completed'.",
        "explain": "Filtering the customers table alone won't do it. Check orders in a subquery, and put the status condition inside the subquery. A status filter applied after the join would hide customers who have only cancelled or returned orders.",
        "ref": "SELECT c.customer_id, c.name FROM customers c WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.customer_id AND o.status = 'completed')",
        "requires_order": False,
    },
    {
        "id": "i1", "level": "Intermediate", "title": "Net revenue per customer",
        "prompt": "For each customer, compute net revenue from completed orders: quantity x unit_price x (1 - discount_pct / 100). Treat a NULL discount as 0. Include customers with no completed orders, showing 0. Round to two decimals. Columns: customer_id, name, net_revenue, sorted by customer_id.",
        "hint": "Start from customers and LEFT JOIN down the chain. Use COALESCE for the discount and for an empty total.",
        "explain": "NULL in arithmetic gives NULL, so one missing discount can silently erase a customer's total. A LEFT JOIN keeps customers with no matching rows. The status condition belongs in the ON clause; in WHERE it would drop those customers.",
        "ref": "SELECT c.customer_id, c.name, ROUND(COALESCE(SUM(oi.quantity * oi.unit_price * (1 - COALESCE(o.discount_pct, 0) / 100.0)), 0), 2) AS net_revenue FROM customers c LEFT JOIN orders o ON o.customer_id = c.customer_id AND o.status = 'completed' LEFT JOIN order_items oi ON oi.order_id = o.order_id GROUP BY c.customer_id, c.name ORDER BY c.customer_id",
        "requires_order": True,
    },
    {
        "id": "i2", "level": "Intermediate", "title": "Running total of completed revenue",
        "prompt": "Return one row per completed order with order_id, order_date, rev (the order's total quantity x unit_price, rounded to two decimals) and running_total (the cumulative rev in order_date, then order_id order, rounded to two decimals). Sort the same way.",
        "hint": "Aggregate to one row per order first, then apply SUM(...) OVER (ORDER BY ...). Window functions run after GROUP BY.",
        "explain": "Window functions run after aggregation. A running total computed over raw line items would count an order's rows separately. Aggregate to one row per order first, then apply the window.",
        "ref": "WITH order_rev AS (SELECT o.order_id, o.order_date, SUM(oi.quantity * oi.unit_price) AS rev FROM orders o JOIN order_items oi ON oi.order_id = o.order_id WHERE o.status = 'completed' GROUP BY o.order_id, o.order_date) SELECT order_id, order_date, ROUND(rev, 2) AS rev, ROUND(SUM(rev) OVER (ORDER BY order_date, order_id), 2) AS running_total FROM order_rev ORDER BY order_date, order_id",
        "requires_order": True,
    },
    {
        "id": "i3", "level": "Intermediate", "title": "Second most recent completed order",
        "prompt": "For each customer with at least two completed orders, return customer_id, order_id and order_date of their second most recent completed order. Sort by customer_id.",
        "hint": "ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date DESC) in a CTE, then filter the row number in an outer query.",
        "explain": "Window functions can't appear in WHERE. Compute the row number in a CTE or subquery, then filter it outside. Filter the status before ranking, so cancelled orders don't take a rank.",
        "ref": "WITH ranked AS (SELECT customer_id, order_id, order_date, ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date DESC) AS rn FROM orders WHERE status = 'completed') SELECT customer_id, order_id, order_date FROM ranked WHERE rn = 2 ORDER BY customer_id",
        "requires_order": True,
    },
    {
        "id": "a1", "level": "Advanced", "title": "Reporting chain size",
        "prompt": "For each employee, count everyone who reports to them directly or indirectly. Return employee_id, name and total_reports, sorted by employee_id. Employees with no reports show 0.",
        "hint": "Use a recursive CTE that starts at each employee and walks manager_id downward. Count the rows, then subtract the employee themselves.",
        "explain": "A recursive CTE starts from an anchor row and repeats a step until nothing new is found. Counting the rows includes the starting employee, so subtract one. The anchor must cover every employee, or leaves and roots drop out.",
        "ref": "WITH RECURSIVE tree AS (SELECT employee_id AS root, employee_id AS member FROM employees UNION ALL SELECT t.root, e.employee_id FROM tree t JOIN employees e ON e.manager_id = t.member) SELECT e.employee_id, e.name, COUNT(*) - 1 AS total_reports FROM tree t JOIN employees e ON e.employee_id = t.root GROUP BY e.employee_id, e.name ORDER BY e.employee_id",
        "requires_order": True,
    },
    {
        "id": "a2", "level": "Advanced", "title": "Sessions with a 30-minute gap",
        "prompt": "Split each user's events into sessions, where a new session starts after more than 30 minutes without an event. Return user_id and the number of sessions, sorted by user_id.",
        "hint": "LAG(event_ts) OVER (PARTITION BY user_id ORDER BY event_ts) gives the previous timestamp. Flag the gaps, then sum the flags.",
        "explain": "Sessionization is a gap problem. Use LAG to compare each event with the previous one for the same user. A user's first event has no previous row, so it must start a session explicitly.",
        "ref": "WITH lagged AS (SELECT user_id, event_ts, LAG(event_ts) OVER (PARTITION BY user_id ORDER BY event_ts) AS prev_ts FROM events), flagged AS (SELECT user_id, CASE WHEN prev_ts IS NULL OR event_ts - prev_ts > INTERVAL 30 MINUTE THEN 1 ELSE 0 END AS is_new FROM lagged) SELECT user_id, SUM(is_new) AS sessions FROM flagged GROUP BY user_id ORDER BY user_id",
        "requires_order": True,
    },
]

DB_FILE = str(DB_PATH)
app = Flask(__name__)


def seed():
    con = duckdb.connect(DB_FILE)
    for stmt in SEED.split(";"):
        if stmt.strip():
            con.execute(stmt)
    con.close()


def connect():
    return duckdb.connect(DB_FILE, read_only=True)


def norm(v):
    """Normalise a value so equal answers compare equal: money to cents, dates as text."""
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, int):
        return v
    if isinstance(v, (float, Decimal)):
        return round(float(v), 2)
    if isinstance(v, datetime):
        return v.isoformat(sep=" ", timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def run(con, sql):
    rel = con.execute(sql)
    cols = [d[0] for d in rel.description]
    rows = [tuple(norm(v) for v in r) for r in rel.fetchall()]
    return cols, rows


def guard(sql):
    s = (sql or "").strip().rstrip(";").strip()
    if not re.match(r"(?is)^(with|select)\b", s):
        raise ValueError("Only one SELECT or WITH query is allowed.")
    if ";" in s:
        raise ValueError("Write one statement only: remove extra semicolons.")
    return s


def grade(p, ucols, urows, rcols, rrows):
    tests = []
    same = [c.lower() for c in rcols] == [c.lower() for c in ucols]
    tests.append({
        "name": "Column names match", "ok": same,
        "detail": "" if same else "Expected " + ", ".join(rcols) + "; got " + ", ".join(ucols) + ".",
    })
    count_ok = len(rrows) == len(urows)
    tests.append({
        "name": "Row count matches", "ok": count_ok,
        "detail": "" if count_ok else "Expected " + str(len(rrows)) + " rows; got " + str(len(urows)) + ".",
    })
    vname = "Rows match in the required order" if p["requires_order"] else "Rows match (order does not matter)"
    if not (same and count_ok):
        tests.append({"name": vname, "ok": False, "detail": "Not compared until columns and row count match."})
    elif p["requires_order"]:
        bad = next((i for i, (a, b) in enumerate(zip(rrows, urows)) if a != b), None)
        detail = "" if bad is None else "Row " + str(bad + 1) + ": expected " + str(rrows[bad]) + "; got " + str(urows[bad]) + "."
        tests.append({"name": vname, "ok": bad is None, "detail": detail})
    else:
        rc, uc = Counter(rrows), Counter(urows)
        missing = list((rc - uc).elements())
        extra = list((uc - rc).elements())
        ok = not missing and not extra
        parts = []
        if missing:
            parts.append("Missing rows, e.g. " + str(missing[0]) + ".")
        if extra:
            parts.append("Unexpected rows, e.g. " + str(extra[0]) + ".")
        tests.append({"name": vname, "ok": ok, "detail": " ".join(parts)})
    return tests


def find_problem(pid):
    return next((p for p in PROBLEMS if p["id"] == pid), None)


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SQL Practice Lab</title>
<style>
:root{--bg:#f5f5f7;--panel:#fff;--text:#1d1d1f;--muted:#555;--dim:#888;--line:#e2e2e6;--input:#fff;--head:#f3f3f6;--accent:#1d4ed8;--badge:#eef0ff;--badgeText:#334;--ok:#15803d;--bad:#b91c1c;--code:#1e1e24;--codeText:#eee;--btn:#fff;--btnBorder:#c9c9cf}
[data-theme="dark"]{--bg:#16171b;--panel:#1f2026;--text:#e6e6ea;--muted:#a1a1aa;--dim:#8b8b95;--line:#33343c;--input:#16171b;--head:#27282f;--accent:#4f7cff;--badge:#2a2d4a;--badgeText:#c7cbff;--ok:#22c55e;--bad:#f87171;--code:#0d0d10;--codeText:#eee;--btn:#25262d;--btnBorder:#3a3b44}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--text);background:var(--bg)}
#app{display:grid;grid-template-columns:400px 1fr;height:100vh}
#schema{background:var(--panel);border-right:1px solid var(--line);overflow:auto;padding:14px}
#schema h3{font-size:12px;margin:0 0 10px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
details.tbl{margin-bottom:14px}
details.tbl summary{cursor:pointer;font-weight:600;font-family:ui-monospace,Consolas,monospace}
#schema table{font-size:11.5px}
#schema th,#schema td{padding:3px 7px}
#schema th{position:static;background:var(--head);text-align:left;vertical-align:bottom}
#schema .scroll{max-height:none;border:1px solid var(--line)}
.type{font-weight:400;color:var(--dim);font-size:10.5px}
.dim{color:var(--dim)}
.cnt{color:var(--dim);font-weight:400;font-size:12px}
main{overflow:auto;padding:18px 22px;display:flex;flex-direction:column;gap:12px}
select,button{font:inherit;padding:6px 10px;border-radius:6px;border:1px solid var(--btnBorder);background:var(--btn);color:var(--text);cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
button:disabled{opacity:.5;cursor:default}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#prompt{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px 14px}
#prompt h2{margin:6px 0 4px;font-size:17px}
.badge{display:inline-block;font-size:11px;padding:2px 8px;border-radius:99px;background:var(--badge);color:var(--badgeText)}
#editor{width:100%;min-height:200px;font:13px/1.5 ui-monospace,Consolas,monospace;padding:10px;border:1px solid var(--btnBorder);border-radius:8px;resize:vertical;background:var(--input);color:var(--text)}
#status{color:var(--muted)}
.test{padding:8px 10px;border-radius:6px;margin:6px 0;background:var(--panel);border:1px solid var(--line)}
.test.ok{border-left:4px solid var(--ok)}
.test.bad{border-left:4px solid var(--bad)}
.test .d{color:var(--muted);font-size:13px;margin-top:3px}
.summary{font-weight:600;font-size:15px;margin-top:4px}
.scroll{overflow:auto;max-height:300px;background:var(--panel);border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;font-size:12.5px}
th,td{border-bottom:1px solid var(--line);padding:4px 10px;text-align:left;white-space:nowrap}
th{background:var(--head);position:sticky;top:0}
.err{color:var(--bad);font-family:ui-monospace,Consolas,monospace;white-space:pre-wrap}
pre{background:var(--code);color:var(--codeText);padding:10px;border-radius:8px;overflow:auto;font-size:12.5px}
</style>
</head>
<body>
<div id="app">
  <aside id="schema">
    <h3>Master tables</h3>
    <div id="tables">Loading...</div>
  </aside>
  <main>
    <div class="row">
      <select id="pick"></select>
      <span id="progress" class="dim"></span>
      <button id="theme" style="margin-left:auto">Dark mode</button>
    </div>
    <section id="prompt"></section>
    <textarea id="editor" spellcheck="false" placeholder="Write one SELECT or WITH query"></textarea>
    <div class="row">
      <button id="run">Run preview</button>
      <button id="submit" class="primary">Submit</button>
      <button id="reveal">Show answer</button>
      <span id="status"></span>
    </div>
    <div id="tests"></div>
    <div id="preview"></div>
    <div id="answer"></div>
  </main>
</div>
<script>
const $ = id => document.getElementById(id);
let problems = [], current = 0, drafts = {}, busyNow = false;
const esc = s => String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
function lsGet(k){ try { return localStorage.getItem(k); } catch(e) { return null; } }
function lsSet(k,v){ try { localStorage.setItem(k,v); } catch(e) {} }
const solved = new Set(JSON.parse(lsGet("sqlLabSolved") || "[]"));

async function api(path, body) {
  const opts = body ? {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)} : {};
  const r = await fetch(path, opts);
  return r.json();
}
function busy(b){ busyNow = b; ["run","submit","reveal"].forEach(id => $(id).disabled = b); $("status").textContent = b ? "Working..." : ""; }

function renderSchema(tables){
  $("tables").innerHTML = tables.map(t => {
    const head = t.columns.map(c => `<th>${esc(c.name)}<div class="type">${esc(c.type)}</div></th>`).join("");
    const body = t.sample.map(r => "<tr>" + r.map(v => v === null ? '<td><i class="dim">NULL</i></td>' : "<td>" + esc(v) + "</td>").join("") + "</tr>").join("");
    const more = t.rows > t.sample.length ? `<div class="cnt">First ${t.sample.length} of ${t.rows} rows</div>` : "";
    return `<details class="tbl sample" open><summary>${esc(t.name)} <span class="cnt">${t.rows} rows</span></summary>` +
      `<div class="scroll"><table><tr>${head}</tr>${body}</table></div>${more}</details>`;
  }).join("");
}

async function loadState(){
  const s = await api("/api/state");
  problems = s.problems;
  renderSchema(s.tables);
  select(0);
}

function renderPick(){
  $("pick").innerHTML = problems.map((p,i) =>
    `<option value="${i}">${solved.has(p.id) ? "✓ " : ""}${esc(p.level)} · ${esc(p.title)}</option>`).join("");
  $("pick").value = current;
  $("progress").textContent = solved.size + " of " + problems.length + " solved";
}

function select(i){
  current = i;
  const p = problems[i];
  $("prompt").innerHTML = `<span class="badge">${esc(p.level)}</span><h2>${esc(p.title)}</h2><div>${esc(p.prompt)}</div>`;
  const saved = lsGet("sqlLabDraft:" + p.id);
  $("editor").value = saved !== null ? saved : `-- ${p.title}\n`;
  $("tests").innerHTML = ""; $("preview").innerHTML = ""; $("answer").innerHTML = "";
  $("status").textContent = "";
  renderPick();
}

function showTable(t){
  const rows = t.rows.map(r => "<tr>" + r.map(v => v === null ? '<td><i class="dim">NULL</i></td>' : "<td>" + esc(v) + "</td>").join("") + "</tr>").join("");
  $("preview").innerHTML =
    `<div class="scroll"><table><tr>${t.columns.map(c => "<th>" + esc(c) + "</th>").join("")}</tr>${rows}</table></div>` +
    (t.total > t.rows.length ? `<div class="cnt">Showing ${t.rows.length} of ${t.total} rows</div>` : "");
}

function showError(msg, hint){
  $("tests").innerHTML = `<div class="test bad"><b>Query error</b><div class="err">${esc(msg)}</div></div>` +
    (hint ? `<div class="test"><b>Hint:</b> ${esc(hint)}</div>` : "");
}

async function run(){
  if (busyNow) return;
  busy(true);
  const r = await api("/api/run", {sql: $("editor").value});
  busy(false);
  $("tests").innerHTML = "";
  if (r.error) { $("preview").innerHTML = `<div class="err">${esc(r.error)}</div>`; return; }
  showTable({columns:r.columns, rows:r.rows, total:r.total});
  $("status").textContent = r.total + " row(s)";
}

async function submit(){
  if (busyNow) return;
  busy(true);
  const r = await api("/api/submit", {problem_id: problems[current].id, sql: $("editor").value});
  busy(false);
  if (r.error) { $("preview").innerHTML = ""; showError(r.error, r.hint); return; }
  showTable(r.preview);
  let h = `<div class="summary">${r.passed} of ${r.total} test cases passed</div>`;
  r.tests.forEach(t => {
    h += `<div class="test ${t.ok ? "ok" : "bad"}"><b>${t.ok ? "✓" : "✗"} ${esc(t.name)}</b>` +
         (t.ok ? "" : `<div class="d">${esc(t.detail)}</div>`) + `</div>`;
  });
  if (r.passed < r.total) {
    h += `<div class="test"><b>Explanation</b><div class="d">${esc(r.explain)}</div>` +
         `<div class="d"><b>Hint:</b> ${esc(r.hint)}</div></div>`;
  }
  $("tests").innerHTML = h;
  if (r.passed === r.total) {
    solved.add(problems[current].id);
    lsSet("sqlLabSolved", JSON.stringify([...solved]));
    renderPick();
  }
}

async function reveal(){
  const r = await api("/api/reveal", {problem_id: problems[current].id});
  $("answer").innerHTML = `<pre>${esc(r.sql)}</pre>`;
}

$("editor").addEventListener("input", () => lsSet("sqlLabDraft:" + problems[current].id, $("editor").value));
$("pick").onchange = e => select(Number(e.target.value));
$("run").onclick = run;
$("submit").onclick = submit;
$("reveal").onclick = reveal;
function applyTheme(t){
  document.documentElement.setAttribute("data-theme", t);
  $("theme").textContent = t === "dark" ? "Light mode" : "Dark mode";
  lsSet("sqlLabTheme", t);
}
$("theme").onclick = () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
applyTheme(lsGet("sqlLabTheme") === "dark" ? "dark" : "light");
$("editor").addEventListener("keydown", e => {
  if (e.ctrlKey && e.key === "Enter") { e.preventDefault(); submit(); }
  if (e.key === "Tab") {
    e.preventDefault();
    const el = e.target, s = el.selectionStart;
    el.value = el.value.slice(0, s) + "  " + el.value.slice(el.selectionEnd);
    el.selectionStart = el.selectionEnd = s + 2;
    lsSet("sqlLabDraft:" + problems[current].id, el.value);
  }
});
loadState();
</script>
</body>
</html>
"""


@app.get("/")
def index():
    return PAGE


@app.get("/api/state")
def state():
    con = connect()
    tables = []
    names = con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY 1"
    ).fetchall()
    for (name,) in names:
        n = con.execute('SELECT count(*) FROM "' + name + '"').fetchone()[0]
        cols = con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = ? ORDER BY ordinal_position",
            [name],
        ).fetchall()
        sample = con.execute('SELECT * FROM "' + name + '" LIMIT 8').fetchall()
        tables.append({
            "name": name, "rows": n,
            "columns": [{"name": c, "type": t} for c, t in cols],
            "sample": [[norm(v) for v in r] for r in sample],
        })
    con.close()
    problems = [{"id": p["id"], "level": p["level"], "title": p["title"], "prompt": p["prompt"]} for p in PROBLEMS]
    return jsonify({"tables": tables, "problems": problems})


@app.post("/api/run")
def run_route():
    try:
        s = guard((request.get_json() or {}).get("sql", ""))
        con = connect()
        try:
            cols, rows = run(con, s)
        finally:
            con.close()
        return jsonify({"columns": cols, "rows": rows[:50], "total": len(rows)})
    except Exception as e:
        return jsonify({"error": str(e)})


@app.post("/api/submit")
def submit_route():
    data = request.get_json() or {}
    p = find_problem(data.get("problem_id"))
    if p is None:
        return jsonify({"error": "Unknown problem."}), 404
    try:
        s = guard(data.get("sql", ""))
    except ValueError as e:
        return jsonify({"error": str(e), "hint": p["hint"]})
    con = connect()
    try:
        try:
            ucols, urows = run(con, s)
        except Exception as e:
            return jsonify({"error": str(e), "hint": p["hint"]})
        rcols, rrows = run(con, p["ref"])
    finally:
        con.close()
    tests = grade(p, ucols, urows, rcols, rrows)
    return jsonify({
        "tests": tests,
        "passed": sum(1 for t in tests if t["ok"]),
        "total": len(tests),
        "hint": p["hint"],
        "explain": p["explain"],
        "preview": {"columns": ucols, "rows": urows[:50], "total": len(urows)},
    })


@app.post("/api/reveal")
def reveal_route():
    p = find_problem((request.get_json() or {}).get("problem_id"))
    if p is None:
        return jsonify({"error": "Unknown problem."}), 404
    return jsonify({"sql": p["ref"]})


if __name__ == "__main__":
    seed()
    print("SQL Practice Lab running at http://127.0.0.1:5000 (Ctrl+C to stop)")
    app.run(host="127.0.0.1", port=5000, debug=False)
