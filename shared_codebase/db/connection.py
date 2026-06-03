import os
import sqlite3

# Stored in the parent shared_codebase/ directory for compatibility
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "context.db")

def get_connection():
    return sqlite3.connect(DB_PATH)
