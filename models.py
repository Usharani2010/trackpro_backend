from typing import Optional, List
from datetime import datetime
from enum import Enum
from pydantic import BaseModel, EmailStr, Field, HttpUrl, ConfigDict
from bson import ObjectId

# Custom ObjectId support for MongoDB
class PyObjectId(ObjectId):
    @classmethod
    def __get_validators__(cls):
        yield cls.validate

    @classmethod
    def validate(cls, v):
        if not ObjectId.is_valid(v):
            raise ValueError("Invalid ObjectId")
        return ObjectId(v)

    @classmethod
    def __get_pydantic_json_schema__(cls, *args, **kwargs):
        return {"type": "string"}

# Enums
class JobType(str, Enum):
    FULL_TIME = "Full-time"
    PART_TIME = "Part-time"
    CONTRACT = "Contract"
    INTERNSHIP = "Internship"
    REMOTE = "Remote"

class JobStatus(str, Enum):
    SAVED = "Saved"
    APPLIED = "Applied"
    INTERVIEW = "Interview"
    OFFER = "Offer"
    REJECTED = "Rejected"

class ApplicationSource(str, Enum):
    LINKEDIN = "LinkedIn"
    COMPANY_SITE = "Company Site"
    REFERRAL = "Referral"
    JOB_BOARD = "Job Board"
    OTHER = "Other"

# Sub-models
class RecruiterInfo(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    linkedin: Optional[HttpUrl] = None
    phone: Optional[str] = None
    notes: Optional[str] = None

    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={
            "example": {
                "name": "John Doe",
                "email": "john.doe@company.com",
                "linkedin": "https://linkedin.com/in/johndoe",
                "phone": "+1234567890",
                "notes": "Initial contact made via LinkedIn"
            }
        }
    )

class InterviewRound(BaseModel):
    round_number: int
    round_type: str  # Technical, HR, Manager, etc.
    date: datetime
    interviewer: Optional[str] = None
    feedback: Optional[str] = None
    status: str  # Scheduled, Completed, Cancelled
    notes: Optional[str] = None

class Reminder(BaseModel):
    id: Optional[str] = Field(default=None, alias="_id")
    date: datetime
    title: str
    description: Optional[str] = None
    is_completed: bool = False

    model_config = ConfigDict(
        populate_by_name=True
    )

# Main Job Application Model
class JobApplication(BaseModel):
    id: Optional[str] = Field(default=None, alias="_id")
    company: str
    job_title: str
    job_type: JobType
    status: JobStatus
    location: str
    salary: Optional[str] = None
    application_date: Optional[datetime] = None 
    deadline: Optional[datetime] = None
    offer_received_date: Optional[datetime] = None
    notes: Optional[str] = None
    job_description: Optional[str] = None
    interview_rounds: List[InterviewRound] = Field(default_factory=list)
    application_source: Optional[ApplicationSource] = None
    recruiter_info: Optional[RecruiterInfo] = None
    tags: List[str] = Field(default_factory=list)
    resume_url: Optional[HttpUrl] = None
    reminders: List[Reminder] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    model_config = ConfigDict(
        use_enum_values=True,
        validate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={
            ObjectId: str,
            datetime: lambda dt: dt.isoformat()
        }
    )

# Filter Model for search/filters
