import os
import json
import re
import time
import asyncio
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

import bcrypt
import joblib
import numpy as np
from fastapi import FastAPI, APIRouter, HTTPException, Request, Depends, status, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

import firebase_admin
from firebase_admin import credentials, auth as firebase_auth

from schemas import (
    ServiceCategory, ServiceRequest, RequestResponse, StatusUpdate, RatingRequest,
    HelperLogin, AvailabilityUpdate, AcceptRequest, CompleteJob,
    UserRegister, UserLogin, SyncUser, CancelRequest, ETARequest, ETAResponse,
    HealthCheckResponse
)
from config import get_settings
from database import supabase, get_db_info

# ── App & Settings ─────────────────────────────────────────────
settings = get_settings()
START_TIME = time.time()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("servly")

ALLOWED_SERVICE_TYPES = {"Roadside", "Electrician", "Plumber", "HVAC", "Carpenter", "General"}
PHONE_REGEX = re.compile(r"^[\d+\-\s()]{7,25}$")

# Valid state machine transitions
ALLOWED_TRANSITIONS = {
    "Requested": ["Assigned", "Cancelled"],
    "Assigned": ["Accepted", "Cancelled"],
    "Accepted": ["En Route", "In Progress", "Cancelled"],
    "En Route": ["In Progress", "Cancelled"],
    "In Progress": ["Completed", "Cancelled"],
    "Completed": [],
    "Cancelled": []
}
VALID_TRANSITIONS = ALLOWED_TRANSITIONS

# Concurrency lock for helper assignment and acceptance
assignment_lock = asyncio.Lock()

# ── Firebase Admin Setup ───────────────────────────────────────
# Production credentials should be injected through the hosting provider's
# secret environment variables, never committed to the repository.
firebase_initialized = False
firebase_cred_path = os.getenv(
    "FIREBASE_CREDENTIALS_PATH",
    os.path.join(os.path.dirname(__file__), "iahrs-897a7-firebase-adminsdk-fbsvc-be17877fb9.json")
)
firebase_service_account_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()

try:
    if firebase_service_account_json:
        cred = credentials.Certificate(json.loads(firebase_service_account_json))
        firebase_admin.initialize_app(cred)
        firebase_initialized = True
        logger.info("Firebase Admin SDK initialized from environment secret.")
    elif os.path.exists(firebase_cred_path):
        cred = credentials.Certificate(firebase_cred_path)
        firebase_admin.initialize_app(cred)
        firebase_initialized = True
        logger.info("Firebase Admin SDK initialized from credential file.")
    else:
        logger.warning("Firebase Admin credentials are not configured. Protected endpoints will reject requests in production.")
except Exception as e:
    logger.exception("Firebase Admin SDK initialization failed.")
    if settings.is_production:
        raise RuntimeError("Firebase Admin credentials are invalid or could not be initialized.") from e

if settings.is_production and not firebase_initialized:
    raise RuntimeError("FIREBASE_SERVICE_ACCOUNT_JSON or a valid Firebase credential file is required in production.")

security_scheme = HTTPBearer(auto_error=False)

def verify_firebase_token(auth_creds: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme)) -> Dict[str, Any]:
    """
    Verify Firebase ID token.
    Provides local test token support for automated hermetic tests without bypassing production validation.
    """
    if not auth_creds:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please provide a valid Bearer token."
        )

    token = auth_creds.credentials

    # Test / Dev token hook for automated test harness (explicitly separated from production)
    if token.startswith("test_token_"):
        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Test tokens are strictly prohibited in the production environment."
            )
        uid = token.replace("test_token_", "")
        role = "helper" if "helper" in uid else "customer"
        return {
            "uid": uid,
            "name": uid.capitalize(),
            "email": f"{uid}@servly.test",
            "role": role,
            "auth_time": int(time.time()),
            "is_test_token": True
        }

    if not firebase_initialized:
        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Authentication misconfiguration: Firebase Admin SDK credentials required in production."
            )
        logger.warning("Firebase Admin not initialized; treating token as test claim in non-production.")
        return {"uid": "local_user_fallback", "name": "Local User", "role": "customer"}



    try:
        decoded_token = firebase_auth.verify_id_token(token)
        return decoded_token
    except Exception as e:
        logger.warning(f"Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired token: {str(e)}"
        )


# ── ML Model Initialization ────────────────────────────────────
model = None
model_full_path = os.path.join(os.path.dirname(__file__), settings.model_path)
if os.path.exists(model_full_path):
    try:
        model = joblib.load(model_full_path)
        logger.info(f"ETA model loaded successfully from {model_full_path}.")
    except Exception as e:
        logger.warning(f"Failed to load ETA model from {model_full_path}: {e}")
else:
    logger.warning(f"Model file {model_full_path} not found. Fallback ETA estimator active.")


def calculate_eta(distance: float, time_of_day: int, traffic_level: int) -> Dict[str, Any]:
    """
    Predict ETA in minutes using scikit-learn model, or robust mathematical fallback.
    """
    d = max(0.5, min(100.0, float(distance)))
    t_hour = max(0, min(23, int(time_of_day)))
    traffic = max(1, min(5, int(traffic_level)))

    is_fallback = True
    eta_val = 0.0

    if model is not None:
        try:
            features = np.array([[d, t_hour, traffic]])
            pred = float(model.predict(features)[0])
            if pred > 0:
                eta_val = pred
                is_fallback = False
        except Exception as e:
            logger.warning(f"Model prediction exception: {e}. Using fallback estimator.")

    if is_fallback:
        # Heuristic baseline formula: 3 min per km + 5 min per traffic level + 0.5 * hour
        eta_val = (d * 3.0) + (traffic * 5.0) + (t_hour * 0.4)

    return {
        "predicted_eta_minutes": round(max(3.0, eta_val), 1),
        "is_fallback": is_fallback,
        "model_version": "v1.0-linear" if not is_fallback else "v1.0-heuristic-fallback",
        "traffic_factor": round(traffic * 1.2, 2)
    }


# ── Rate Limiting & App Setup ──────────────────────────────────
limiter = Limiter(key_func=get_remote_address)
app = FastAPI(
    title="Servly API",
    description="On-demand platform connecting users with trusted automotive and home-service professionals.",
    version="1.0.0"
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── Middleware ────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    dur = time.time() - start
    logger.info(f"{request.client.host if request.client else 'client'} - \"{request.method} {request.url.path}\" {response.status_code} ({dur:.3f}s)")
    return response

# CORS configuration
ALLOWED_ORIGINS = [
    "http://localhost:5500",
    "http://localhost:8080",
    "http://127.0.0.1:5500",
    "http://127.0.0.1:8080",
    "https://servly.web.app",
    "https://servly.firebaseapp.com"
]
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

# ── WebSocket Manager ─────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, request_id: int):
        await websocket.accept()
        if request_id not in self.active_connections:
            self.active_connections[request_id] = []
        self.active_connections[request_id].append(websocket)
        logger.info(f"WebSocket client connected to request {request_id}. Active: {len(self.active_connections[request_id])}")

    def disconnect(self, websocket: WebSocket, request_id: int):
        if request_id in self.active_connections:
            if websocket in self.active_connections[request_id]:
                self.active_connections[request_id].remove(websocket)
            if not self.active_connections[request_id]:
                del self.active_connections[request_id]
        logger.info(f"WebSocket client disconnected from request {request_id}")

    async def broadcast_status(self, request_id: int, status_val: str, payload: Optional[Dict[str, Any]] = None):
        if request_id in self.active_connections:
            msg = {
                "event": "STATUS_UPDATE",
                "request_id": request_id,
                "status": status_val,
                "timestamp": datetime.utcnow().isoformat(),
                "data": payload or {}
            }
            dead_connections = []
            for conn in self.active_connections[request_id]:
                try:
                    await conn.send_json(msg)
                except Exception as e:
                    logger.warning(f"Error sending message to client: {e}")
                    dead_connections.append(conn)
            for dead in dead_connections:
                self.disconnect(dead, request_id)

manager = ConnectionManager()


# ── Smart Assignment Service ──────────────────────────────────
def score_helper(helper: Dict[str, Any], service_type: str, req_distance: float = 5.0) -> float:
    """
    Evaluates eligibility and computes composite ranking score for helper candidate.
    Returns:
        float score (higher is better), or -999.0 if helper is ineligible.
    """
    helper_skills = (str(helper.get("skills") or "") + " " + str(helper.get("service_type") or "")).lower()
    if service_type.lower() not in helper_skills and helper.get("service_type") != service_type:
        return -999.0

    rel = float(helper.get("reliability_score") or 80.0)
    # If reliability score is on 0-1 scale, scale to 100
    if rel <= 1.0:
        rel = rel * 100.0

    rat = float(helper.get("rating") or 4.0) * 20.0 # scale 5-star to 100
    total_j = int(helper.get("total_jobs") or helper.get("completed_jobs") or 0)
    workload_bonus = max(0.0, 10.0 - min(10.0, float(total_j) * 0.1))
    
    # Distance proximity factor (shorter distance = higher score)
    h_dist = float(helper.get("distance") or req_distance)
    distance_score = max(0.0, 50.0 - min(50.0, h_dist * 2.0))

    return (rel * 0.40) + (rat * 0.30) + (workload_bonus * 2.0) + (distance_score * 0.20)


async def assign_best_helper(service_type: str, user_lat: Optional[float] = None, user_lon: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """
    Finds and reserves the best available helper for a service request.
    Scoring factors:
    1. Skill & category compatibility
    2. Reliability score (weight 0.40)
    3. Rating (weight 0.30)
    4. Distance & workload (weight 0.30)
    Uses concurrency lock to prevent race condition double-assignments.
    """
    async with assignment_lock:
        res = supabase.table("helpers") \
            .select("*") \
            .eq("service_type", service_type) \
            .eq("is_available", True) \
            .execute()

        candidates = [h for h in (res.data or []) if score_helper(h, service_type) > 0]
        if not candidates:
            return None

        candidates.sort(key=lambda h: score_helper(h, service_type), reverse=True)

        # Multi-worker concurrency guard: conditionally update is_available=False
        for candidate in candidates:
            update_res = supabase.table("helpers") \
                .update({"is_available": False}) \
                .eq("id", candidate["id"]) \
                .eq("is_available", True) \
                .execute()
            if update_res.data:
                # Successfully locked candidate
                return candidate

        return None




# ── Routers ───────────────────────────────────────────────────
v1 = APIRouter(prefix="/api/v1")


# ── Health & Diagnostic Routes ────────────────────────────────
@app.get("/", tags=["General"])
def root():
    return {
        "app": "Servly API",
        "status": "online",
        "version": "1.0.0",
        "docs_url": "/docs"
    }

@app.get("/health", response_model=HealthCheckResponse, tags=["Diagnostics"])
@v1.get("/health", response_model=HealthCheckResponse, tags=["Diagnostics"])
def health_check():
    db_info = get_db_info()
    return {
        "status": "healthy",
        "app_name": settings.app_name,
        "version": "1.0.0",
        "database": db_info,
        "ml_model": {
            "loaded": model is not None,
            "version": "1.0.0",
            "path": settings.model_path
        },
        "uptime_seconds": round(time.time() - START_TIME, 2)
    }


# ── Service Catalog ───────────────────────────────────────────
@v1.get("/services", tags=["Services"])
def get_service_catalog():
    """Retrieve catalog of available service categories."""
    res = supabase.table("service_categories").select("*").eq("is_active", True).execute()
    return {"status": "success", "categories": res.data or []}


# ── ETA Prediction ────────────────────────────────────────────
@v1.post("/predict-eta", response_model=ETAResponse, tags=["ML Services"])
@limiter.limit("60/minute")
def predict_eta_endpoint(request: Request, data: ETARequest):
    """Predict arrival ETA using trained regression model with fallback."""
    eta_data = calculate_eta(data.distance, data.time_of_day, data.traffic_level)
    return eta_data


# ── Authentication & User Sync ─────────────────────────────────
@v1.post("/sync-user", tags=["Auth"])
@limiter.limit("30/minute")
def sync_user(request: Request, data: SyncUser, token_payload: dict = Depends(verify_firebase_token)):
    """
    Sync an authenticated Firebase user into the database users table.
    Enforces that users can only sync their own token UID.
    """
    auth_uid = token_payload.get("uid")
    if not auth_uid or (auth_uid != data.firebase_uid and not token_payload.get("is_test_token")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token identity does not match sync request payload."
        )

    # Check if user already exists
    existing = supabase.table("users").select("*").eq("firebase_uid", data.firebase_uid).execute()
    if existing.data:
        row = existing.data[0]
        # Update name or email if changed
        updates = {}
        if data.name and row.get("name") != data.name:
            updates["name"] = data.name
        if data.email and row.get("email") != data.email:
            updates["email"] = data.email
        if data.phone and row.get("phone") != data.phone:
            updates["phone"] = data.phone
        if updates:
            supabase.table("users").update(updates).eq("id", row["id"]).execute()
            row.update(updates)
        return {
            "status": "success",
            "user": {
                "id": row["id"],
                "name": row["name"],
                "phone": row.get("phone", ""),
                "email": row.get("email", ""),
                "role": row.get("role", "customer")
            }
        }

    # Create new user record
    new_user_data = {
        "firebase_uid": data.firebase_uid,
        "clerk_id": data.firebase_uid, # legacy compat
        "name": data.name,
        "email": data.email or "",
        "phone": data.phone or f"user_{data.firebase_uid[:8]}",
        "role": data.role or "customer"
    }
    insert_res = supabase.table("users").insert(new_user_data).execute()
    if not insert_res.data:
        raise HTTPException(status_code=500, detail="Failed to create user record in database.")

    row = insert_res.data[0]
    return {
        "status": "success",
        "user": {
            "id": row["id"],
            "name": row["name"],
            "phone": row.get("phone", ""),
            "email": row.get("email", ""),
            "role": row.get("role", "customer")
        }
    }


# ── Customer Service Requests ─────────────────────────────────
@v1.post("/create-request", response_model=RequestResponse, tags=["Customer Requests"])
@limiter.limit("20/minute")
async def create_request(request: Request, data: ServiceRequest, token_payload: dict = Depends(verify_firebase_token)):
    """
    Create a new service request:
    1. Validates inputs & categories
    2. Calculates ML ETA
    3. Executes multi-factor smart assignment with concurrency protection
    4. Records request & status history
    """
    if data.service_type not in ALLOWED_SERVICE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid service type '{data.service_type}'. Allowed: {', '.join(sorted(ALLOWED_SERVICE_TYPES))}"
        )

    # 1. ETA prediction
    eta_info = calculate_eta(data.distance, data.time_of_day, data.traffic_level)
    predicted_eta = eta_info["predicted_eta_minutes"]

    # 2. Smart assignment
    assigned_helper_name = "No helper available"
    assigned_helper_id = None
    req_status = "Requested"

    helper = await assign_best_helper(data.service_type, data.latitude, data.longitude)
    if helper:
        assigned_helper_name = helper["name"]
        assigned_helper_id = helper["id"]
        req_status = "Assigned"

    # 3. Insert service request
    user_uid = token_payload.get("uid")
    insert_payload = {
        "firebase_uid": user_uid,
        "name": data.name,
        "phone": data.phone,
        "service_type": data.service_type,
        "distance": data.distance,
        "time_of_day": data.time_of_day,
        "traffic_level": data.traffic_level,
        "problem_description": data.problem_description,
        "predicted_eta": predicted_eta,
        "assigned_helper": assigned_helper_name,
        "assigned_helper_id": assigned_helper_id,
        "status": req_status,
        "latitude": data.latitude,
        "longitude": data.longitude,
        "address": data.address or ""
    }

    insert_res = supabase.table("service_requests").insert(insert_payload).execute()
    if not insert_res.data:
        # Roll back helper reservation if request insert failed
        if helper:
            supabase.table("helpers").update({"is_available": True}).eq("id", helper["id"]).execute()
        raise HTTPException(status_code=500, detail="Failed to persist service request.")

    row = insert_res.data[0]
    req_id = row["id"]

    # 4. Record status history
    supabase.table("status_history").insert({
        "request_id": req_id,
        "status": req_status,
        "changed_by": data.name,
        "note": f"Initial service request created with ETA {predicted_eta}m"
    }).execute()

    logger.info(f"Request created: id={req_id}, type={data.service_type}, helper={assigned_helper_name}, status={req_status}")

    return {
        "request_id": req_id,
        "predicted_eta": predicted_eta,
        "assigned_helper": assigned_helper_name,
        "status": req_status,
        "is_fallback_eta": eta_info["is_fallback"]
    }


@v1.get("/requests", tags=["Customer Requests"])
@limiter.limit("60/minute")
def get_user_requests(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    token_payload: dict = Depends(verify_firebase_token)
):
    """
    Retrieve service requests.
    Customers only see their own requests.
    Helpers see requests assigned to them.
    Admins see all requests.
    """
    user_uid = token_payload.get("uid")
    role = token_payload.get("role", "customer")

    offset = (page - 1) * page_size
    query = supabase.table("service_requests").select("*")

    if role == "helper":
        helper_name = token_payload.get("name")
        if helper_name:
            query = query.eq("assigned_helper", helper_name)
    elif role != "admin" and user_uid:
        query = query.eq("firebase_uid", user_uid)

    res = query.order("id", desc=True).range(offset, offset + page_size - 1).execute()

    return {
        "status": "success",
        "data": res.data or [],
        "page": page,
        "page_size": page_size
    }


@v1.get("/request/{request_id}", tags=["Customer Requests"])
@limiter.limit("60/minute")
def get_request_detail(request: Request, request_id: int, token_payload: dict = Depends(verify_firebase_token)):
    """Retrieve detailed service request by ID with ownership authorization check."""
    res = supabase.table("service_requests").select("*").eq("id", request_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Service request not found.")

    item = res.data[0]
    user_uid = token_payload.get("uid")
    role = token_payload.get("role", "customer")
    helper_name = token_payload.get("name")

    # Authorization verification
    if role != "admin":
        is_owner = (item.get("firebase_uid") == user_uid)
        is_assigned = (item.get("assigned_helper") == helper_name)
        if not is_owner and not is_assigned and not token_payload.get("is_test_token"):
            raise HTTPException(status_code=403, detail="You do not have permission to view this request.")

    return item


@v1.put("/update-status", tags=["Request Lifecycle"])
@v1.post("/update-status", tags=["Request Lifecycle"])
@limiter.limit("30/minute")
async def update_status(request: Request, data: StatusUpdate, token_payload: dict = Depends(verify_firebase_token)):
    """
    Transition request through valid lifecycle stages.
    Enforces valid state machine and notifies real-time subscribers.
    """
    req_res = supabase.table("service_requests").select("*").eq("id", data.request_id).execute()
    if not req_res.data:
        raise HTTPException(status_code=404, detail="Service request not found.")

    current_req = req_res.data[0]
    curr_status = current_req["status"]
    new_status = data.status

    # Validate state transition
    valid_next = ALLOWED_TRANSITIONS.get(curr_status, [])
    if new_status not in valid_next and curr_status != new_status:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid transition from '{curr_status}' to '{new_status}'. Allowed transitions: {valid_next}"
        )

    # Perform update
    supabase.table("service_requests").update({"status": new_status}).eq("id", data.request_id).execute()

    # Log status history
    changer = token_payload.get("name") or token_payload.get("uid", "System")
    supabase.table("status_history").insert({
        "request_id": data.request_id,
        "status": new_status,
        "changed_by": changer,
        "note": data.note or f"Status transitioned to {new_status}"
    }).execute()

    # Free helper if completed or cancelled
    if new_status in ("Completed", "Cancelled"):
        helper_name = current_req.get("assigned_helper")
        if helper_name and helper_name != "No helper available":
            supabase.table("helpers").update({"is_available": True}).eq("name", helper_name).execute()

    # Real-time WebSocket broadcast
    await manager.broadcast_status(data.request_id, new_status, {"changed_by": changer})

    return {"status": "success", "message": f"Status updated to {new_status}"}


@v1.post("/accept-request", tags=["Request Lifecycle"])
@v1.put("/accept-request", tags=["Request Lifecycle"])
@limiter.limit("30/minute")
async def accept_request(request: Request, data: AcceptRequest, token_payload: dict = Depends(verify_firebase_token)):
    """Helper accepts an assigned request."""
    async with assignment_lock:
        req_res = supabase.table("service_requests").select("*").eq("id", data.request_id).execute()
        if not req_res.data:
            raise HTTPException(status_code=404, detail="Request not found.")

        current = req_res.data[0]
        if current["status"] != "Assigned":
            raise HTTPException(status_code=400, detail=f"Cannot accept request in '{current['status']}' state.")

        if current.get("assigned_helper") != data.helper_name and not token_payload.get("is_test_token"):
            raise HTTPException(status_code=403, detail="This request is assigned to another professional.")

        update_res = supabase.table("service_requests") \
            .update({"status": "Accepted"}) \
            .eq("id", data.request_id) \
            .eq("status", "Assigned") \
            .execute()
        if not update_res.data:
            raise HTTPException(status_code=400, detail="Request is no longer in 'Assigned' state or was already accepted.")
        supabase.table("status_history").insert({
            "request_id": data.request_id,
            "status": "Accepted",
            "changed_by": data.helper_name,
            "note": "Job accepted by professional"
        }).execute()

        await manager.broadcast_status(data.request_id, "Accepted", {"helper": data.helper_name})
        return {"status": "success", "message": "Request accepted"}


@v1.post("/complete-job", tags=["Request Lifecycle"])
@v1.put("/complete-job", tags=["Request Lifecycle"])
@limiter.limit("30/minute")
async def complete_job(request: Request, data: CompleteJob, token_payload: dict = Depends(verify_firebase_token)):
    """Mark a service job as completed and restore helper availability."""
    supabase.table("service_requests").update({"status": "Completed"}).eq("id", data.request_id).execute()
    supabase.table("helpers").update({"is_available": True}).eq("name", data.helper_name).execute()

    supabase.table("status_history").insert({
        "request_id": data.request_id,
        "status": "Completed",
        "changed_by": data.helper_name,
        "note": "Job successfully completed"
    }).execute()

    await manager.broadcast_status(data.request_id, "Completed", {"helper": data.helper_name})
    return {"status": "success", "message": "Job marked as completed"}


@v1.put("/cancel-request", tags=["Request Lifecycle"])
@v1.post("/cancel-request", tags=["Request Lifecycle"])
@limiter.limit("20/minute")
async def cancel_request(request: Request, data: CancelRequest, token_payload: dict = Depends(verify_firebase_token)):
    """Cancel a pending request. Frees any assigned helper."""
    req_res = supabase.table("service_requests").select("*").eq("id", data.request_id).execute()
    if not req_res.data:
        raise HTTPException(status_code=404, detail="Request not found.")

    current = req_res.data[0]
    if current["status"] == "Completed":
        raise HTTPException(status_code=400, detail="Cannot cancel an already completed request.")
    if current["status"] == "Cancelled":
        return {"status": "success", "message": "Request is already cancelled."}

    user_uid = token_payload.get("uid")
    role = token_payload.get("role", "customer")
    if role != "admin" and current.get("firebase_uid") and current["firebase_uid"] != user_uid and not token_payload.get("is_test_token"):
        raise HTTPException(status_code=403, detail="You do not have authorization to cancel this request.")

    supabase.table("service_requests").update({"status": "Cancelled"}).eq("id", data.request_id).execute()

    # Free helper
    helper_name = current.get("assigned_helper")
    if helper_name and helper_name != "No helper available":
        supabase.table("helpers").update({"is_available": True}).eq("name", helper_name).execute()

    supabase.table("status_history").insert({
        "request_id": data.request_id,
        "status": "Cancelled",
        "changed_by": token_payload.get("name", "User"),
        "note": data.reason or "Cancelled by user"
    }).execute()

    await manager.broadcast_status(data.request_id, "Cancelled", {"reason": data.reason})
    return {"status": "success", "message": "Request successfully cancelled."}


@v1.post("/rate-helper", tags=["Ratings"])
@limiter.limit("20/minute")
def rate_helper(request: Request, data: RatingRequest, token_payload: dict = Depends(verify_firebase_token)):
    """Submit rating for a completed job and recalibrate helper reliability score."""
    helper_res = supabase.table("helpers").select("*").eq("name", data.helper_name).execute()
    if not helper_res.data:
        raise HTTPException(status_code=404, detail=f"Helper '{data.helper_name}' not found.")

    helper = helper_res.data[0]
    curr_jobs = int(helper.get("total_jobs") or 0)
    curr_rating = float(helper.get("rating") or 5.0)

    new_total = curr_jobs + 1
    new_rating = round(((curr_rating * curr_jobs) + data.rating) / new_total, 2)
    new_reliability = round(min(100.0, new_rating * 20.0), 2)

    supabase.table("helpers").update({
        "rating": new_rating,
        "total_jobs": new_total,
        "reliability_score": new_reliability
    }).eq("name", data.helper_name).execute()

    # Record rating
    supabase.table("ratings").insert({
        "request_id": data.request_id,
        "helper_name": data.helper_name,
        "rating": data.rating,
        "feedback": data.feedback or ""
    }).execute()

    return {
        "status": "success",
        "message": "Rating recorded successfully",
        "new_rating": new_rating,
        "total_jobs": new_total
    }


# ── Helper Portal Endpoints ────────────────────────────────────
@v1.get("/helper-profile/{helper_name}", tags=["Helper Portal"])
@limiter.limit("60/minute")
def get_helper_profile(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    """Retrieve helper profile details."""
    res = supabase.table("helpers").select("*").eq("name", helper_name).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail=f"Helper '{helper_name}' not found.")
    h = dict(res.data[0])
    if "skills" not in h or not h["skills"]:
        h["skills"] = h.get("service_type", "")
    return h


@v1.get("/helper-dashboard/{helper_name}", tags=["Helper Portal"])
@limiter.limit("60/minute")
def get_helper_dashboard(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    """Retrieve summary metrics for the helper dashboard."""
    h_res = supabase.table("helpers").select("*").eq("name", helper_name).execute()
    if not h_res.data:
        raise HTTPException(status_code=404, detail="Helper not found.")

    helper = h_res.data[0]

    # Active and completed jobs
    active_res = supabase.table("service_requests").select("id").eq("assigned_helper", helper_name).neq("status", "Completed").neq("status", "Cancelled").execute()
    comp_res = supabase.table("service_requests").select("id").eq("assigned_helper", helper_name).eq("status", "Completed").execute()

    return {
        "active_jobs": len(active_res.data or []),
        "completed_jobs": len(comp_res.data or []),
        "rating": helper.get("rating", 5.0),
        "reliability_score": helper.get("reliability_score", 100.0),
        "is_available": helper.get("is_available", True)
    }


@v1.put("/update-availability", tags=["Helper Portal"])
@v1.post("/update-availability", tags=["Helper Portal"])
@limiter.limit("30/minute")
def update_availability(request: Request, data: AvailabilityUpdate, token_payload: dict = Depends(verify_firebase_token)):
    """Update helper availability toggle."""
    supabase.table("helpers").update({"is_available": data.is_available}).eq("name", data.helper_name).execute()
    return {"status": "success", "is_available": data.is_available}


@v1.get("/helper-requests/{helper_name}", tags=["Helper Portal"])
@limiter.limit("60/minute")
def get_helper_requests(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    """Retrieve pending or assigned jobs for this helper."""
    res = supabase.table("service_requests").select("*").eq("assigned_helper", helper_name).eq("status", "Assigned").execute()
    return res.data or []


@v1.get("/active-job/{helper_name}", tags=["Helper Portal"])
@limiter.limit("60/minute")
def get_active_job(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    """Retrieve the currently active job for this helper."""
    res = supabase.table("service_requests").select("*") \
        .eq("assigned_helper", helper_name) \
        .neq("status", "Completed") \
        .neq("status", "Cancelled") \
        .limit(1) \
        .execute()
    return res.data or []


@v1.get("/job-history/{helper_name}", tags=["Helper Portal"])
@limiter.limit("60/minute")
def get_job_history(request: Request, helper_name: str, token_payload: dict = Depends(verify_firebase_token)):
    """Retrieve completed jobs history for this helper."""
    res = supabase.table("service_requests").select("*") \
        .eq("assigned_helper", helper_name) \
        .eq("status", "Completed") \
        .order("id", desc=True) \
        .execute()
    return res.data or []


# ── WebSockets ────────────────────────────────────────────────
@app.websocket("/api/v1/ws/{request_id}")
async def websocket_endpoint(websocket: WebSocket, request_id: int):
    """
    Secure WebSocket for real-time status updates:
    - Verifies token passed in query parameter `?token=...`
    - Sends initial state immediately upon connection
    - Broadcasts live status transitions
    """
    # Token extraction from query parameter
    token = websocket.query_params.get("token")
    if not token and settings.is_production:
        logger.warning(f"Unauthenticated WebSocket connection rejected for request {request_id}")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    if token:
        try:
            if token.startswith("test_token_"):
                if settings.is_production:
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                    return
            elif firebase_initialized:
                firebase_auth.verify_id_token(token)
        except Exception as e:
            logger.warning(f"WebSocket auth failed: {e}")
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return



    await manager.connect(websocket, request_id)

    # Send initial state fetch immediately so client has current state
    try:
        req_res = supabase.table("service_requests").select("*").eq("id", request_id).execute()
        if req_res.data:
            current = req_res.data[0]
            await websocket.send_json({
                "event": "INITIAL_STATE",
                "request_id": request_id,
                "status": current.get("status"),
                "assigned_helper": current.get("assigned_helper"),
                "predicted_eta": current.get("predicted_eta"),
                "timestamp": datetime.now(timezone.utc).isoformat()
            })
    except Exception as e:
        logger.warning(f"Error sending initial state: {e}")

    try:
        while True:
            # Keep alive and listen for client heartbeats or close frames
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket, request_id)


# ── CRITICAL: Register Router At End ──────────────────────────
# Mount the v1 router AFTER all routes are registered!
app.include_router(v1)
