"""Add new columns to pricing table using sqlite3 directly"""
import sqlite3
import os

db_path = os.path.join(os.path.dirname(__file__), 'database', 'tokenhub.db')
print(f'Database path: {db_path}')

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# Get current columns
cursor.execute("PRAGMA table_info(pricing)")
columns = [row[1] for row in cursor.fetchall()]
print(f'Current columns: {columns}')

# Add missing columns
for col, col_type in [
    ('provider', 'VARCHAR(50) DEFAULT "qwen"'),
    ('api_endpoint', 'VARCHAR(500)'),
    ('context_window', 'INTEGER DEFAULT 32000'),
    ('description', 'TEXT')
]:
    if col not in columns:
        try:
            cursor.execute(f'ALTER TABLE pricing ADD COLUMN {col} {col_type}')
            conn.commit()
            print(f'Added column: {col}')
        except Exception as e:
            print(f'Error adding {col}: {e}')

conn.close()
print('Migration done!')
