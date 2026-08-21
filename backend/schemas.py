from pydantic import BaseModel
from typing import Optional

class ServiceRequest(BaseModel):
    name: str
    phone: str
    service_type: str  # Roadside or Electrician
    distance: float
    time_of_day: int
    traffic_level: int
    problem_description: str

class ETARequest(BaseModel):
    distance: float
    time_of_day: int
    traffic_level: int

class RequestResponse(BaseModel):
    request_id: int
    predicted_eta: float
    assigned_helper: str
    status: str

class StatusUpdate(BaseModel):
    request_id: int
    status: str
    
class RatingRequest(BaseModel):
    helper_name: str
    rating: float

class HelperLogin(BaseModel):
    phone: str
    password: str

class AvailabilityUpdate(BaseModel):
    helper_name: str
    is_available: bool
class AcceptRequest(BaseModel):
    request_id: int
    helper_name: str

class CompleteJob(BaseModel):
    request_id: int
    helper_name: str

class CancelRequest(BaseModel):
    request_id: int

class UserRegister(BaseModel):
    name: str
    phone: str
    password: str

class UserLogin(BaseModel):
    phone: str
    password: str

class SyncUser(BaseModel):
    firebase_uid: str
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None