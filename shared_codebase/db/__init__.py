from .connection import get_connection, DB_PATH
from .schema import init_db

# Automatically initialize database schema when DB package is imported
init_db()
