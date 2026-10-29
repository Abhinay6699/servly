import pytest
from fastapi.testclient import TestClient
import sys
import os
import asyncio

# Ensure backend directory is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app, score_helper, calculate_eta, ALLOWED_TRANSITIONS, VALID_TRANSITIONS
from database import supabase

client = TestClient(app)

AUTH_HEADER_CUST = {"Authorization": "Bearer test_token_test_cust_1"}
AUTH_HEADER_HELPER = {"Authorization": "Bearer test_token_helper_marcus"}
AUTH_HEADER_ADMIN = {"Authorization": "Bearer test_token_admin_root"}

# =====================================================================
# 1. Health Check Tests
# =====================================================================

def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data.get("app") == "Servly API"
    assert data.get("status") == "online"

def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "database" in data
    assert "ml_model" in data

def test_v1_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["version"] == "1.0.0"

# =====================================================================
# 2. Service Catalog Tests
# =====================================================================

def test_get_services_catalog():
    response = client.get("/api/v1/services")
    assert response.status_code == 200
    data = response.json()
    assert "categories" in data
    assert len(data["categories"]) > 0
    categories = [s["name"] for s in data["categories"]]
    assert len(categories) >= 4

# =====================================================================
# 3. ETA Prediction Engine & Fallback Tests
# =====================================================================

def test_predict_eta_valid():
    payload = {
        "distance": 8.5,
        "time_of_day": 14,
        "traffic_level": 2
    }
    response = client.post("/api/v1/predict-eta", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "predicted_eta_minutes" in data
    assert data["predicted_eta_minutes"] > 0
    assert "is_fallback" in data

def test_predict_eta_boundary_conditions():
    payload = {
        "distance": 0.1,
        "time_of_day": 25,  # will be clamped
        "traffic_level": 9  # will be clamped
    }
    response = client.post("/api/v1/predict-eta", json=payload)
    # Pydantic validates gt=0, le=100 for distance; ge=0, le=23 for time_of_day; ge=1, le=5 for traffic
    assert response.status_code == 422

def test_calculate_eta_direct():
    result = calculate_eta(distance=5.0, time_of_day=10, traffic_level=1)
    assert "predicted_eta_minutes" in result
    assert result["predicted_eta_minutes"] >= 5.0

# =====================================================================
# 4. Authentication Guard Tests
# =====================================================================

def test_unauthenticated_requests_blocked():
    # Calling /api/v1/requests without token should be 401
    response = client.get("/api/v1/requests")
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]

def test_authenticated_request_with_test_token():
    response = client.get("/api/v1/requests", headers=AUTH_HEADER_CUST)
    assert response.status_code == 200
    data = response.json()
    assert "data" in data

def test_user_sync_endpoint():
    payload = {
        "firebase_uid": "test_cust_1",
        "name": "Test Customer One",
        "phone": "+15551234567",
        "email": "test_cust_1@servly.app",
        "role": "customer"
    }
    response = client.post("/api/v1/sync-user", json=payload, headers=AUTH_HEADER_CUST)
    assert response.status_code == 200
    assert response.json()["status"] == "success"

# =====================================================================
# 5. Service Request Lifecycle & Smart Assignment Tests
# =====================================================================

def test_create_service_request():
    payload = {
        "name": "Jane Doe",
        "phone": "+15551234567",
        "service_type": "Roadside",
        "distance": 5.2,
        "time_of_day": 11,
        "traffic_level": 1,
        "problem_description": "Flat tire on Highway 101"
    }
    response = client.post("/api/v1/create-request", json=payload, headers=AUTH_HEADER_CUST)
    assert response.status_code == 200
    data = response.json()
    assert "request_id" in data
    assert data["request_id"] > 0
    assert "status" in data
    assert data["status"] in ["Assigned", "Requested"]
    assert "predicted_eta" in data

    # Retrieve created request
    req_id = data["request_id"]
    get_res = client.get(f"/api/v1/request/{req_id}", headers=AUTH_HEADER_CUST)
    assert get_res.status_code == 200
    req_data = get_res.json()
    assert req_data["id"] == req_id
    assert req_data["name"] == "Jane Doe"
    assert req_data["service_type"] == "Roadside"

def test_smart_assignment_ranking_logic():
    helper_a = {
        "name": "Expert Alex",
        "skills": "Roadside, Towing",
        "rating": 4.9,
        "reliability_score": 98.0,
        "total_jobs": 40,
        "distance": 3.0
    }
    helper_b = {
        "name": "Novice Bob",
        "skills": "Roadside",
        "rating": 3.5,
        "reliability_score": 70.0,
        "total_jobs": 2,
        "distance": 15.0
    }
    
    score_a = score_helper(helper_a, service_type="Roadside", req_distance=3.0)
    score_b = score_helper(helper_b, service_type="Roadside", req_distance=15.0)

    # Alex should have a higher ranking score than Bob
    assert score_a > score_b

def test_smart_assignment_incompatible_skills():
    helper_plumber = {
        "name": "Mario Plumber",
        "skills": "Plumbing, Pipes",
        "service_type": "Plumber",
        "rating": 5.0,
        "reliability_score": 100.0,
        "total_jobs": 100,
        "distance": 1.0
    }
    # Requesting Roadside assistance
    score = score_helper(helper_plumber, service_type="Roadside", req_distance=1.0)
    assert score == -999.0

# =====================================================================
# 6. Status Transitions & State Machine Enforcement
# =====================================================================

def test_valid_status_progression():
    create_payload = {
        "name": "Workflow Customer",
        "phone": "+15559876543",
        "service_type": "Electrician",
        "distance": 3.0,
        "time_of_day": 12,
        "traffic_level": 1,
        "problem_description": "Circuit breaker tripping frequently"
    }
    res = client.post("/api/v1/create-request", json=create_payload, headers=AUTH_HEADER_CUST)
    assert res.status_code == 200
    req_id = res.json()["request_id"]

    # Transition to Accepted
    res_accept = client.post("/api/v1/update-status", json={
        "request_id": req_id,
        "status": "Accepted",
        "note": "Helper accepted job"
    }, headers=AUTH_HEADER_HELPER)
    assert res_accept.status_code == 200

    # Transition to En Route
    res_enroute = client.post("/api/v1/update-status", json={
        "request_id": req_id,
        "status": "En Route",
        "note": "Technician on the way"
    }, headers=AUTH_HEADER_HELPER)
    assert res_enroute.status_code == 200

    # Transition to In Progress
    res_inprogress = client.post("/api/v1/update-status", json={
        "request_id": req_id,
        "status": "In Progress"
    }, headers=AUTH_HEADER_HELPER)
    assert res_inprogress.status_code == 200

    # Transition to Completed
    res_completed = client.post("/api/v1/update-status", json={
        "request_id": req_id,
        "status": "Completed",
        "note": "Repairs finalized"
    }, headers=AUTH_HEADER_HELPER)
    assert res_completed.status_code == 200

def test_invalid_status_transition_rejected():
    create_payload = {
        "name": "State Reject Customer",
        "phone": "+15559876543",
        "service_type": "Electrician",
        "distance": 2.0,
        "time_of_day": 10,
        "traffic_level": 1,
        "problem_description": "Kitchen electrical repair"
    }
    res = client.post("/api/v1/create-request", json=create_payload, headers=AUTH_HEADER_CUST)
    req_id = res.json()["request_id"]

    client.post("/api/v1/update-status", json={"request_id": req_id, "status": "Accepted"}, headers=AUTH_HEADER_HELPER)
    client.post("/api/v1/update-status", json={"request_id": req_id, "status": "En Route"}, headers=AUTH_HEADER_HELPER)
    client.post("/api/v1/update-status", json={"request_id": req_id, "status": "In Progress"}, headers=AUTH_HEADER_HELPER)
    client.post("/api/v1/update-status", json={"request_id": req_id, "status": "Completed"}, headers=AUTH_HEADER_HELPER)

    # Completed request cannot transition backwards to In Progress
    bad_res = client.post("/api/v1/update-status", json={
        "request_id": req_id,
        "status": "In Progress"
    }, headers=AUTH_HEADER_HELPER)
    assert bad_res.status_code == 400
    assert "Invalid transition" in bad_res.json()["detail"]

# =====================================================================
# 7. Cancellation Workflow Tests
# =====================================================================

def test_cancel_request_success():
    res = client.post("/api/v1/create-request", json={
        "name": "Cancel Customer",
        "phone": "+15550001111",
        "service_type": "Roadside",
        "distance": 4.0,
        "time_of_day": 15,
        "traffic_level": 1,
        "problem_description": "Tire replacement needed"
    }, headers=AUTH_HEADER_CUST)
    req_id = res.json()["request_id"]

    # Cancel
    cancel_res = client.post("/api/v1/cancel-request", json={
        "request_id": req_id,
        "reason": "Customer scheduled for tomorrow instead"
    }, headers=AUTH_HEADER_CUST)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "success"

# =====================================================================
# 8. Helper Dashboard & Profile Tests
# =====================================================================

def test_helper_availability_toggle():
    h_res = supabase.table("helpers").select("name, is_available").limit(1).execute()
    helper_name = h_res.data[0]["name"] if h_res.data else "Pooja Sharma"

    res = client.post("/api/v1/update-availability", json={
        "helper_name": helper_name,
        "is_available": False
    }, headers=AUTH_HEADER_HELPER)
    assert res.status_code == 200
    assert res.json()["is_available"] is False

    # Restore availability
    res_restore = client.post("/api/v1/update-availability", json={
        "helper_name": helper_name,
        "is_available": True
    }, headers=AUTH_HEADER_HELPER)
    assert res_restore.status_code == 200
    assert res_restore.json()["is_available"] is True

def test_helper_profile_endpoint():
    h_res = supabase.table("helpers").select("name").limit(1).execute()
    helper_name = h_res.data[0]["name"] if h_res.data else "Pooja Sharma"

    res = client.get(f"/api/v1/helper-profile/{helper_name}", headers=AUTH_HEADER_HELPER)
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == helper_name
    assert "skills" in data
    assert "rating" in data

# =====================================================================
# 9. WebSocket Real-Time Event & Initial State Tests
# =====================================================================

def test_websocket_connection_and_initial_state():
    # 1. Create a request first
    create_res = client.post("/api/v1/create-request", json={
        "name": "WS Test Customer",
        "phone": "+15554443322",
        "service_type": "Roadside",
        "distance": 3.0,
        "time_of_day": 10,
        "traffic_level": 1,
        "problem_description": "WebSocket verification"
    }, headers=AUTH_HEADER_CUST)
    assert create_res.status_code == 200
    req_id = create_res.json()["request_id"]

    # 2. Connect via WebSocket with token parameter
    with client.websocket_connect(f"/api/v1/ws/{req_id}?token=test_token_test_cust_1") as ws:
        msg = ws.receive_json()
        assert msg["event"] == "INITIAL_STATE"
        assert msg["request_id"] == req_id
        assert "status" in msg
