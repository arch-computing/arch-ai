# backend/routers/knowledge.py
"""Knowledge Base documents and RAG chunk management routes."""

import json

from fastapi import APIRouter

from backend.database import db_connection
from backend.rag_engine import chunk_text
from backend.schemas import KnowledgeDocCreate

router = APIRouter(prefix="/api/knowledge", tags=["Knowledge Base"])


@router.get("")
def list_knowledge():
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM knowledge_docs ORDER BY created_at DESC")
        docs = [dict(r) for r in cursor.fetchall()]

        cursor.execute("SELECT id, doc_id, chunk_index, content, metadata_json FROM knowledge_chunks LIMIT 50")
        chunks = [
            {
                "id": r["id"],
                "doc_id": r["doc_id"],
                "chunk_index": r["chunk_index"],
                "content": r["content"],
                "metadata": json.loads(r["metadata_json"]) if r["metadata_json"] else {},
            }
            for r in cursor.fetchall()
        ]
    return {"documents": docs, "sample_chunks": chunks}


@router.post("")
def add_knowledge(doc: KnowledgeDocCreate):
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO knowledge_docs (title, source_type, source_url, content)
            VALUES (?, ?, ?, ?)
            """,
            (doc.title, doc.source_type, doc.source_url, doc.content),
        )
        doc_id = cursor.lastrowid

        chunks = chunk_text(doc.content)
        for idx, chunk_content in enumerate(chunks):
            meta = {
                "doc_id": doc_id,
                "title": doc.title,
                "source_type": doc.source_type,
                "source_url": doc.source_url,
                "chunk_index": idx,
            }
            cursor.execute(
                """
                INSERT INTO knowledge_chunks (doc_id, chunk_index, content, metadata_json)
                VALUES (?, ?, ?, ?)
                """,
                (doc_id, idx, chunk_content, json.dumps(meta)),
            )

        cursor.execute("UPDATE knowledge_docs SET chunk_count = ? WHERE id = ?", (len(chunks), doc_id))

    return {"success": True, "doc_id": doc_id, "chunks_indexed": len(chunks)}


@router.delete("/{doc_id}")
def delete_knowledge(doc_id: int):
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM knowledge_chunks WHERE doc_id = ?", (doc_id,))
        cursor.execute("DELETE FROM knowledge_docs WHERE id = ?", (doc_id,))
    return {"success": True, "deleted_id": doc_id}
