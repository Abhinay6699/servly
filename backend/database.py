import os
import sqlite3
import logging
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("servly.db")

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")

class MockPostgrestResponse:
    def __init__(self, data: List[Dict[str, Any]], count: Optional[int] = None):
        self.data = data
        self.count = count if count is not None else len(data)

class SQLiteTableQuery:
    def __init__(self, conn: sqlite3.Connection, table_name: str):
        self.conn = conn
        self.table_name = table_name
        self._select_cols = "*"
        self._filters: List[tuple] = [] # (col, op, val)
        self._order_by: Optional[str] = None
        self._order_desc: bool = False
        self._limit: Optional[int] = None
        self._offset: Optional[int] = None
        self._action = "SELECT"
        self._insert_data: Optional[Any] = None
        self._update_data: Optional[Dict[str, Any]] = None

    def select(self, cols: str = "*"):
        self._action = "SELECT"
        self._select_cols = cols
        return self

    def eq(self, column: str, value: Any):
        self._filters.append((column, "=", value))
        return self

    def neq(self, column: str, value: Any):
        self._filters.append((column, "!=", value))
        return self

    def order(self, column: str, desc: bool = False):
        self._order_by = column
        self._order_desc = desc
        return self

    def limit(self, count: int):
        self._limit = count
        return self

    def range(self, start: int, end: int):
        self._offset = start
        self._limit = (end - start) + 1
        return self

    def insert(self, values: Any):
        self._action = "INSERT"
        self._insert_data = values
        return self

    def update(self, values: Dict[str, Any]):
        self._action = "UPDATE"
        self._update_data = values
        return self

    def execute(self) -> MockPostgrestResponse:
        cursor = self.conn.cursor()

        if self._action == "INSERT":
            items = self._insert_data if isinstance(self._insert_data, list) else [self._insert_data]
            inserted_rows = []
            for item in items:
                cols = list(item.keys())
                placeholders = ", ".join(["?"] * len(cols))
                col_names = ", ".join(cols)
                vals = [item[c] if not isinstance(item[c], bool) else (1 if item[c] else 0) for c in cols]
                sql = f"INSERT INTO {self.table_name} ({col_names}) VALUES ({placeholders})"
                cursor.execute(sql, vals)
                self.conn.commit()
                last_id = cursor.lastrowid
                
                # Retrieve the newly inserted row
                cursor.execute(f"SELECT * FROM {self.table_name} WHERE id = ?", (last_id,))
                col_headers = [d[0] for d in cursor.description]
                row = cursor.fetchone()
                if row:
                    inserted_rows.append(dict(zip(col_headers, row)))
            return MockPostgrestResponse(inserted_rows)

        elif self._action == "UPDATE":
            set_parts = []
            params = []
            for k, v in self._update_data.items():
                set_parts.append(f"{k} = ?")
                params.append(v if not isinstance(v, bool) else (1 if v else 0))
            
            where_clause = ""
            if self._filters:
                where_parts = []
                for col, op, val in self._filters:
                    where_parts.append(f"{col} {op} ?")
                    params.append(val if not isinstance(val, bool) else (1 if val else 0))
                where_clause = "WHERE " + " AND ".join(where_parts)
            
            # Find affected rows first
            select_sql = f"SELECT id FROM {self.table_name} {where_clause}"
            cursor.execute(select_sql, params[len(self._update_data):])
            affected_ids = [r[0] for r in cursor.fetchall()]

            sql = f"UPDATE {self.table_name} SET {', '.join(set_parts)} {where_clause}"
            cursor.execute(sql, params)
            self.conn.commit()

            # Return updated rows
            updated_rows = []
            if affected_ids:
                placeholders = ", ".join(["?"] * len(affected_ids))
                cursor.execute(f"SELECT * FROM {self.table_name} WHERE id IN ({placeholders})", affected_ids)
                col_headers = [d[0] for d in cursor.description]
                for r in cursor.fetchall():
                    updated_rows.append(dict(zip(col_headers, r)))
            return MockPostgrestResponse(updated_rows)

        else: # SELECT
            where_clause = ""
            params = []
            if self._filters:
                where_parts = []
                for col, op, val in self._filters:
                    where_parts.append(f"{col} {op} ?")
                    params.append(val if not isinstance(val, bool) else (1 if val else 0))
                where_clause = "WHERE " + " AND ".join(where_parts)

            order_clause = ""
            if self._order_by:
                direction = "DESC" if self._order_desc else "ASC"
                order_clause = f"ORDER BY {self._order_by} {direction}"

            limit_clause = ""
            if self._limit is not None:
                limit_clause = f"LIMIT {self._limit}"
                if self._offset is not None:
                    limit_clause += f" OFFSET {self._offset}"

            cols = self._select_cols if self._select_cols != "*" else "*"
            sql = f"SELECT {cols} FROM {self.table_name} {where_clause} {order_clause} {limit_clause}".strip()
            cursor.execute(sql, params)
            col_headers = [d[0] for d in cursor.description] if cursor.description else []
            rows = [dict(zip(col_headers, r)) for r in cursor.fetchall()]
            
            # Format booleans from 1/0
            for r in rows:
                for k, v in r.items():
                    if k in ("is_available", "is_active") and v in (0, 1):
                        r[k] = bool(v)
            return MockPostgrestResponse(rows)


class SQLiteFallbackClient:
    def __init__(self, db_path: str = "servly_local.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._init_schema()

    def _init_schema(self):
        cursor = self.conn.cursor()
        cursor.executescript("""
        CREATE TABLE IF NOT EXISTS service_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            description TEXT,
            icon TEXT DEFAULT 'build',
            base_fee REAL DEFAULT 0.0,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firebase_uid TEXT UNIQUE,
            clerk_id TEXT UNIQUE,
            name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            password TEXT DEFAULT 'firebase_auth',
            role TEXT DEFAULT 'customer',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS helpers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            firebase_uid TEXT UNIQUE,
            user_id INTEGER,
            name TEXT NOT NULL,
            phone TEXT,
            password TEXT,
            service_type TEXT NOT NULL,
            is_available INTEGER DEFAULT 1,
            rating REAL DEFAULT 5.0,
            total_jobs INTEGER DEFAULT 0,
            reliability_score REAL DEFAULT 100.0,
            current_latitude REAL,
            current_longitude REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS service_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            firebase_uid TEXT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            service_type TEXT NOT NULL,
            distance REAL NOT NULL,
            time_of_day INTEGER NOT NULL,
            traffic_level INTEGER NOT NULL,
            problem_description TEXT,
            predicted_eta REAL,
            assigned_helper TEXT DEFAULT 'No helper available',
            assigned_helper_id INTEGER,
            status TEXT DEFAULT 'Requested',
            latitude REAL,
            longitude REAL,
            address TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS status_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER,
            status TEXT NOT NULL,
            changed_by TEXT,
            note TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER,
            helper_name TEXT NOT NULL,
            rating REAL NOT NULL,
            feedback TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)

        # Seed categories if empty
        cursor.execute("SELECT COUNT(*) FROM service_categories")
        if cursor.fetchone()[0] == 0:
            cursor.executescript("""
            INSERT OR IGNORE INTO service_categories (code, name, description, icon, base_fee) VALUES
                ('Roadside', 'Roadside Assistance', 'Towing, battery jumpstart, flat tire, and fuel delivery.', 'car_crash', 49.99),
                ('Electrician', 'Electrical Services', 'Wiring, breakers, switches, and appliance installs.', 'bolt', 59.99),
                ('Plumber', 'Plumbing Support', 'Pipe leaks, unclogging, installations, and fixtures.', 'plumbing', 54.99),
                ('HVAC', 'HVAC & Climate', 'AC repair, heating maintenance, and thermostat setup.', 'ac_unit', 69.99),
                ('Carpenter', 'Carpentry & Woodwork', 'Furniture assembly, doors, cabinetry, and repairs.', 'handyman', 45.00),
                ('General', 'General Maintenance', 'Handyman tasks, odd jobs, and home upkeep.', 'build', 39.99);
            """)

        # Seed helpers if empty
        cursor.execute("SELECT COUNT(*) FROM helpers")
        if cursor.fetchone()[0] == 0:
            cursor.executescript("""
            INSERT OR IGNORE INTO helpers (name, phone, service_type, is_available, rating, total_jobs, reliability_score) VALUES
                ('Marcus Vance', '+1 (555) 234-5678', 'Roadside', 1, 4.95, 128, 98.50),
                ('Elena Rostova', '+1 (555) 345-6789', 'Electrician', 1, 4.90, 94, 96.20),
                ('David Chen', '+1 (555) 456-7890', 'Plumber', 1, 4.88, 115, 95.80),
                ('Sarah Jenkins', '+1 (555) 567-8901', 'HVAC', 1, 4.92, 82, 97.10),
                ('Carlos Mendez', '+1 (555) 678-9012', 'Carpenter', 1, 4.85, 67, 94.00),
                ('Alex Mercer', '+1 (555) 789-0123', 'General', 1, 4.89, 142, 96.50);
            """)

        self.conn.commit()

    def table(self, table_name: str) -> SQLiteTableQuery:
        return SQLiteTableQuery(self.conn, table_name)


# ── Client Resolution ──────────────────────────────────────────

_supabase_client = None
_is_fallback_mode = False
_db_status_message = "Uninitialized"

def init_db():
    global _supabase_client, _is_fallback_mode, _db_status_message
    if not SUPABASE_URL or not SUPABASE_KEY or "mchsykcbiuqmoiprufif" in SUPABASE_URL:
        # Check if project URL actually resolves
        try:
            from supabase import create_client
            client = create_client(SUPABASE_URL, SUPABASE_KEY)
            # Quick probe
            res = client.table("service_categories").select("code").limit(1).execute()
            _supabase_client = client
            _is_fallback_mode = False
            _db_status_message = f"Connected to Supabase ({SUPABASE_URL})"
            logger.info(_db_status_message)
            return _supabase_client
        except Exception as e:
            logger.warning(f"Supabase connection probe failed ({e}). Activating high-reliability local SQLite repository fallback.")
            _supabase_client = SQLiteFallbackClient(os.path.join(os.path.dirname(__file__), "servly_local.db"))
            _is_fallback_mode = True
            _db_status_message = f"Operating in resilient local SQLite fallback mode (Supabase paused/unreachable: {e})"
            return _supabase_client
    else:
        try:
            from supabase import create_client
            _supabase_client = create_client(SUPABASE_URL, SUPABASE_KEY)
            _is_fallback_mode = False
            _db_status_message = f"Connected to Supabase ({SUPABASE_URL})"
            return _supabase_client
        except Exception as e:
            logger.warning(f"Supabase initialization error: {e}. Falling back to SQLite.")
            _supabase_client = SQLiteFallbackClient(os.path.join(os.path.dirname(__file__), "servly_local.db"))
            _is_fallback_mode = True
            _db_status_message = f"Operating in local SQLite fallback mode ({e})"
            return _supabase_client

supabase = init_db()

def get_db_info() -> Dict[str, Any]:
    return {
        "engine": "sqlite_fallback" if _is_fallback_mode else "supabase_postgresql",
        "is_fallback": _is_fallback_mode,
        "status": _db_status_message,
        "supabase_url": SUPABASE_URL if SUPABASE_URL else "Not set"
    }
