import duckdb

conn = duckdb.connect("prices.duckdb", read_only=True)
print("=== TABLES IN DUCKDB ===")
tables = conn.execute("SHOW TABLES").fetchall()
print(tables)

for t in tables:
    tname = t[0]
    print(f"\n=== COLUMNS IN TABLE '{tname}' ===")
    cols = conn.execute(f"PRAGMA table_info({tname})").fetchall()
    for c in cols:
        print(f" - Column Name: {c[1]} | Type: {c[2]}")

    print(f"\n=== FIRST 3 ROWS IN '{tname}' ===")
    df_sample = conn.execute(f"SELECT * FROM {tname} LIMIT 3").df()
    print(df_sample)

conn.close()