import duckdb
import pandas as pd

con = duckdb.connect("us_stocks_5yr.duckdb")

df = con.execute("""
    SELECT *
    FROM daily_stocks
    WHERE symbol = 'AX'
    ORDER BY date DESC
""").df()

print(df)

con.close()