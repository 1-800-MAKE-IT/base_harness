---
name: sql-style
description: SQLite query style for the sales database.
---
- Name the columns you select; never use SELECT *.
- Use GROUP BY with every aggregate over groups.
- Use ORDER BY with LIMIT for top-N questions.
- Compare dates as ISO strings (YYYY-MM-DD).
- Send one statement per sqlite_query call.
