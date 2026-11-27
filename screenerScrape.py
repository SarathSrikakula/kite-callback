import duckdb

con = duckdb.connect("us_stocks_5yr.duckdb")

query = """
    SELECT *
    FROM daily_stocks
    WHERE ticker = 'CASH'
    ORDER BY date DESC
    LIMIT 20
"""

result = con.execute(query).fetchall()

for row in result:
    print(row)

con.close()