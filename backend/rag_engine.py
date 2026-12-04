# backend/rag_engine.py
import re
import math
import json
from collections import Counter
from backend.database import db_connection, init_db

def tokenize(text):
    """Normalize and tokenize text into lowercase word tokens."""
    return re.findall(r'\b[a-zA-Z0-9_\-]+\b', text.lower())

def get_ngrams(tokens, n=3):
    """Extract character n-grams for typo and inflection tolerance."""
    text = " ".join(tokens)
    return [text[i:i+n] for i in range(max(0, len(text) - n + 1))]

def chunk_text(text, chunk_size=200, overlap=40):
    """Split text into coherent chunks based on paragraphs or word count."""
    paragraphs = [p.strip() for p in text.split('\n') if p.strip()]
    chunks = []
    current_chunk = []
    current_length = 0

    for para in paragraphs:
        words = para.split()
        if current_length + len(words) <= chunk_size:
            current_chunk.append(para)
            current_length += len(words)
        else:
            if current_chunk:
                chunks.append("\n\n".join(current_chunk))
            # If a single paragraph is larger than chunk_size, split by words
            if len(words) > chunk_size:
                for i in range(0, len(words), chunk_size - overlap):
                    sub_words = words[i:i + chunk_size]
                    chunks.append(" ".join(sub_words))
                current_chunk = []
                current_length = 0
            else:
                current_chunk = [para]
                current_length = len(words)

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    return chunks if chunks else [text]

def index_all_documents():
    """Ensure all knowledge_docs are chunked and stored in knowledge_chunks."""
    init_db()
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()

        cursor.execute('SELECT id, title, source_type, source_url, content FROM knowledge_docs')
        docs = cursor.fetchall()

        for doc in docs:
            doc_id = doc['id']
            cursor.execute('SELECT COUNT(*) FROM knowledge_chunks WHERE doc_id = ?', (doc_id,))
            count = cursor.fetchone()[0]

            if count == 0:
                chunks = chunk_text(doc['content'])
                for idx, chunk_content in enumerate(chunks):
                    meta = {
                        "doc_id": doc_id,
                        "title": doc['title'],
                        "source_type": doc['source_type'],
                        "source_url": doc['source_url'],
                        "chunk_index": idx
                    }
                    cursor.execute('''
                    INSERT INTO knowledge_chunks (doc_id, chunk_index, content, metadata_json)
                    VALUES (?, ?, ?, ?)
                    ''', (doc_id, idx, chunk_content, json.dumps(meta)))

                cursor.execute('UPDATE knowledge_docs SET chunk_count = ? WHERE id = ?', (len(chunks), doc_id))

class HybridRAGEngine:
    def __init__(self):
        index_all_documents()

    def get_all_chunks(self):
        index_all_documents()
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT id, doc_id, chunk_index, content, metadata_json FROM knowledge_chunks')
            return cursor.fetchall()

    def calculate_bm25_score(self, query_tokens, chunk_tokens, doc_len, avg_doc_len, doc_count, term_doc_freqs, k1=1.5, b=0.75):
        """BM25 relevance score."""
        score = 0.0
        chunk_counts = Counter(chunk_tokens)
        for token in query_tokens:
            if token in chunk_counts:
                tf = chunk_counts[token]
                n_qi = term_doc_freqs.get(token, 1)
                idf = math.log((doc_count - n_qi + 0.5) / (n_qi + 0.5) + 1.0)
                numerator = tf * (k1 + 1)
                denominator = tf + k1 * (1 - b + b * (doc_len / (avg_doc_len or 1)))
                score += idf * (numerator / (denominator or 1))
        return score

    def calculate_ngram_similarity(self, query, chunk_content):
        """Character n-gram Cosine Similarity for robust semantic matching."""
        q_ngrams = Counter(get_ngrams(tokenize(query), n=3))
        c_ngrams = Counter(get_ngrams(tokenize(chunk_content), n=3))

        if not q_ngrams or not c_ngrams:
            return 0.0

        intersection = sum((q_ngrams[ng] * c_ngrams[ng]) for ng in q_ngrams if ng in c_ngrams)
        mag_q = math.sqrt(sum(v * v for v in q_ngrams.values()))
        mag_c = math.sqrt(sum(v * v for v in c_ngrams.values()))

        if mag_q == 0 or mag_c == 0:
            return 0.0
        return intersection / (mag_q * mag_c)

    def search(self, query, top_k=3, confidence_threshold=0.65):
        """
        Hybrid search combining BM25 keyword matching and n-gram semantic similarity.
        Returns top chunks and confidence assessment.
        """
        chunks = self.get_all_chunks()
        if not chunks:
            return {
                "results": [],
                "confidence": 0.0,
                "is_confident": False,
                "guardrail_triggered": True
            }

        query_tokens = tokenize(query)
        if not query_tokens:
            return {
                "results": [],
                "confidence": 0.0,
                "is_confident": False,
                "guardrail_triggered": True
            }

        # Precompute corpus statistics
        doc_count = len(chunks)
        chunk_tokens_map = {}
        term_doc_freqs = Counter()
        total_len = 0

        for chunk in chunks:
            tokens = tokenize(chunk['content'])
            chunk_tokens_map[chunk['id']] = tokens
            total_len += len(tokens)
            unique_terms = set(tokens)
            for t in unique_terms:
                term_doc_freqs[t] += 1

        avg_doc_len = total_len / doc_count if doc_count > 0 else 1.0

        scored_results = []
        for chunk in chunks:
            cid = chunk['id']
            c_tokens = chunk_tokens_map[cid]
            doc_len = len(c_tokens)

            # 1. BM25 score
            bm25 = self.calculate_bm25_score(
                query_tokens, c_tokens, doc_len, avg_doc_len, doc_count, term_doc_freqs
            )

            # 2. Semantic n-gram cosine similarity
            ngram_sim = self.calculate_ngram_similarity(query, chunk['content'])

            # Normalize BM25 into [0, 1] range (sigmoid-style saturation)
            norm_bm25 = (2 / (1 + math.exp(-0.4 * bm25))) - 1

            # Combined hybrid score (weighted)
            hybrid_score = (0.55 * norm_bm25) + (0.45 * ngram_sim)

            meta = json.loads(chunk['metadata_json']) if chunk['metadata_json'] else {}

            scored_results.append({
                "chunk_id": cid,
                "doc_id": chunk['doc_id'],
                "title": meta.get("title", "Knowledge Base"),
                "source_url": meta.get("source_url", ""),
                "content": chunk['content'],
                "score": round(hybrid_score, 4),
                "bm25_score": round(bm25, 4),
                "semantic_score": round(ngram_sim, 4)
            })

        # Sort descending by hybrid score
        scored_results.sort(key=lambda x: x['score'], reverse=True)
        top_results = scored_results[:top_k]

        best_score = top_results[0]['score'] if top_results else 0.0
        # Confidence score normalized to [0, 1]
        confidence = min(max(best_score * 1.35, 0.0), 1.0)

        is_confident = confidence >= confidence_threshold

        return {
            "results": top_results if is_confident else top_results[:1],
            "confidence": round(confidence, 3),
            "is_confident": is_confident,
            "guardrail_triggered": not is_confident
        }

rag_engine = HybridRAGEngine()
