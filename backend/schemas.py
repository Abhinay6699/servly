from pydantic import BaseModel, Field, EmailStr
from typing import Optional, List, Dict, Any

class ServiceCategory(BaseModel):
    code: str = Field(..., description="Unique category code, e.g. Roadside")
    name: str = Field(..., description="Human readable name")
    description: str = Field(..., description="Service description")
    icon: str = Field("build", description="Material icon name")
    base_fee: float = Field(..., ge=0, description="Base service fee in USD")
    is_active: bool = True

class ServiceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    phone: str = Field(..., min_length=7, max_length=25)
    service_type: str = Field(..., description="Service category code")
    distance: float = Field(..., gt=0, le=100, description="Distance in kilometers")
    time_of_day: int = Field(..., ge=0, le=23, description="Hour of day (0-23)")
    traffic_level: int = Field(..., ge=1, le=5, description="Traffic intensity (1-5)")
    problem_description: str = Field(..., min_length=3, max_length=1000)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    address: Optional[str] = None

class ETARequest(BaseModel):
    distance: float = Field(..., gt=0, le=100)
    time_of_day: int = Field(..., ge=0, le=23)
    traffic_level: int = Field(..., ge=1, le=5)

class ETAResponse(BaseModel):
    predicted_eta_minutes: float
    is_fallback: bool
    model_version: str
    traffic_factor: float

class RequestResponse(BaseModel):
    request_id: int
    predicted_eta: float
    assigned_helper: str
    status: str
    is_fallback_eta: Optional[bool] = False

class StatusUpdate(BaseModel):
    request_id: int = Field(..., gt=0)
    status: str = Field(..., description="Target status")
    note: Optional[str] = None

class RatingRequest(BaseModel):
    helper_name: str = Field(..., min_length=1)
    rating: float = Field(..., ge=1.0, le=5.0)
    feedback: Optional[str] = Field(None, max_length=500)
    request_id: Optional[int] = None

class HelperLogin(BaseModel):
    phone: str = Field(..., min_length=7, max_length=25)
    password: str = Field(..., min_length=4)

class AvailabilityUpdate(BaseModel):
    helper_name: str = Field(..., min_length=1)
    is_available: bool

class AcceptRequest(BaseModel):
    request_id: int = Field(..., gt=0)
    helper_name: str = Field(..., min_length=1)

class CompleteJob(BaseModel):
    request_id: int = Field(..., gt=0)
    helper_name: str = Field(..., min_length=1)

class CancelRequest(BaseModel):
    request_id: int = Field(..., gt=0)
    reason: Optional[str] = None

class UserRegister(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    phone: str = Field(..., min_length=7, max_length=25)
    password: str = Field(..., min_length=6)

class UserLogin(BaseModel):
    phone: str = Field(..., min_length=7, max_length=25)
    password: str = Field(...)

class SyncUser(BaseModel):
    firebase_uid: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    phone: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = "customer"

class HealthCheckResponse(BaseModel):
    status: str
    app_name: str
    version: str
    database: Dict[str, Any]
    ml_model: Dict[str, Any]
    uptime_seconds: float
