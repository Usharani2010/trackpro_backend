from fastapi import FastAPI, HTTPException, Query, File, UploadFile, Depends
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from passlib.context import CryptContext
from jose import JWTError, jwt
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
from bson import ObjectId
import motor.motor_asyncio
import os
import csv
import tempfile
from datetime import datetime
from dotenv import load_dotenv
from bson.errors import InvalidId
import cloudinary
import cloudinary.uploader
from fastapi.middleware.cors import CORSMiddleware
from urllib.parse import urlparse
import re
from fastapi.responses import StreamingResponse
import io

# Load environment variables
load_dotenv()

# MongoDB Configuration
MONGODB_URL = os.getenv("MONGODB_URL")
if not MONGODB_URL:
    raise ValueError("MONGODB_URL environment variable is not set")

DB_NAME = "trackpro"
COLLECTION_NAME = "applications"

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
)
print(f"Connecting to MongoDB at: {MONGODB_URL}")

app = FastAPI()

# Configure CORS

app.add_middleware(
    CORSMiddleware,
    allow_origins= ["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

try:
    client = motor.motor_asyncio.AsyncIOMotorClient(MONGODB_URL)
    # Try to connect to the server
    client.admin.command('ping')
    print("Successfully connected to MongoDB!")
    db = client[DB_NAME]
    collection = db[COLLECTION_NAME]
except Exception as e:
    print(f"Error connecting to MongoDB: {e}")
    raise

# --- AUTH CONFIG ---
SECRET_KEY = os.getenv("SECRET_KEY", "supersecretkey")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/token")

# --- USER MODEL ---
class User(BaseModel):
    username: EmailStr
    hashed_password: str

class UserInDB(User):
    pass

class UserCreate(BaseModel):
    username: EmailStr
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

# --- USER COLLECTION ---
USER_COLLECTION = "users"
user_collection = db[USER_COLLECTION]

async def get_user(username: str):
    user = await user_collection.find_one({"username": username})
    if user:
        return UserInDB(**user)
    return None

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta=None):
    to_encode = data.copy()
    from datetime import datetime, timedelta
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = await get_user(username)
    if user is None:
        raise credentials_exception
    return user

# --- REGISTRATION ENDPOINT ---
@app.post("/register", response_model=Token)
async def register(user: UserCreate):
    if await user_collection.find_one({"username": user.username}):
        raise HTTPException(status_code=400, detail="Username already registered")
    hashed_password = get_password_hash(user.password)
    await user_collection.insert_one({"username": user.username, "hashed_password": hashed_password})
    access_token = create_access_token(data={"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}

# --- LOGIN ENDPOINT ---
@app.post("/token", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = await get_user(form_data.username)
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect username or password")
    access_token = create_access_token(data={"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}

class JobApplication(BaseModel):
    id: Optional[str] = Field(default=None, alias="_id")
    company: str
    job_title: str
    job_type: Optional[str] = None  # Full-time / Internship / Contract / Part-time / Remote
    status: str  # Saved, Applied, Interview, Offer, Rejected
    location: Optional[str] = None
    salary: Optional[str] = None  # e.g., ₹10–12 LPA or $80k/year
    application_date: Optional[datetime] = None  # ISO date string
    deadline: Optional[datetime] = None  # ISO date string
    offer_received_date: Optional[datetime] = None  # ISO date string
    notes: Optional[str] = None
    job_description: Optional[str] = None
    interview_rounds_completed: Optional[int] = None
    interview_feedback: Optional[str] = None
    application_source: Optional[str] = None  # LinkedIn, company site, referral, etc.
    recruiter_name: Optional[str] = None
    recruiter_email: Optional[str] = None
    recruiter_linkedin: Optional[str] = None
    tags: Optional[list[str]] = None
    resume_filename: Optional[str] = None  # For uploaded PDF resumes
    resume_url: Optional[str] = None  # Add this field for resume download link
    follow_up_dates: Optional[list[datetime]] = None  # List of ISO date strings

    class Config:
        allow_population_by_field_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}

@app.get("/applications", response_model=List[JobApplication])
async def get_applications(current_user: User = Depends(get_current_user)):
    apps = []
    async for app in collection.find({"username": current_user.username}):
        app["_id"] = str(app["_id"])

        # Clean empty date strings
        for field in ["application_date", "deadline", "offer_received_date"]:
            if app.get(field) == "":
                app[field] = None

        apps.append(JobApplication(**app))
    return apps

@app.post("/applications", response_model=JobApplication)
async def create_application(application: JobApplication, current_user: User = Depends(get_current_user)):
    try:
        app_dict = application.dict(by_alias=True)
        app_dict.pop("_id", None)
        app_dict["username"] = current_user.username
        
        # Ensure required fields are present
        if not app_dict.get("company"):
            raise HTTPException(status_code=400, detail="Company name is required")
        if not app_dict.get("job_title"):
            raise HTTPException(status_code=400, detail="Job title is required")
            
        # If resume_filename and resume_url are not set, ensure they are None
        if not app_dict.get("resume_filename"):
            app_dict["resume_filename"] = None
        if not app_dict.get("resume_url"):
            app_dict["resume_url"] = None
            
        # Always save resume_url if provided
        if application.resume_url:
            app_dict["resume_url"] = application.resume_url
            
        result = await collection.insert_one(app_dict)
        if not result.inserted_id:
            raise HTTPException(status_code=500, detail="Failed to insert application")
            
        app_dict["_id"] = str(result.inserted_id)
        print(f"Successfully created application with ID: {result.inserted_id}")
        return JobApplication(**app_dict)
    except Exception as e:
        print(f"Error creating application: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/applications/{app_id}", response_model=JobApplication)
async def update_application(app_id: str, application: JobApplication, current_user: User = Depends(get_current_user)):
    app_dict = application.dict(by_alias=True)
    app_dict.pop("_id", None)
    try:
        object_id = ObjectId(app_id)
    except InvalidId:
        raise HTTPException(status_code=400, detail="Invalid application ID")
    
    # If resume_filename and resume_url are not set, keep previous values
    existing = await collection.find_one({"_id": object_id, "username": current_user.username})
    if existing:
        if not app_dict.get("resume_filename"):
            app_dict["resume_filename"] = existing.get("resume_filename")
        if not app_dict.get("resume_url"):
            app_dict["resume_url"] = existing.get("resume_url")
            
    # Always save resume_url if provided
    if application.resume_url:
        app_dict["resume_url"] = application.resume_url
        
    result = await collection.update_one({"_id": object_id, "username": current_user.username}, {"$set": app_dict})
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Application not found")
    app_dict["_id"] = app_id
    return JobApplication(**app_dict)

def get_cloudinary_public_id(resume_url: str) -> str:
    """Extract the Cloudinary public ID from the resume URL."""
    parsed = urlparse(resume_url)
    match = re.search(r'/upload/.*/(trackpro/resumes/.+)$', parsed.path)
    if match:
        public_id = match.group(1)
        # Remove file extension if present
        public_id = re.sub(r'\.[a-zA-Z0-9]+$', '', public_id)
        return public_id
    return None

@app.delete("/applications/{app_id}")
async def delete_application(app_id: str, current_user: User = Depends(get_current_user)):
    try:
        object_id = ObjectId(app_id)
    except InvalidId:
        raise HTTPException(status_code=400, detail="Invalid application ID")
    # Fetch the application first
    app = await collection.find_one({"_id": object_id, "username": current_user.username})
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    resume_url = app.get("resume_url")
    # Delete resume from Cloudinary if present
    if resume_url:
        public_id = get_cloudinary_public_id(resume_url)
        if public_id:
            try:
                cloudinary.uploader.destroy(public_id, resource_type="raw")
            except Exception as e:
                print(f"Warning: Failed to delete resume from Cloudinary: {e}")
    # Delete the application from MongoDB
    result = await collection.delete_one({"_id": object_id, "username": current_user.username})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Application not found (delete failed)")
    return {"message": "Application and resume deleted"}

@app.get("/applications/search")
async def search_applications(
    q: Optional[str] = None,
    status: Optional[str] = None,
    company: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None
):
    query = {}
    
    if q:
        query["$or"] = [
            {"company": {"$regex": q, "$options": "i"}},
            {"job_title": {"$regex": q, "$options": "i"}},
            {"notes": {"$regex": q, "$options": "i"}}
        ]
    
    if status:
        query["status"] = status
        
    if company:
        query["company"] = {"$regex": company, "$options": "i"}
        
    if from_date:
        query["application_date"] = {"$gte": from_date}
        
    if to_date:
        if "application_date" in query:
            query["application_date"]["$lte"] = to_date
        else:
            query["application_date"] = {"$lte": to_date}

    apps = []
    async for app in collection.find(query):
        app["_id"] = str(app["_id"])
        apps.append(JobApplication(**app))
    return apps

@app.post("/applications/upload-resume")
async def upload_resume(file: UploadFile = File(...)):
    allowed_types = [
        "application/pdf",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Only PDF or Word files are allowed")
    try:
        file.file.seek(0)
        # Use resource_type="raw" to ensure correct handling of PDF/Word files
        result = cloudinary.uploader.upload(
            file.file,
            resource_type="raw",
            folder="trackpro/resumes",
            use_filename=True,
            unique_filename=True,
            filename_override=file.filename
        )
        # Remove debug prints after confirming correct behavior
        return {"url": result["secure_url"], "filename": file.filename, "resource_type": result.get("resource_type"), "format": result.get("format"), "original_filename": result.get("original_filename"), "bytes": result.get("bytes")}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/applications/status-counts")
async def get_status_counts(current_user: User = Depends(get_current_user)):
    pipeline = [
        {"$match": {"username": current_user.username}},
        {"$group": {"_id": "$status", "count": {"$sum": 1}}}
    ]
    status_list = ["Saved", "Applied", "Interview", "Offer", "Rejected"]
    result = {status: 0 for status in status_list}
    async for doc in collection.aggregate(pipeline):
        status = str(doc["_id"]).capitalize()
        if status in result:
            result[status] = doc["count"]
        else:
            result[doc["_id"]] = doc["count"]
    return result

@app.get("/applications/export")
async def export_applications_csv(current_user: User = Depends(get_current_user)):
    # Define the fields to export (text details only, no resume fields)
    export_fields = [
        "company", "job_title", "job_type", "status", "location", "salary",
        "application_date", "deadline", "offer_received_date", "notes", "job_description",
        "application_source", "recruiter_name", "recruiter_email", "tags"
    ]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=export_fields)
    writer.writeheader()
    async for app in collection.find({"username": current_user.username}):
        row = {field: app.get(field, "") for field in export_fields}
        # Convert lists to comma-separated strings
        for k, v in row.items():
            if isinstance(v, list):
                row[k] = ", ".join(str(x) for x in v)
            elif isinstance(v, (datetime,)):
                row[k] = v.isoformat() if v else ""
        writer.writerow(row)
    output.seek(0)
    headers = {
        "Content-Disposition": f"attachment; filename=job_applications.csv"
    }
    return StreamingResponse(output, media_type="text/csv", headers=headers)
