import os 
import duckdb 
import pandas as pd 
import sklearn 
con = duckdb.connect() 
con.sql("CREATE TABLE t AS SELECT * FROM range(1000) AS r(i)") 
assert con.sql("SELECT count(*) FROM t").fetchall()[0][0] == 1000 
print("duckdb ok") 
print("pandas", pd.__version__, "| scikit-learn", sklearn.__version__) 
print("ANTHROPIC_API_KEY:", "set" if os.environ.get("ANTHROPIC_API_KEY") else "missing")