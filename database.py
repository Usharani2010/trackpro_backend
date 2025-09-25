from motor.motor_asyncio import AsyncIOMotorClient
from bson import ObjectId
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
import csv
import io

from config import settings
from models import JobApplication, JobFilter, Reminder


class Database:
    client: AsyncIOMotorClient = None
    db = None
    jobs_collection = None
    reminders_collection = None

    @classmethod
    async def connect(cls):
        try:
            print(f"Connecting to MongoDB at: {settings.MONGODB_URL}")
            cls.client = AsyncIOMotorClient(settings.MONGODB_URL)
            await cls.client.admin.command('ping')
            print("Successfully connected to MongoDB!")

            cls.db = cls.client[settings.DB_NAME]
            cls.jobs_collection = cls.db[settings.JOBS_COLLECTION]
            cls.reminders_collection = cls.db[settings.REMINDERS_COLLECTION]

            # Create indexes
            await cls.jobs_collection.create_index([("company", "text"), ("job_title", "text")])
            await cls.jobs_collection.create_index("status")
            await cls.jobs_collection.create_index("application_date")
            await cls.jobs_collection.create_index("deadline")
            await cls.jobs_collection.create_index("created_at")
            await cls.reminders_collection.create_index("date")

            print("Successfully created database indexes")
        except Exception as e:
            print(f"Error connecting to MongoDB: {e}")
            raise

    @classmethod
    async def disconnect(cls):
        if cls.client:
            cls.client.close()

    @classmethod
    async def get_all_jobs(cls) -> List[JobApplication]:
        cursor = cls.jobs_collection.find()
        return [
            JobApplication(**{**document, "_id": str(document["_id"])})
            async for document in cursor
        ]

    @classmethod
    async def get_job_by_id(cls, job_id: str) -> Optional[JobApplication]:
        document = await cls.jobs_collection.find_one({"_id": ObjectId(job_id)})
        if document:
            document["_id"] = str(document["_id"])
            return JobApplication(**document)
        return None

    @classmethod
    async def create_job(cls, job: JobApplication) -> JobApplication:
        job_dict = job.dict(by_alias=True, exclude_unset=True)
        job_dict.pop("_id", None)
        job_dict["created_at"] = datetime.utcnow()
        job_dict["updated_at"] = datetime.utcnow()

        result = await cls.jobs_collection.insert_one(job_dict)
        return await cls.get_job_by_id(str(result.inserted_id))

    @classmethod
    async def update_job(cls, job_id: str, job: JobApplication) -> Optional[JobApplication]:
        job_dict = job.dict(by_alias=True, exclude_unset=True)
        job_dict.pop("_id", None)
        job_dict["updated_at"] = datetime.utcnow()

        result = await cls.jobs_collection.update_one(
            {"_id": ObjectId(job_id)},
            {"$set": job_dict}
        )
        if result.modified_count == 0:
            return None
        return await cls.get_job_by_id(job_id)

    @classmethod
    async def delete_job(cls, job_id: str) -> bool:
        result = await cls.jobs_collection.delete_one({"_id": ObjectId(job_id)})
        if result.deleted_count > 0:
            await cls.reminders_collection.delete_many({"job_id": job_id})
            return True
        return False

    @classmethod
    async def search_jobs(cls, filter_params: JobFilter) -> List[JobApplication]:
        query: Dict[str, Any] = {}

        if filter_params.company or filter_params.job_title:
            search_terms = []
            if filter_params.company:
                search_terms.append(filter_params.company)
            if filter_params.job_title:
                search_terms.append(filter_params.job_title)
            query["$text"] = {"$search": " ".join(search_terms)}

        if filter_params.status:
            query["status"] = filter_params.status
        if filter_params.job_type:
            query["job_type"] = filter_params.job_type
        if filter_params.application_source:
            query["application_source"] = filter_params.application_source
        if filter_params.location:
            query["location"] = {"$regex": filter_params.location, "$options": "i"}
        if filter_params.tags:
            query["tags"] = {"$in": filter_params.tags}

        date_query = {}
        if filter_params.created_after:
            date_query["$gte"] = filter_params.created_after
        if filter_params.created_before:
            date_query["$lte"] = filter_params.created_before
        if date_query:
            query["created_at"] = date_query

        if filter_params.has_upcoming_deadlines:
            query["deadline"] = {"$gt": datetime.utcnow()}
        if filter_params.has_pending_reminders:
            query["reminders"] = {
                "$elemMatch": {
                    "date": {"$gt": datetime.utcnow()},
                    "is_completed": False
                }
            }

        cursor = cls.jobs_collection.find(query)
        return [
            JobApplication(**{**document, "_id": str(document["_id"])})
            async for document in cursor
        ]

    @classmethod
    async def get_upcoming_deadlines(cls, days: int = 7) -> List[JobApplication]:
        now = datetime.utcnow()
        deadline_date = now + timedelta(days=days)
        query = {
            "deadline": {
                "$gt": now,
                "$lte": deadline_date
            }
        }
        cursor = cls.jobs_collection.find(query).sort("deadline", 1)
        return [
            JobApplication(**{**document, "_id": str(document["_id"])})
            async for document in cursor
        ]

    @classmethod
    async def export_to_csv(cls) -> str:
        jobs = await cls.get_all_jobs()
        output = io.StringIO()
        writer = csv.writer(output)

        headers = [
            "Company", "Job Title", "Job Type", "Status", "Location", "Salary",
            "Application Date", "Deadline", "Offer Received Date", "Source",
            "Recruiter Name", "Recruiter Email", "Tags", "Notes"
        ]
        writer.writerow(headers)

        for job in jobs:
            recruiter = job.recruiter_info or {}
            row = [
                job.company,
                job.job_title,
                job.job_type,
                job.status,
                job.location,
                job.salary or "",
                job.application_date.strftime("%Y-%m-%d"),
                job.deadline.strftime("%Y-%m-%d") if job.deadline else "",
                job.offer_received_date.strftime("%Y-%m-%d") if job.offer_received_date else "",
                job.application_source or "",
                recruiter.get("name", ""),
                recruiter.get("email", ""),
                ", ".join(job.tags),
                job.notes or ""
            ]
            writer.writerow(row)

        return output.getvalue()
