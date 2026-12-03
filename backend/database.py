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


# ── Adaptive Supabase Client Wrapper ───────────────────────────

DEFAULT_CATEGORIES = [
    {"id": 1, "code": "Roadside", "name": "Roadside Assistance", "description": "Towing, battery jumpstart, flat tire, and fuel delivery.", "icon": "car_crash", "base_fee": 49.99, "is_active": True},
    {"id": 2, "code": "Electrician", "name": "Electrical Services", "description": "Wiring, breakers, switches, and appliance installs.", "icon": "bolt", "base_fee": 59.99, "is_active": True},
    {"id": 3, "code": "Plumber", "name": "Plumbing Support", "description": "Pipe leaks, unclogging, installations, and fixtures.", "icon": "plumbing", "base_fee": 54.99, "is_active": True},
    {"id": 4, "code": "HVAC", "name": "HVAC & Climate", "description": "AC repair, heating maintenance, and thermostat setup.", "icon": "ac_unit", "base_fee": 69.99, "is_active": True},
    {"id": 5, "code": "Carpenter", "name": "Carpentry & Woodwork", "description": "Furniture assembly, doors, cabinetry, and repairs.", "icon": "handyman", "base_fee": 45.00, "is_active": True},
    {"id": 6, "code": "General", "name": "General Maintenance", "description": "Handyman tasks, odd jobs, and home upkeep.", "icon": "build", "base_fee": 39.99, "is_active": True}
]

import re

class AdaptiveTableQuery:
    def __init__(self, raw_client, raw_builder, table_name: str):
        self._raw_client = raw_client
        self.raw = raw_builder
        self.table_name = table_name
        self._insert_payload = None
        self._update_payload = None

    def select(self, *args, **kwargs):
        self.raw = self.raw.select(*args, **kwargs)
        return self

    def insert(self, values, *args, **kwargs):
        self._insert_payload = values
        self.raw = self.raw.insert(values, *args, **kwargs)
        return self

    def update(self, values, *args, **kwargs):
        self._update_payload = values
        self.raw = self.raw.update(values, *args, **kwargs)
        return self

    def delete(self, *args, **kwargs):
        self.raw = self.raw.delete(*args, **kwargs)
        return self

    def eq(self, *args, **kwargs):
        self.raw = self.raw.eq(*args, **kwargs)
        return self

    def neq(self, *args, **kwargs):
        self.raw = self.raw.neq(*args, **kwargs)
        return self

    def order(self, *args, **kwargs):
        self.raw = self.raw.order(*args, **kwargs)
        return self

    def limit(self, *args, **kwargs):
        self.raw = self.raw.limit(*args, **kwargs)
        return self

    def range(self, *args, **kwargs):
        self.raw = self.raw.range(*args, **kwargs)
        return self

    def execute(self):
        try:
            return self.raw.execute()
        except Exception as e:
            err_str = str(e)

            # 1. Fallback for un-migrated service_categories table
            if self.table_name == "service_categories" and "PGRST205" in err_str:
                logger.info("Supabase schema note: service_categories not in schema cache, serving default catalog.")
                return MockPostgrestResponse(DEFAULT_CATEGORIES)
            
            # 2. Tolerant logging for optional logging tables if un-migrated
            if self.table_name in ("status_history", "ratings") and "PGRST205" in err_str:
                logger.info(f"Supabase schema note: {self.table_name} table pending migration, logging safely.")
                return MockPostgrestResponse([])

            # 3. Iterative column stripping on insert (PGRST204)
            if self._insert_payload and isinstance(self._insert_payload, dict) and "PGRST204" in err_str:
                p = dict(self._insert_payload)
                curr_err = err_str
                while True:
                    match = re.search(r"Could not find the '([^']+)' column", curr_err)
                    if match:
                        missing_col = match.group(1)
                        logger.info(f"Schema compatibility: stripping '{missing_col}' from {self.table_name} insert and retrying...")
                        p.pop(missing_col, None)
                        try:
                            return self._raw_client.table(self.table_name).insert(p).execute()
                        except Exception as retry_err:
                            curr_err = str(retry_err)
                            continue
                    break

            # 4. Fallback on select when filtering by a column that does not exist yet (e.g. firebase_uid)
            if "42703" in err_str and ("firebase_uid" in err_str or "role" in err_str):
                logger.info(f"Schema compatibility: {self.table_name} column pending migration on Supabase. Falling back to base query.")
                return self._raw_client.table(self.table_name).select("*").order("id", desc=True).limit(50).execute()

            raise

class AdaptiveSupabaseClient:
    def __init__(self, raw_client):
        self._raw_client = raw_client

    def table(self, table_name: str) -> AdaptiveTableQuery:
        return AdaptiveTableQuery(self._raw_client, self._raw_client.table(table_name), table_name)



# ── Client Resolution ──────────────────────────────────────────

_supabase_client = None
_is_fallback_mode = False
_db_status_message = "Uninitialized"

def init_db():
    global _supabase_client, _is_fallback_mode, _db_status_message
    is_production = os.getenv("ENVIRONMENT", os.getenv("ENV", "dev")).lower() in ("prod", "production")

    if not SUPABASE_URL or not SUPABASE_KEY:
        message = "Supabase credentials are required but not configured."
        if is_production:
            raise RuntimeError(message)
        logger.warning(message + " Using local SQLite for development.")
        _supabase_client = SQLiteFallbackClient(os.path.join(os.path.dirname(__file__), "servly_local.db"))
        _is_fallback_mode = True
        _db_status_message = "Operating in local SQLite fallback mode (No credentials)"
        return _supabase_client

    try:
        from supabase import create_client
        raw_client = create_client(SUPABASE_URL, SUPABASE_KEY)
        # Probe an operation-critical table before accepting traffic.
        raw_client.table("helpers").select("id").limit(1).execute()
        _supabase_client = AdaptiveSupabaseClient(raw_client)
        _is_fallback_mode = False
        _db_status_message = f"Connected directly to Supabase PostgreSQL ({SUPABASE_URL})"
        logger.info(_db_status_message)
        return _supabase_client
    except Exception as e:
        if is_production:
            logger.exception("Supabase connection failed during production startup.")
            raise RuntimeError("Supabase is unavailable or its schema is not ready; refusing to start with ephemeral SQLite.") from e
        logger.warning(f"Supabase direct connection failed ({e}). Activating SQLite repository fallback for development.")
        _supabase_client = SQLiteFallbackClient(os.path.join(os.path.dirname(__file__), "servly_local.db"))
        _is_fallback_mode = True
        _db_status_message = f"Operating in local SQLite fallback mode (Supabase connection error: {e})"
        return _supabase_client

supabase = init_db()

def get_db_info() -> Dict[str, Any]:
    return {
        "engine": "sqlite_fallback" if _is_fallback_mode else "supabase_postgresql",
        "is_fallback": _is_fallback_mode,
        "status": _db_status_message,
        "supabase_url": SUPABASE_URL if SUPABASE_URL else "Not set"
    }

