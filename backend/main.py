from fastapi import FastAPI, APIRouter, HTTPException, Request, Depends, status, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import time
import asyncio
import joblib
import numpy as np
import bcrypt
import os
import re
import logging
import firebase_admin
from firebase_admin import credentials, auth as firebase_auth
from supabase import create_client, Client

from schemas import (
    ServiceRequest, RequestResponse, StatusUpdate, RatingRequest,
    HelperLogin, AvailabilityUpdate, AcceptRequest, CompleteJob,
    UserRegister, UserLogin, SyncUser, CancelRequest
)
from config import get_settings

# ── Environment & Supabase Config ──────────────────────────────
settings = get_settings()
SUPABASE_URL = settings.supabase_url
SUPABASE_KEY = settings.supabase_key

if not SUPABASE_URL or not SUPABASE_KEY:
    supabase = None
else:
    supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# ── Logging Setup ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("iahrs")

# ── Validation Constants ──────────────────────────────────────
ALLOWED_SERVICE_TYPES = {"Roadside", "Electrician", "Plumber", "HVAC", "Carpenter", "General"}
PHONE_REGEX = re.compile(r"^[\d+\-\s()]{7,20}$")

# ── Firebase Admin Setup ─────────────────────────────────────
cred = credentials.Certificate("iahrs-897a7-firebase-adminsdk-fbsvc-be17877fb9.json")
firebase_admin.initialize_app(cred)
security_scheme = HTTPBearer(auto_error=False)

def verify_firebase_token(credentials: HTTPAuthorizationCredentials = Depends(security_scheme)):
    """Verify Firebase ID token. No mock fallbacks — all requests must be authenticated."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please provide a valid Bearer token."
        )

    token = credentials.credentials
    try:
        decoded_token = firebase_auth.verify_id_token(token)
        return decoded_token
    except Exception as e:
        logger.warning(f"Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired token: {str(e)}"
        )


# ── Rate Limiting Setup ───────────────────────────────────────
limiter = Limiter(key_func=get_remote_address)

# ── App Setup ─────────────────────────────────────────────────
app = FastAPI(title="Servly API", version="1.0.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── Middleware ────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    
    # Log the request details
    logger.info(
        f"{request.client.host} - \"{request.method} {request.url.path}\" "
        f"{response.status_code} - {process_time:.3f}s"
    )
    return response

# CORS: Restrict to known frontend origins
ALLOWED_ORIGINS = [
    "http://localhost:5500",
    "http://localhost:8080",
    "http://127.0.0.1:5500",
    "http://127.0.0.1:8080",
]
# Allow additional origins from environment variable (comma-separated)
extra_origins = os.getenv("CORS_ORIGINS", "")
if extra_origins:
    ALLOWED_ORIGINS.extend([o.strip() for o in extra_origins.split(",") if o.strip()])

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── ML Model Initialization ────────────────────────────────────
try:
    model = joblib.load(settings.model_path)
    logger.info("ETA Prediction model loaded successfully.")
except Exception as e:
    logger.error(f"Failed to load ETA model: {e}")
    model = None


# ── Utility ───────────────────────────────────────────────────
def hash_password(plain: str) -> str:
    """Hash password with bcrypt (salted)."""
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash.
    Also supports legacy SHA-256 hashes for backward compatibility."""
    # Try bcrypt first
    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except (ValueError, TypeError):
        pass
    # Fallback: legacy SHA-256 check (for old accounts)
    import hashlib
    if hashlib.sha256(plain.encode()).hexdigest() == hashed:
        return True
    return False


def validate_phone(phone: str) -> bool:
    """Validate phone number format."""
    return bool(PHONE_REGEX.match(phone))


def validate_service_type(service_type: str) -> str:
    """Validate and normalize service type."""
    if service_type not in ALLOWED_SERVICE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid service type '{service_type}'. Allowed: {', '.join(sorted(ALLOWED_SERVICE_TYPES))}"
        )
    return service_type

# ── WebSocket Manager ─────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        # Maps request_id -> list of active websockets
        self.active_connections: dict[int, list[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, request_id: int):
        await websocket.accept()
        if request_id not in self.active_connections:
            self.active_connections[request_id] = []
        self.active_connections[request_id].append(websocket)

    def disconnect(self, websocket: WebSocket, request_id: int):
        if request_id in self.active_connections:
            if websocket in self.active_connections[request_id]:
                self.active_connections[request_id].remove(websocket)
            if not self.active_connections[request_id]:
                del self.active_connections[request_id]

    async def broadcast_status(self, request_id: int, status: str):
        if request_id in self.active_connections:
            for connection in self.active_connections[request_id]:
                try:
                    await connection.send_json({"request_id": request_id, "status": status})
                except Exception as e:
                    logger.warning(f"Error sending websocket message: {e}")

manager = ConnectionManager()

# ── API Versioning (v1) ───────────────────────────────────────
v1 = APIRouter(prefix="/api/v1")


# ── Root ──────────────────────────────────────────────────────
@app.get("/")
def root():
    return {"message": "Servly API is running"}


@app.on_event("startup")
def startup_check():
    """Check that the users table has required columns for Clerk auth, and auto-add them if missing."""
    import logging
    import requests as http_requests
    logger = logging.getLogger("startup")
    try:
        res = supabase.table("users").select("*").limit(1).execute()
        if res.data:
            cols = list(res.data[0].keys())
            missing = []
            if "clerk_id" not in cols:
                missing.append("clerk_id")
            if "email" not in cols:
                missing.append("email")
            if missing:
                logger.warning(f"USERS TABLE MISSING COLUMNS: {missing}. Attempting to auto-add...")
                print(f"\n{'='*60}")
                print(f"  Auto-adding missing columns to 'users' table: {missing}")
                print(f"{'='*60}\n")
                # Auto-add missing columns via Supabase REST SQL (postgrest rpc)
                sql_statements = []
                if "clerk_id" in missing:
                    sql_statements.append("ALTER TABLE users ADD COLUMN IF NOT EXISTS clerk_id TEXT UNIQUE;")
                    sql_statements.append("CREATE INDEX IF NOT EXISTS idx_users_clerk_id ON users (clerk_id);")
                if "email" in missing:
                    sql_statements.append("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT;")
                    sql_statements.append("CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);")

                full_sql = " ".join(sql_statements)
                # Execute via Supabase REST API (postgREST rpc endpoint)
                rpc_url = f"{SUPABASE_URL}/rest/v1/rpc/exec_sql"
                headers = {
                    "apikey": SUPABASE_KEY,
                    "Authorization": f"Bearer {SUPABASE_KEY}",
                    "Content-Type": "application/json"
                }
                try:
                    rpc_res = http_requests.post(rpc_url, json={"query": full_sql}, headers=headers, timeout=10)
                    if rpc_res.status_code < 300:
                        logger.info(f"Successfully auto-added columns: {missing}")
                        print(f"  ✓ Columns {missing} added successfully!")
                    else:
                        # RPC function may not exist — fall back to printing manual instructions
                        logger.warning(f"Auto-add via RPC failed ({rpc_res.status_code}). Please add columns manually.")
                        print(f"\n  Could not auto-add columns (RPC not available).")
                        print(f"  Please run this SQL in Supabase Dashboard → SQL Editor:\n")
                        for stmt in sql_statements:
                            print(f"    {stmt}")
                        print()
                except Exception as rpc_err:
                    logger.warning(f"Auto-add RPC request failed: {rpc_err}")
                    print(f"\n  Could not auto-add columns. Please run backend/add_columns.sql manually.\n")
            else:
                logger.info("Users table has all required columns (clerk_id, email)")
        else:
            logger.info("Users table is empty — will attempt to verify columns on first user sync.")
    except Exception as e:
        logger.warning(f"Could not check users table schema: {e}")



# ─────────────────────────────────────────────────────────────
#  USER AUTHENTICATION
# ─────────────────────────────────────────────────────────────

@v1.post("/user-register")
@limiter.limit("5/minute")
def user_register(request: Request, user: UserRegister):
    # Validate phone format
    if not validate_phone(user.phone):
        raise HTTPException(status_code=400, detail="Invalid phone number format")

    if len(user.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    if not user.name or len(user.name.strip()) < 2:
        raise HTTPException(status_code=400, detail="Name must be at least 2 characters")

    # Check duplicate phone
    existing = supabase.table("users").select("id").eq("phone", user.phone).execute()
    if existing.data:
        raise HTTPException(status_code=409, detail="Phone number already registered")

    hashed = hash_password(user.password)
    res = supabase.table("users").insert({
        "name":     user.name.strip(),
        "phone":    user.phone.strip(),
        "password": hashed
    }).execute()

    if not res.data:
        raise HTTPException(status_code=500, detail="Failed to create user")

    row = res.data[0]
    logger.info(f"New user registered: id={row['id']}, phone={user.phone}")
    return {
        "status": "success",
        "user": {"id": row["id"], "name": row["name"], "phone": row["phone"]}
    }


@v1.post("/user-login")
@limiter.limit("10/minute")
def user_login(request: Request, user: UserLogin):
    # Fetch user by phone (can't query by hashed password with bcrypt)
    res = supabase.table("users").select("*") \
        .eq("phone", user.phone) \
        .execute()

    if not res.data:
        raise HTTPException(status_code=401, detail="Invalid phone or password")

    row = res.data[0]
    if not verify_password(user.password, row["password"]):
        raise HTTPException(status_code=401, detail="Invalid phone or password")

    logger.info(f"User login: id={row['id']}, phone={user.phone}")
    return {
        "status": "success",
        "user": {"id": row["id"], "name": row["name"], "phone": row["phone"]}
    }


@v1.post("/sync-user")
@limiter.limit("20/minute")
def sync_user(request: Request, data: SyncUser, token_payload: dict = Depends(verify_firebase_token)):
    """
    Sync a Clerk-authenticated user into the Supabase users table.
    If the user (by clerk_id) already exists, return the existing record.
    Otherwise, create a new row.
    Supports Google OAuth users who may only have email (no phone).
    """
    import logging
    logger = logging.getLogger("sync_user")
    logger.info(f"Syncing user: clerk_id={data.firebase_uid}, name={data.name}, phone={data.phone}, email={data.email}")

    try:
        # 1. Check if user already exists by clerk_id
        row = None
        try:
            existing = supabase.table("users").select("*").eq("clerk_id", data.firebase_uid).execute()
            if existing.data:
                row = existing.data[0]
        except Exception as col_err:
            logger.warning("clerk_id column may not exist, skipping clerk_id lookup.")
            
        if row:
            # Update name/email if changed
            updates = {}
            if row.get("name") != data.name:
                updates["name"] = data.name
            if data.email and row.get("email") != data.email:
                updates["email"] = data.email
            if updates:
                try:
                    supabase.table("users").update(updates).eq("id", row["id"]).execute()
                    row.update(updates)
                except Exception:
                    pass # Best effort
            return {
                "status": "success",
                "user": {"id": row["id"], "name": row["name"], "phone": row.get("phone", ""), "email": row.get("email", "")}
            }

        # 2. Check by phone if provided (migration from old accounts)
        if data.phone:
            existing_phone = supabase.table("users").select("*").eq("phone", data.phone).execute()
            if existing_phone.data:
                row = existing_phone.data[0]
                update_data = {"name": data.name}
                try:
                    update_data["clerk_id"] = data.firebase_uid
                    if data.email:
                        update_data["email"] = data.email
                    supabase.table("users").update(update_data).eq("id", row["id"]).execute()
                except Exception:
                    # Columns might not exist — try without clerk_id/email
                    supabase.table("users").update({"name": data.name}).eq("id", row["id"]).execute()
                return {
                    "status": "success",
                    "user": {"id": row["id"], "name": data.name, "phone": row["phone"], "email": data.email or ""}
                }

        # 3. Check by email if provided (Google OAuth returning users)
        if data.email:
            try:
                existing_email = supabase.table("users").select("*").eq("email", data.email).execute()
                if existing_email.data:
                    row = existing_email.data[0]
                    try:
                        supabase.table("users").update({"clerk_id": data.firebase_uid, "name": data.name}).eq("id", row["id"]).execute()
                    except Exception:
                        supabase.table("users").update({"name": data.name}).eq("id", row["id"]).execute()
                    return {
                        "status": "success",
                        "user": {"id": row["id"], "name": data.name, "phone": row.get("phone", ""), "email": row.get("email", "")}
                    }
            except Exception:
                pass  # email column might not exist

        # 4. Create new user
        # Generate a unique dummy phone for Google OAuth users to prevent unique constraint violation
        fallback_phone = data.phone if data.phone else f"google_{data.firebase_uid}"
        
        insert_data = {
            "name":     data.name,
            "phone":    fallback_phone,
            "password": "clerk_auth"  # placeholder, not used for Clerk auth
        }
        
        # Try to include clerk_id and email (columns may or may not exist)
        try:
            insert_data_full = insert_data.copy()
            insert_data_full["clerk_id"] = data.firebase_uid
            if data.email:
                insert_data_full["email"] = data.email
            res = supabase.table("users").insert(insert_data_full).execute()
        except Exception:
            # Fallback: insert without clerk_id/email columns
            res = supabase.table("users").insert(insert_data).execute()

        if not res.data:
            raise HTTPException(status_code=500, detail="Failed to sync user")

        row = res.data[0]
        logger.info(f"New user created in Supabase: id={row['id']}, name={row['name']}")
        return {
            "status": "success",
            "user": {"id": row["id"], "name": row["name"], "phone": row.get("phone", ""), "email": row.get("email", "")}
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Sync user error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to sync user: {str(e)}")


# ─────────────────────────────────────────────────────────────
#  HELPER AUTHENTICATION
# ─────────────────────────────────────────────────────────────

@v1.post("/helper-login")
@limiter.limit("10/minute")
def helper_login(request: Request, helper: HelperLogin):
    res = supabase.table("helpers").select("*") \
        .eq("phone", helper.phone) \
        .eq("password", helper.password) \
        .execute()

    if not res.data:
        raise HTTPException(status_code=401, detail="Invalid phone or password")

    h = res.data[0]
    return {
        "status": "success",
        "helper": {
            "id":           h["id"],
            "name":         h["name"],
            "service_type": h["service_type"],
            "available":    h["is_available"]
        }
    }


# ─────────────────────────────────────────────────────────────
#  SERVICE REQUESTS
# ─────────────────────────────────────────────────────────────

@v1.post("/create-request", response_model=RequestResponse)
@limiter.limit("20/minute")
def create_request(request: Request, data: ServiceRequest, token_payload: dict = Depends(verify_firebase_token)):
    # Validate service type
    validate_service_type(data.service_type)

    # Validate numeric ranges
    if data.distance <= 0 or data.distance > 100:
        raise HTTPException(status_code=400, detail="Distance must be between 0 and 100 km")
    if data.time_of_day < 0 or data.time_of_day > 23:
        raise HTTPException(status_code=400, detail="time_of_day must be 0-23")
    if data.traffic_level < 1 or data.traffic_level > 5:
        raise HTTPException(status_code=400, detail="traffic_level must be 1-5")

    # 1. ML ETA prediction
    import numpy as np
    features = np.array([[data.distance, data.time_of_day, data.traffic_level]])
    predicted_eta = round(float(model.predict(features)[0]), 2)

    # 2. Find best available helper
    helper_res = supabase.table("helpers") \
        .select("*") \
        .eq("service_type", data.service_type) \
        .eq("is_available", True) \
        .order("reliability_score", desc=True) \
        .limit(1) \
        .execute()

    assigned_helper = "No helper available"
    if helper_res.data:
        best = helper_res.data[0]
        assigned_helper = best["name"]
        # Mark as unavailable
        supabase.table("helpers") \
            .update({"is_available": False}) \
            .eq("id", best["id"]) \
            .execute()

    # 3. Insert request
    insert_res = supabase.table("service_requests").insert({
        "name":                data.name,
        "phone":               data.phone,
        "service_type":        data.service_type,
        "distance":            data.distance,
        "time_of_day":         data.time_of_day,
        "traffic_level":       data.traffic_level,
        "problem_description": data.problem_description,
        "predicted_eta":       predicted_eta,
        "assigned_helper":     assigned_helper,
        "status":              "Assigned"
    }).execute()

    if not insert_res.data:
        raise HTTPException(status_code=500, detail="Failed to create request")

    row = insert_res.data[0]
    logger.info(f"Request created: id={row['id']}, service={data.service_type}, helper={assigned_helper}")
    return {
        "request_id":     row["id"],
        "predicted_eta":  predicted_eta,
        "assigned_helper": assigned_helper,
        "status":         "Assigned"
    }


@v1.get("/requests")
@limiter.limit("60/minute")
def get_all_requests(
    request: Request,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    token_payload: dict = Depends(verify_firebase_token)
):
    """Get all service requests with pagination."""
    offset = (page - 1) * page_size
    res = supabase.table("service_requests") \
        .select("*") \
        .order("id", desc=True) \
        .range(offset, offset + page_size - 1) \
        .execute()
    return {
        "data": res.data,
        "page": page,
        "page_size": page_size
    }


@v1.get("/request/{request_id}")
@limiter.limit("60/minute")
def get_request(request: Request, request_id: int, token_payload: dict = Depends(verify_firebase_token)):
    res = supabase.table("service_requests").select("*").eq("id", request_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Request not found")
    return res.data[0]


@v1.put("/update-status")
@limiter.limit("30/minute")
async def update_status(request: Request, data: StatusUpdate, token_payload: dict = Depends(verify_firebase_token)):
    res = supabase.table("service_requests") \
        .update({"status": data.status}) \
        .eq("id", data.request_id) \
        .execute()

    if not res.data:
        raise HTTPException(status_code=404, detail="Request not found")

    # Free up the helper when job completes
    if data.status == "Completed":
        helper_name = res.data[0].get("assigned_helper")
        if helper_name:
            supabase.table("helpers") \
                .update({"is_available": True}) \
                .eq("name", helper_name) \
                .execute()

    # Broadcast status change via WebSocket
    await manager.broadcast_status(data.request_id, data.status)
    
    return {"message": "Status updated"}


@v1.post("/accept-request")
@limiter.limit("30/minute")
async def accept_request(request: Request, data: AcceptRequest, token_payload: dict = Depends(verify_firebase_token)):
    res = supabase.table("service_requests") \
        .update({"status": "Accepted"}) \
        .eq("id", data.request_id) \
        .execute()

    if not res.data:
        raise HTTPException(status_code=404, detail="Request not found")
    
    # Broadcast status change via WebSocket
    await manager.broadcast_status(data.request_id, "Accepted")
    
    return {"message": "Request accepted"}


@v1.post("/complete-job")
@limiter.limit("30/minute")
async def complete_job(request: Request, data: CompleteJob, token_payload: dict = Depends(verify_firebase_token)):
    supabase.table("service_requests") \
        .update({"status": "Completed"}) \
        .eq("id", data.request_id) \
        .execute()

    supabase.table("helpers") \
        .update({"is_available": True}) \
        .eq("name", data.helper_name) \
        .execute()

    # Broadcast status change via WebSocket
    await manager.broadcast_status(data.request_id, "Completed")
    
    return {"message": "Job completed"}


@v1.put("/cancel-request")
@limiter.limit("20/minute")
async def cancel_request(request: Request, data: CancelRequest, token_payload: dict = Depends(verify_firebase_token)):
    """Cancel a service request. Frees the assigned helper."""
    # Fetch the request first
    req_res = supabase.table("service_requests") \
        .select("*") \
        .eq("id", data.request_id) \
        .execute()

    if not req_res.data:
        raise HTTPException(status_code=404, detail="Request not found")

    request = req_res.data[0]

    if request["status"] == "Completed":
        raise HTTPException(status_code=400, detail="Cannot cancel a completed request")

    if request["status"] == "Cancelled":
        raise HTTPException(status_code=400, detail="Request is already cancelled")

    # Update status to Cancelled
    supabase.table("service_requests") \
        .update({"status": "Cancelled"}) \
        .eq("id", data.request_id) \
        .execute()

    # Free up the assigned helper
    helper_name = request.get("assigned_helper")
    if helper_name and helper_name != "No helper available":
        supabase.table("helpers") \
            .update({"is_available": True}) \
            .eq("name", helper_name) \
            .execute()

    logger.info(f"Request cancelled: id={data.request_id}, freed helper={helper_name}")
    
    # Broadcast status change via WebSocket
    await manager.broadcast_status(data.request_id, "Cancelled")
    
    return {"message": "Request cancelled"}

# ── WebSocket Endpoints ────────────────────────────────────────
@app.websocket("/api/v1/ws/{request_id}")
async def websocket_endpoint(websocket: WebSocket, request_id: int):
    await manager.connect(websocket, request_id)
    try:
        while True:
            # We don't expect messages from the client in this one-way push scenario
            # but we need to keep the connection open and listen for disconnects
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, request_id)


# ─────────────────────────────────────────────────────────────
#  RATING
# ─────────────────────────────────────────────────────────────

@v1.post("/rate-helper")
@limiter.limit("10/minute")
def rate_helper(request: Request, data: RatingRequest, token_payload: dict = Depends(verify_firebase_token)):
    # Validate rating range
    if data.rating < 1 or data.rating > 5:
        raise HTTPException(status_code=400, detail="Rating must be between 1 and 5")

    res = supabase.table("helpers").select("*").eq("name", data.helper_name).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Helper not found")

    helper = res.data[0]
    total = helper["total_jobs"]
    new_total = total + 1
    new_rating = ((helper["rating"] * total) + data.rating) / new_total
    new_reliability = new_rating * 20

    supabase.table("helpers").update({
        "rating":            round(new_rating, 2),
        "total_jobs":        new_total,
        "reliability_score": round(new_reliability, 2)
    }).eq("name", data.helper_name).execute()

    logger.info(f"Rating submitted: helper={data.helper_name}, rating={data.rating}, new_avg={round(new_rating, 2)}")
    return {"message": "Rating submitted"}

# ── Register Routers ──────────────────────────────────────────
app.include_router(v1)


# ─────────────────────────────────────────────────────────────
#  HELPER DASHBOARD
# ─────────────────────────────────────────────────────────────

@v1.put("/update-availability")
@limiter.limit("30/minute")
def update_availability(request: Request, data: AvailabilityUpdate, token_payload: dict = Depends(verify_firebase_token)):
    supabase.table("helpers") \
        .update({"is_available": data.is_available}) \
        .eq("name", data.helper_name) \
        .execute()
    return {"message": "Availability updated"}


@v1.get("/helper-dashboard/{helper_name}")
@limiter.limit("60/minute")
def helper_dashboard(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    helper_res = supabase.table("helpers").select("*").eq("name", helper_name).execute()
    if not helper_res.data:
        raise HTTPException(status_code=404, detail="Helper not found")
    helper = helper_res.data[0]

    reqs = supabase.table("service_requests") \
        .select("status") \
        .eq("assigned_helper", helper_name) \
        .execute().data

    active    = sum(1 for r in reqs if r["status"] != "Completed")
    completed = sum(1 for r in reqs if r["status"] == "Completed")

    return {
        "active_jobs":       active,
        "completed_jobs":    completed,
        "rating":            helper["rating"],
        "reliability_score": helper["reliability_score"]
    }


@v1.get("/helper-requests/{helper_name}")
@limiter.limit("60/minute")
def helper_requests(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    res = supabase.table("service_requests") \
        .select("*") \
        .eq("assigned_helper", helper_name) \
        .eq("status", "Assigned") \
        .execute()
    return res.data


@v1.get("/active-job/{helper_name}")
@limiter.limit("60/minute")
def active_job(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    res = supabase.table("service_requests") \
        .select("*") \
        .eq("assigned_helper", helper_name) \
        .neq("status", "Completed") \
        .execute()
    return res.data


@v1.get("/job-history/{helper_name}")
@limiter.limit("30/minute")
def job_history(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    res = supabase.table("service_requests") \
        .select("*") \
        .eq("assigned_helper", helper_name) \
        .eq("status", "Completed") \
        .execute()
    return res.data


@v1.get("/helper-profile/{helper_name}")
@limiter.limit("30/minute")
def helper_profile(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    res = supabase.table("helpers").select("*").eq("name", helper_name).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Helper not found")
    return res.data[0]