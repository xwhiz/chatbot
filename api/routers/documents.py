from fastapi import (
    APIRouter,
    Request,
    Response,
    Form,
    File,
    UploadFile,
    HTTPException,
    status,
)
from fastapi.responses import FileResponse
from bson import ObjectId
from datetime import datetime
from decouple import config
import time

from vectordb_handle import upsert_pdf_to_qdrant, delete_document_from_qdrant


router = APIRouter(prefix="/documents", tags=["Documents"])


@router.get("/count")
async def get_documents_count(request: Request, response: Response):
    app = request.app

    # if it's admin, allow else return unauthorized
    payload = request.state.payload
    if payload["role"] != "admin":
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"success": False, "message": "Unauthorized"}

    count = await app.database["documents"].count_documents({})

    return {
        "success": True,
        "message": "Documents count retrieved successfully",
        "data": count,
    }


@router.get("/")
async def get_documents(
    request: Request, response: Response, page: int = 0, limit: int = 10
):
    app = request.app

    # if it's admin, allow else return unauthorized
    payload = request.state.payload
    if payload["role"] != "admin":
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"success": False, "message": "Unauthorized"}

    documents = (
        await app.database["documents"]
        .find()
        .skip(page * limit)
        .limit(limit)
        .to_list(length=limit)
    )

    documents = [
        {
            "_id": str(document["_id"]),
            "title": document["title"],
            "created_at": document["created_at"],
        }
        for document in documents
    ]

    return {
        "success": True,
        "message": "Documents retrieved successfully",
        "data": documents,
    }


@router.post("/")
async def create_document(
    request: Request,
    response: Response,
    title: str = Form(...),
    file: UploadFile = File(...),
):
    app = request.app

    # Check authorization
    payload = request.state.payload
    if payload["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized"
        )

    # Validate file type
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF files are allowed"
        )

    print("File name:", file.filename)

    import os

    # Create the directory if it doesn't exist
    if not os.path.exists("uploaded_documents"):
        os.makedirs("uploaded_documents")

    # Save file to disk
    file_location = f"uploaded_documents/{time.time()}{file.filename}"
    with open(file_location, "wb+") as file_obj:
        file_obj.write(await file.read())

    print("File saved to:", file_location)

    # Create document in MongoDB
    document = {
        "title": title,
        "file_path": file_location,
        "created_at": datetime.now(),
        "uploaded_by": "admin",
        "is_public": True,
    }

    result = await app.database["documents"].insert_one(document)

    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Could not create document"
        )

    if not result.acknowledged:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Could not create document"
        )

    document_id = str(result.inserted_id)

    print("Uploading to Qdrant")
    upsert_pdf_to_qdrant(app.vector_store, file_location, document_id, "admin")
    print("Uploaded to Qdrant")

    document = {
        "_id": document_id,
        "title": title,
        "created_at": document["created_at"],
    }

    response.status_code = status.HTTP_201_CREATED
    return {
        "success": True,
        "message": "Document created successfully",
        "data": document,
    }


@router.get("/{document_id}")
async def get_document(document_id: str, request: Request, response: Response):
    app = request.app

    # Check authorization
    payload = request.state.payload
    if payload["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized"
        )

    # Fetch the document from MongoDB
    document = await app.database["documents"].find_one({"_id": ObjectId(document_id)})

    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found"
        )

    # Get the file path from the document
    file_path = document.get("file_path")

    if not file_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File path not found"
        )

    # Serve the file
    return FileResponse(
        path=file_path,
        media_type="application/pdf",
        filename=document["title"] + ".pdf",
    )


async def update_accessible_docs_for_all_users(app, document_id: str):
    # Find all users who have the document_id in accessible_docs or have an empty accessible_docs
    users = (
        await app.database["users"]
        .find({"accessible_docs": document_id})
        .to_list(length=None)
    )

    for user in users:
        accessible_docs = user.get("accessible_docs", [])

        # Condition 1: If "all" is in accessible_docs, skip this user
        if "all" in accessible_docs:
            continue

        # Condition 2: If document_id is in accessible_docs, remove it
        if document_id in accessible_docs:
            accessible_docs.remove(document_id)

        # Condition 3: If accessible_docs becomes empty, set it to ["all"]
        if not accessible_docs:
            accessible_docs = ["all"]

        # Update the user's accessible_docs in the database
        await app.database["users"].update_one(
            {"_id": ObjectId(user["_id"])},
            {"$set": {"accessible_docs": accessible_docs}},
        )


@router.delete("/{document_id}")
async def delete_document(document_id: str, request: Request, response: Response):
    app = request.app

    # Check authorization
    payload = request.state.payload
    if payload["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized"
        )

    # Fetch the document from MongoDB
    document = await app.database["documents"].find_one({"_id": ObjectId(document_id)})

    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found"
        )

    delete_document_from_qdrant(app.client, config("COLLECTION_NAME"), document_id)

    # Delete the file from disk
    file_path = document.get("file_path")
    if file_path:
        import os

        if os.path.exists(file_path):
            os.remove(file_path)

    # Delete the document from MongoDB
    result = await app.database["documents"].delete_one({"_id": ObjectId(document_id)})

    await update_accessible_docs_for_all_users(app, document_id)

    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Could not delete document"
        )

    if not result.acknowledged:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Could not delete document"
        )

    return {
        "success": True,
        "message": "Document deleted successfully",
    }


@router.get("/count/{userid}")
async def get_user_documents_count(request: Request, response: Response, userid: str):
    app = request.app

    # if it's admin, allow else return unauthorized
    payload = request.state.payload
    if payload["role"] != "admin":
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"success": False, "message": "Unauthorized"}

    # get current user
    user = await app.database["users"].find_one({"_id": ObjectId(userid)})
    if not user:
        response.status_code = status.HTTP_404_NOT_FOUND
        return {"success": False, "message": "User not found"}

    documents = await app.database["documents"].find({}).to_list(length=1000)

    if user["accessible_docs"] == ["all"]:
        return {
            "success": True,
            "message": "Documents count retrieved successfully",
            "data": len(documents),
        }

    accessible_docs = user["accessible_docs"]
    accessible_docs_count = 0
    for document in documents:
        if str(document["_id"]) in accessible_docs:
            accessible_docs_count += 1

    return {
        "success": True,
        "message": "Documents count retrieved successfully",
        "data": accessible_docs_count,
    }


@router.get("/allowed-docs/{userid}")
async def get_allowed_documents(
    request: Request, response: Response, userid: str, page: int = 0, limit: int = 10
):
    app = request.app

    # if it's admin, allow else return unauthorized
    payload = request.state.payload
    if payload["role"] != "admin":
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"success": False, "message": "Unauthorized"}

    # get current user
    user = await app.database["users"].find_one({"_id": ObjectId(userid)})
    if not user:
        response.status_code = status.HTTP_404_NOT_FOUND
        return {"success": False, "message": "User not found"}

    documents = await app.database["documents"].find({}).to_list(length=1000)

    if user["accessible_docs"] == ["all"]:
        documents = [
            {
                "_id": str(document["_id"]),
                "title": document["title"],
                "created_at": document["created_at"],
            }
            for document in documents
        ]

        return {
            "success": True,
            "message": "Documents retrieved successfully",
            "data": documents,
        }

    accessible_docs = user["accessible_docs"]
    accessible_documents = []
    for document in documents:
        if str(document["_id"]) in accessible_docs:
            accessible_documents.append(
                {
                    "_id": str(document["_id"]),
                    "title": document["title"],
                    "created_at": document["created_at"],
                }
            )

    return {
        "success": True,
        "message": "Documents retrieved successfully",
        "data": accessible_documents,
    }


@router.get("/not-allowed-docs/{userid}")
async def get_not_allowed_docs(request: Request, response: Response, userid: str):
    app = request.app

    # if it's admin, allow else return unauthorized
    payload = request.state.payload
    if payload["role"] != "admin":
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"success": False, "message": "Unauthorized"}

    # get current user
    user = await app.database["users"].find_one({"_id": ObjectId(userid)})
    if not user:
        response.status_code = status.HTTP_404_NOT_FOUND
        return {"success": False, "message": "User not found"}

    documents = await app.database["documents"].find({}).to_list(length=1000)

    if user["accessible_docs"] == ["all"]:
        return {
            "success": True,
            "message": "Documents retrieved successfully",
            "data": [],
        }

    accessible_docs = user["accessible_docs"]
    not_allowed_documents = []
    for document in documents:
        if str(document["_id"]) not in accessible_docs:
            not_allowed_documents.append(
                {
                    "_id": str(document["_id"]),
                    "title": document["title"],
                    "created_at": document["created_at"],
                }
            )

    return {
        "success": True,
        "message": "Documents retrieved successfully",
        "data": not_allowed_documents,
    }


@router.get("/user-allowed-docs/")
async def get_allowed_documents(
    request: Request, response: Response
):
    app = request.app

    # if it's admin, allow else return unauthorized
    payload = request.state.payload
    
    # get current user
    user = await app.database["users"].find_one({"email": payload['email']})
    if not user:
        response.status_code = status.HTTP_404_NOT_FOUND
        return {"success": False, "message": "User not found"}

    documents = await app.database["documents"].find({}).to_list(length=1000)

    if user["accessible_docs"] == ["all"]:
        documents = [
            {
                "id": str(document["_id"]),
                "title": document["title"],
            }
            for document in documents
        ]

        return {
            "success": True,
            "message": "Documents retrieved successfully",
            "data": documents,
        }

    accessible_docs = user["accessible_docs"]
    accessible_documents = []
    for document in documents:
        if str(document["_id"]) in accessible_docs:
            accessible_documents.append(
                {
                    "id": str(document["_id"]),
                    "title": document["title"],
                }
            )

    return {
        "success": True,
        "message": "Documents retrieved successfully",
        "data": accessible_documents,
    }


@router.post("/user-upload")
async def user_upload_document(
    request: Request,
    response: Response,
    title: str = Form(...),
    file: UploadFile = File(...),
):
    app = request.app
    payload = request.state.payload
    user_email = payload["email"]
    
    # Get user from DB
    user = await app.database["users"].find_one({"email": user_email})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    
    user_id = str(user["_id"])
    
    # Validate file type
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF files are allowed"
        )
    
    print("File name:", file.filename)
    
    import os
    
    # Create user-specific directory
    user_dir = f"uploaded_documents/users/{user_id}"
    if not os.path.exists(user_dir):
        os.makedirs(user_dir)
    
    # Save file to disk
    file_location = f"{user_dir}/{time.time()}{file.filename}"
    with open(file_location, "wb+") as file_obj:
        file_obj.write(await file.read())
    
    print("File saved to:", file_location)
    
    # Create document in MongoDB
    document = {
        "title": title,
        "file_path": file_location,
        "created_at": datetime.now(),
        "uploaded_by": user_id,
        "is_public": False,
    }
    
    result = await app.database["documents"].insert_one(document)
    
    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Could not create document"
        )
    
    if not result.acknowledged:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Could not create document"
        )
    
    document_id = str(result.inserted_id)
    
    print("Uploading to Qdrant")
    upsert_pdf_to_qdrant(app.vector_store, file_location, document_id, user_id)
    print("Uploaded to Qdrant")
    
    response.status_code = status.HTTP_201_CREATED
    return {
        "success": True,
        "message": "Document uploaded successfully",
        "data": {
            "_id": document_id,
            "title": title,
            "created_at": document["created_at"],
        },
    }


@router.get("/my-documents")
async def get_my_documents(request: Request, response: Response):
    app = request.app
    payload = request.state.payload
    user_email = payload["email"]
    
    # Get user
    user = await app.database["users"].find_one({"email": user_email})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    
    user_id = str(user["_id"])
    
    # Get user's documents
    documents = await app.database["documents"].find({
        "uploaded_by": user_id
    }).to_list(length=1000)
    
    documents = [
        {
            "id": str(doc["_id"]),
            "title": doc["title"],
            "created_at": doc["created_at"],
        }
        for doc in documents
    ]
    
    return {
        "success": True,
        "message": "Documents retrieved successfully",
        "data": documents,
    }


@router.delete("/my-documents/{document_id}")
async def delete_my_document(document_id: str, request: Request, response: Response):
    app = request.app
    payload = request.state.payload
    user_email = payload["email"]
    
    # Get user
    user = await app.database["users"].find_one({"email": user_email})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    
    user_id = str(user["_id"])
    
    # Find document
    document = await app.database["documents"].find_one({"_id": ObjectId(document_id)})
    
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found"
        )
    
    # Check ownership
    if document.get("uploaded_by") != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Not authorized to delete this document"
        )
    
    # Delete from Qdrant
    delete_document_from_qdrant(app.client, config("COLLECTION_NAME"), document_id)
    
    # Delete file from disk
    file_path = document.get("file_path")
    if file_path:
        import os
        if os.path.exists(file_path):
            os.remove(file_path)
    
    # Delete from MongoDB
    await app.database["documents"].delete_one({"_id": ObjectId(document_id)})
    
    return {
        "success": True,
        "message": "Document deleted successfully",
    }