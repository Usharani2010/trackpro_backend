# Script to remove or fix job applications in MongoDB that are not linked to a user
# Run this in your backend environment

import os
from dotenv import load_dotenv
from pymongo import MongoClient
from collections import Counter

load_dotenv()
MONGODB_URL = os.getenv("MONGODB_URL")
DB_NAME = "trackpro"
COLLECTION_NAME = "applications"

client = MongoClient(MONGODB_URL)
db = client[DB_NAME]
collection = db[COLLECTION_NAME]

# Find applications without a username field or with an empty username
orphans = list(collection.find({"$or": [
    {"username": {"$exists": False}},
    {"username": ""},
    {"username": None}
]}))

print(f"Found {len(orphans)} orphaned applications.")

if orphans:
    # Remove orphaned applications
    result = collection.delete_many({"$or": [
        {"username": {"$exists": False}},
        {"username": ""},
        {"username": None}
    ]})
    print(f"Deleted {result.deleted_count} orphaned applications.")
else:
    print("No orphaned applications found.")

# Optionally, print a summary of applications per user
user_counts = Counter(app["username"] for app in collection.find({}) if "username" in app)
print("Applications per user:")
for user, count in user_counts.items():
    print(f"{user}: {count}")
