'''
    Make the databases
    Functions for this...

    ----- basic gist -----
    habit, instance, metric, instance_value
    - each 'habit' has a habit_id, and a parent_id (for sub-habits)
    - each 'metric' has a column for the habit_id it belongs to
    - each 'instance' has a column for the habit_id it belongs to (most relevant sub-habit; linked to parent habits by parent_id of the habit)
    - each 'instance' also has an instance_id
    - each 'instance_value' has a column for the instance_id it belongs to, and a column for the metric_id it belongs to
'''
import sqlite3
from pathlib import Path
import os

# resolve is absolute path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
# DB_PATH = PROJECT_ROOT / 'data' / 'dev.db' # for dev
DB_PATH = Path.home() / ".habitman" / "habitman.db" # better for users
SCHEMA_PATH = PROJECT_ROOT / 'habitman' / 'migrations' / '001_initial.sql'

# apply migrations...

def connect(path: Path = DB_PATH, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open the database with foreign keys enforced (must be set per connection)."""
    path.parent.mkdir(parents=True, exist_ok=True) # create place to store it

    conn = sqlite3.connect(path, check_same_thread=check_same_thread)
    
    # rows can be read by column name (let's Habit(**row) work)
    conn.row_factory = sqlite3.Row 

    # enable foreign key support 
    # (off by default since SQLite added it in late)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

# def make_databases(path: Path = DB_PATH) -> None:
def make_databases(conn: sqlite3.Connection) -> None:
    '''Make the databases if they don't exist'''

    # try:
    # finally:
    #     conn.close()
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    # conn.commit() # redundant given BEGIN ... COMMIT in schema...
    return None

'''
    Extra functions if we need migrations of data in future...
'''


    

