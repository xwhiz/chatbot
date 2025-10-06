"""
Database Migration Script for User Document Feature

This script adds 'uploaded_by' and 'is_public' fields to existing documents.
All existing documents will be marked as admin documents (public).

Usage:
    python api/migrate_documents.py
"""

import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from decouple import config


async def migrate_documents():
    """Add uploaded_by and is_public fields to existing documents"""
    print("Starting document migration...")
    
    try:
        # Connect to MongoDB
        CONNECTION_STRING = config("MONGODB_URI")
        client = AsyncIOMotorClient(CONNECTION_STRING)
        db = client.get_database("chatbot")
        
        print("Connected to MongoDB")
        
        # Update all existing documents (assume they're admin docs)
        result = await db["documents"].update_many(
            {"uploaded_by": {"$exists": False}},  # Only update docs without these fields
            {
                "$set": {
                    "uploaded_by": "admin",
                    "is_public": True
                }
            }
        )
        
        print(f"✅ Migration completed successfully!")
        print(f"   - Modified {result.modified_count} document(s)")
        print(f"   - Matched {result.matched_count} document(s)")
        
        # Verify migration
        total_docs = await db["documents"].count_documents({})
        admin_docs = await db["documents"].count_documents({"uploaded_by": "admin"})
        
        print(f"\n📊 Database Statistics:")
        print(f"   - Total documents: {total_docs}")
        print(f"   - Admin documents: {admin_docs}")
        print(f"   - User documents: {total_docs - admin_docs}")
        
        client.close()
        print("\n✨ Migration complete! You can now run the application.")
        
    except Exception as e:
        print(f"\n❌ Error during migration: {str(e)}")
        raise


if __name__ == "__main__":
    asyncio.run(migrate_documents())

