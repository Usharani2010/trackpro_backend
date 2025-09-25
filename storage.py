import cloudinary
import cloudinary.uploader
from config import settings

def init_cloudinary():
    cloudinary.config(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET
    )

async def upload_resume(file_content: bytes, filename: str) -> str:
    """Upload a resume file to Cloudinary and return the URL"""
    response = cloudinary.uploader.upload(
        file_content,
        folder="trackpro/resumes",
        resource_type="raw",
        public_id=filename
    )
    return response['secure_url']

async def delete_resume(public_id: str) -> bool:
    """Delete a resume file from Cloudinary"""
    try:
        response = cloudinary.uploader.destroy(public_id)
        return response['result'] == 'ok'
    except Exception:
        return False
