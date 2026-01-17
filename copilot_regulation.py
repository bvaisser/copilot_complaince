"""
Compliance Copilot - RAG System for Regulatory Documents
========================================================
מערכת RAG לפרשנות נהלים ורגולציה בבנק
מחזירה תשובות עם ציטוטים מדויקים (סעיף/עמוד/מסמך)

Architecture:
- Document Store: PDF/DOCX/HTML
- Ingestion Pipeline: Parse → Chunk → Embed → Index
- RAG Runtime: Query → Retrieve → Generate with Citations
- Governance: RBAC, Audit Log, "I don't know"
"""

import hashlib
import json
import logging
import os
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional

# Third-party imports (install via pip)
# pip install faiss-cpu sentence-transformers pypdf python-docx openai tiktoken python-dotenv

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# =============================================================================
# DATA MODELS
# =============================================================================

class DocumentType(Enum):
    """Supported document types."""
    PDF = "pdf"
    DOCX = "docx"
    HTML = "html"
    TXT = "txt"


class UserRole(Enum):
    """User roles for RBAC."""
    ADMIN = "admin"
    COMPLIANCE_OFFICER = "compliance_officer"
    LEGAL = "legal"
    AUDITOR = "auditor"
    EMPLOYEE = "employee"


@dataclass
class DocumentMetadata:
    """Metadata for a regulatory document."""
    document_id: str
    filename: str
    document_type: DocumentType
    title: str
    version: str
    effective_date: Optional[datetime]
    expiry_date: Optional[datetime]
    regulator: Optional[str]  # e.g., "Bank of Israel", "Basel Committee"
    category: str  # e.g., "AML", "Credit Risk", "Operational Risk"
    classification: str  # e.g., "Internal", "Confidential", "Public"
    allowed_roles: list[UserRole]  # RBAC - who can access
    source_path: str
    ingestion_date: datetime = field(default_factory=datetime.utcnow)
    checksum: str = ""

    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        data = asdict(self)
        data["document_type"] = self.document_type.value
        data["allowed_roles"] = [r.value for r in self.allowed_roles]
        data["effective_date"] = self.effective_date.isoformat() if self.effective_date else None
        data["expiry_date"] = self.expiry_date.isoformat() if self.expiry_date else None
        data["ingestion_date"] = self.ingestion_date.isoformat()
        return data


@dataclass
class Chunk:
    """A chunk of text from a document with citation info."""
    chunk_id: str
    document_id: str
    content: str
    # Citation information
    page_number: Optional[int]
    section_number: Optional[str]  # e.g., "3.2.1"
    section_title: Optional[str]
    paragraph_number: Optional[int]
    # Position info
    start_char: int
    end_char: int
    # Embedding
    embedding: Optional[np.ndarray] = None

    def get_citation(self, doc_metadata: DocumentMetadata) -> str:
        """Generate human-readable citation."""
        parts = [f"מסמך: {doc_metadata.title}"]
        if doc_metadata.version:
            parts.append(f"גרסה {doc_metadata.version}")
        if self.section_number:
            parts.append(f"סעיף {self.section_number}")
        if self.section_title:
            parts.append(f"({self.section_title})")
        if self.page_number:
            parts.append(f"עמוד {self.page_number}")
        return ", ".join(parts)


@dataclass
class QueryContext:
    """Context for a user query - helps with relevance."""
    user_id: str
    user_role: UserRole
    department: Optional[str] = None
    country: Optional[str] = None
    product_line: Optional[str] = None
    customer_type: Optional[str] = None  # e.g., "retail", "corporate"


@dataclass
class RetrievedChunk:
    """A chunk retrieved from the vector store with score."""
    chunk: Chunk
    document_metadata: DocumentMetadata
    similarity_score: float

    def to_citation_dict(self) -> dict:
        """Convert to citation format for response."""
        return {
            "document_title": self.document_metadata.title,
            "document_id": self.document_metadata.document_id,
            "version": self.document_metadata.version,
            "section": self.chunk.section_number,
            "section_title": self.chunk.section_title,
            "page": self.chunk.page_number,
            "excerpt": self.chunk.content[:200] + "..." if len(self.chunk.content) > 200 else self.chunk.content,
            "relevance_score": round(self.similarity_score, 3)
        }


@dataclass
class CopilotResponse:
    """Response from the Copilot with citations."""
    query_id: str
    answer: str
    confidence: float  # 0-1, based on source quality
    citations: list[dict]
    sources_used: int
    has_sufficient_sources: bool
    warnings: list[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "query_id": self.query_id,
            "answer": self.answer,
            "confidence": self.confidence,
            "citations": self.citations,
            "sources_used": self.sources_used,
            "has_sufficient_sources": self.has_sufficient_sources,
            "warnings": self.warnings,
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class AuditLogEntry:
    """Audit log entry for compliance tracking."""
    log_id: str
    timestamp: datetime
    user_id: str
    user_role: UserRole
    query: str
    query_context: dict
    retrieved_documents: list[str]  # document IDs
    retrieved_chunks: list[str]  # chunk IDs
    response_summary: str
    confidence_score: float
    human_review_required: bool
    human_review_completed: bool = False
    human_reviewer_id: Optional[str] = None
    human_review_timestamp: Optional[datetime] = None
    human_review_notes: Optional[str] = None


# =============================================================================
# DOCUMENT PARSER
# =============================================================================

class DocumentParser(ABC):
    """Abstract base class for document parsers."""

    @abstractmethod
    def parse(self, file_path: Path) -> tuple[str, dict]:
        """
        Parse document and extract text with metadata.

        Returns:
            tuple: (full_text, extraction_metadata)
        """
        pass

    @abstractmethod
    def extract_sections(self, file_path: Path) -> list[dict]:
        """
        Extract sections with their metadata (page, section number, title).

        Returns:
            list of dicts with keys: content, page, section_number, section_title
        """
        pass


class PDFParser(DocumentParser):
    """Parser for PDF documents."""

    def __init__(self):
        try:
            import pypdf
            self.pypdf = pypdf
        except ImportError:
            raise ImportError("pypdf is required: pip install pypdf")

    def parse(self, file_path: Path) -> tuple[str, dict]:
        """Parse PDF and extract text."""
        reader = self.pypdf.PdfReader(str(file_path))

        full_text = ""
        page_texts = []

        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            page_texts.append({"page": i + 1, "text": text})
            full_text += f"\n[PAGE {i + 1}]\n{text}"

        metadata = {
            "num_pages": len(reader.pages),
            "page_texts": page_texts,
            "pdf_metadata": dict(reader.metadata) if reader.metadata else {}
        }

        return full_text, metadata

    def extract_sections(self, file_path: Path) -> list[dict]:
        """Extract sections from PDF - basic implementation."""
        _, metadata = self.parse(file_path)
        sections = []

        for page_info in metadata["page_texts"]:
            # Basic section detection - look for numbered sections
            lines = page_info["text"].split("\n")
            current_section = None
            current_content = []

            for line in lines:
                # Detect section headers (e.g., "1.", "1.1", "1.1.1")
                import re
                section_match = re.match(r'^(\d+(?:\.\d+)*)\s*[.\-]?\s*(.+)$', line.strip())

                if section_match:
                    # Save previous section
                    if current_section:
                        sections.append({
                            "content": "\n".join(current_content),
                            "page": page_info["page"],
                            "section_number": current_section["number"],
                            "section_title": current_section["title"]
                        })

                    current_section = {
                        "number": section_match.group(1),
                        "title": section_match.group(2)
                    }
                    current_content = [line]
                else:
                    current_content.append(line)

            # Don't forget last section
            if current_section:
                sections.append({
                    "content": "\n".join(current_content),
                    "page": page_info["page"],
                    "section_number": current_section["number"],
                    "section_title": current_section["title"]
                })
            elif current_content:
                # No sections found on this page, treat whole page as one chunk
                sections.append({
                    "content": "\n".join(current_content),
                    "page": page_info["page"],
                    "section_number": None,
                    "section_title": None
                })

        return sections


class DOCXParser(DocumentParser):
    """Parser for DOCX documents."""

    def __init__(self):
        try:
            import docx
            self.docx = docx
        except ImportError:
            raise ImportError("python-docx is required: pip install python-docx")

    def parse(self, file_path: Path) -> tuple[str, dict]:
        """Parse DOCX and extract text."""
        doc = self.docx.Document(str(file_path))

        paragraphs = []
        full_text = ""

        for i, para in enumerate(doc.paragraphs):
            para_info = {
                "index": i,
                "text": para.text,
                "style": para.style.name if para.style else None
            }
            paragraphs.append(para_info)
            full_text += para.text + "\n"

        metadata = {
            "num_paragraphs": len(doc.paragraphs),
            "paragraphs": paragraphs,
            "core_properties": {
                "title": doc.core_properties.title,
                "author": doc.core_properties.author,
                "created": str(doc.core_properties.created) if doc.core_properties.created else None,
                "modified": str(doc.core_properties.modified) if doc.core_properties.modified else None
            }
        }

        return full_text, metadata

    def extract_sections(self, file_path: Path) -> list[dict]:
        """Extract sections from DOCX using heading styles."""
        doc = self.docx.Document(str(file_path))
        sections = []

        current_section = None
        current_content = []
        section_counter = 0

        for para in doc.paragraphs:
            style_name = para.style.name if para.style else ""

            # Detect headings
            if "Heading" in style_name or "כותרת" in style_name:
                # Save previous section
                if current_content:
                    sections.append({
                        "content": "\n".join(current_content),
                        "page": None,  # DOCX doesn't have native page info
                        "section_number": str(section_counter) if section_counter else None,
                        "section_title": current_section
                    })

                section_counter += 1
                current_section = para.text
                current_content = [para.text]
            else:
                current_content.append(para.text)

        # Last section
        if current_content:
            sections.append({
                "content": "\n".join(current_content),
                "page": None,
                "section_number": str(section_counter) if section_counter else None,
                "section_title": current_section
            })

        return sections


class TXTParser(DocumentParser):
    """Parser for plain text documents."""

    def parse(self, file_path: Path) -> tuple[str, dict]:
        """Parse TXT and extract text."""
        with open(file_path, "r", encoding="utf-8") as f:
            full_text = f.read()

        lines = full_text.split("\n")
        metadata = {
            "num_lines": len(lines),
            "num_chars": len(full_text)
        }

        return full_text, metadata

    def extract_sections(self, file_path: Path) -> list[dict]:
        """Extract sections from TXT using numbered headers."""
        import re

        with open(file_path, "r", encoding="utf-8") as f:
            full_text = f.read()

        sections = []
        lines = full_text.split("\n")

        current_section = None
        current_content = []

        for line in lines:
            # Detect section headers (e.g., "1.", "1.1", "3.2.1 Title")
            section_match = re.match(r'^(\d+(?:\.\d+)*)\s*[.\-]?\s*(.*)$', line.strip())

            if section_match and len(line.strip()) < 100:  # Headers are usually short
                # Save previous section
                if current_content:
                    sections.append({
                        "content": "\n".join(current_content),
                        "page": None,
                        "section_number": current_section["number"] if current_section else None,
                        "section_title": current_section["title"] if current_section else None
                    })

                current_section = {
                    "number": section_match.group(1),
                    "title": section_match.group(2).strip() if section_match.group(2) else None
                }
                current_content = [line]
            else:
                current_content.append(line)

        # Last section
        if current_content:
            sections.append({
                "content": "\n".join(current_content),
                "page": None,
                "section_number": current_section["number"] if current_section else None,
                "section_title": current_section["title"] if current_section else None
            })

        # If no sections found, return entire text as one section
        if not sections:
            sections.append({
                "content": full_text,
                "page": None,
                "section_number": None,
                "section_title": None
            })

        return sections


# =============================================================================
# CHUNKING STRATEGY
# =============================================================================

class ChunkingStrategy(ABC):
    """Abstract base class for chunking strategies."""

    @abstractmethod
    def chunk(self, text: str, metadata: dict) -> list[dict]:
        """Split text into chunks with metadata."""
        pass


class SemanticChunker(ChunkingStrategy):
    """
    Chunk by semantic sections (preferred for regulatory documents).
    Falls back to size-based chunking if sections not detected.
    """

    def __init__(
        self,
        max_chunk_size: int = 1000,
        min_chunk_size: int = 100,
        overlap: int = 100
    ):
        self.max_chunk_size = max_chunk_size
        self.min_chunk_size = min_chunk_size
        self.overlap = overlap

    def chunk(self, text: str, metadata: dict) -> list[dict]:
        """Chunk text semantically or by size."""
        chunks = []

        # If sections are provided, use them
        if "sections" in metadata and metadata["sections"]:
            for section in metadata["sections"]:
                section_text = section["content"]

                # If section is too large, split it
                if len(section_text) > self.max_chunk_size:
                    sub_chunks = self._size_based_chunk(section_text)
                    for i, sub_chunk in enumerate(sub_chunks):
                        chunks.append({
                            "content": sub_chunk["content"],
                            "page": section.get("page"),
                            "section_number": section.get("section_number"),
                            "section_title": section.get("section_title"),
                            "start_char": sub_chunk["start_char"],
                            "end_char": sub_chunk["end_char"]
                        })
                else:
                    chunks.append({
                        "content": section_text,
                        "page": section.get("page"),
                        "section_number": section.get("section_number"),
                        "section_title": section.get("section_title"),
                        "start_char": 0,
                        "end_char": len(section_text)
                    })
        else:
            # Fallback to size-based chunking
            chunks = self._size_based_chunk(text)

        return chunks

    def _size_based_chunk(self, text: str) -> list[dict]:
        """Split text by size with overlap."""
        chunks = []
        start = 0

        while start < len(text):
            end = start + self.max_chunk_size

            # Try to break at paragraph or sentence boundary
            if end < len(text):
                # Look for paragraph break
                para_break = text.rfind("\n\n", start, end)
                if para_break > start + self.min_chunk_size:
                    end = para_break
                else:
                    # Look for sentence break
                    for sep in [".", "!", "?", "\n"]:
                        sent_break = text.rfind(sep, start + self.min_chunk_size, end)
                        if sent_break > start + self.min_chunk_size:
                            end = sent_break + 1
                            break

            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append({
                    "content": chunk_text,
                    "start_char": start,
                    "end_char": end,
                    "page": None,
                    "section_number": None,
                    "section_title": None
                })

            start = end - self.overlap

        return chunks


# =============================================================================
# EMBEDDING & VECTOR STORE
# =============================================================================

class EmbeddingModel:
    """Wrapper for embedding model."""

    def __init__(self, model_name: str = "intfloat/multilingual-e5-base"):
        """
        Initialize embedding model.

        Using multilingual-e5 for better quality Hebrew support.
        Alternatives:
        - "intfloat/multilingual-e5-large" (best quality, slower)
        - "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" (faster, lower quality)
        """
        self.model = SentenceTransformer(model_name)
        self.dimension = self.model.get_sentence_embedding_dimension()
        self.model_name = model_name

    def embed(self, texts: list[str]) -> np.ndarray:
        """Generate embeddings for texts."""
        # E5 models require "passage: " prefix for documents
        if "e5" in self.model_name.lower():
            texts = [f"passage: {t}" for t in texts]
        embeddings = self.model.encode(texts, convert_to_numpy=True, show_progress_bar=True)
        return embeddings

    def embed_query(self, query: str) -> np.ndarray:
        """Generate embedding for a single query."""
        # E5 models require "query: " prefix for queries
        if "e5" in self.model_name.lower():
            query = f"query: {query}"
        return self.model.encode([query], convert_to_numpy=True)[0]


class Reranker:
    """Cross-encoder reranker for improved retrieval quality."""

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        """
        Initialize reranker with cross-encoder model.

        Cross-encoders are more accurate than bi-encoders for ranking
        but slower (can't pre-compute embeddings).
        """
        try:
            from sentence_transformers import CrossEncoder
            self.model = CrossEncoder(model_name)
            self.enabled = True
            logger.info(f"Reranker initialized with {model_name}")
        except Exception as e:
            logger.warning(f"Failed to load reranker: {e}. Continuing without reranking.")
            self.model = None
            self.enabled = False

    def rerank(
        self,
        query: str,
        chunks: list[RetrievedChunk],
        top_k: int = 5
    ) -> list[RetrievedChunk]:
        """
        Rerank chunks using cross-encoder.

        Args:
            query: The search query
            chunks: List of retrieved chunks to rerank
            top_k: Number of top results to return

        Returns:
            Reranked list of chunks with updated scores
        """
        if not self.enabled or not chunks:
            return chunks[:top_k]

        # Prepare pairs for cross-encoder
        pairs = [(query, chunk.chunk.content) for chunk in chunks]

        # Get cross-encoder scores
        scores = self.model.predict(pairs)

        # Update scores and sort
        for chunk, score in zip(chunks, scores):
            # Combine original score with reranker score (weighted)
            original_weight = 0.3
            reranker_weight = 0.7
            # Normalize reranker score to 0-1 range (sigmoid-like)
            normalized_score = 1 / (1 + np.exp(-score))
            chunk.similarity_score = (
                original_weight * chunk.similarity_score +
                reranker_weight * normalized_score
            )

        # Sort by new combined score
        chunks.sort(key=lambda x: x.similarity_score, reverse=True)

        return chunks[:top_k]


class QueryExpander:
    """Expand queries with synonyms and related terms for better recall."""

    # Hebrew regulatory/compliance synonyms
    HEBREW_SYNONYMS = {
        "דיווח": ["הודעה", "התראה", "דו״ח", "דוח"],
        "פעולה חשודה": ["פעילות חריגה", "התנהגות חשודה", "פעולה בלתי רגילה"],
        "הלבנת הון": ["הלבנה", "AML", "איסור הלבנת הון"],
        "סכום": ["סף", "גובה", "ערך", "שווי"],
        "לקוח": ["מקבל שירות", "בעל חשבון", "משתמש"],
        "בנק": ["מוסד פיננסי", "תאגיד בנקאי", "הבנק"],
        "רגולציה": ["תקנות", "הוראות", "חקיקה", "רגולטור"],
        "ציות": ["עמידה בדרישות", "compliance", "קומפליינס"],
        "סיכון": ["סכנה", "חשיפה", "risk"],
        "אשראי": ["הלוואה", "מסגרת", "credit"],
        "פיקוח": ["בקרה", "ניטור", "מעקב"],
        "מדיניות": ["נוהל", "הנחיות", "מסמך מדיניות"],
        "סנקציות": ["עונשים", "קנסות", "אכיפה"],
    }

    def expand(self, query: str) -> list[str]:
        """
        Expand query with synonyms.

        Returns:
            List of expanded queries including the original
        """
        expanded = [query]

        # Check for synonym matches
        query_lower = query.lower()
        for term, synonyms in self.HEBREW_SYNONYMS.items():
            if term in query_lower:
                for synonym in synonyms[:2]:  # Limit to 2 synonyms per term
                    expanded_query = query.replace(term, synonym)
                    if expanded_query != query:
                        expanded.append(expanded_query)

        return expanded[:4]  # Limit total expansions


class KeywordMatcher:
    """Simple keyword matching for hybrid search."""

    def __init__(self):
        # Hebrew stopwords
        self.stopwords = {
            "של", "את", "על", "עם", "או", "אם", "כי", "לא", "גם", "רק",
            "כל", "הוא", "היא", "הם", "הן", "אני", "אתה", "את", "אנחנו",
            "זה", "זו", "זאת", "אלה", "אלו", "מה", "מי", "איך", "למה",
            "כמה", "איפה", "מתי", "האם", "אשר", "כאשר", "לפני", "אחרי",
            "בין", "תחת", "מעל", "ליד", "בתוך", "מחוץ", "דרך", "בלי",
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "being", "have", "has", "had", "do", "does", "did", "will",
            "would", "could", "should", "may", "might", "must", "can"
        }

    def extract_keywords(self, text: str) -> set[str]:
        """Extract meaningful keywords from text."""
        import re
        # Tokenize
        words = re.findall(r'[\u0590-\u05FF]+|[a-zA-Z]+', text.lower())
        # Filter stopwords and short words
        keywords = {w for w in words if w not in self.stopwords and len(w) > 2}
        return keywords

    def calculate_keyword_score(self, query: str, content: str) -> float:
        """Calculate keyword overlap score."""
        query_keywords = self.extract_keywords(query)
        content_keywords = self.extract_keywords(content)

        if not query_keywords:
            return 0.0

        # Calculate Jaccard-like overlap
        overlap = len(query_keywords & content_keywords)
        score = overlap / len(query_keywords)

        return min(score, 1.0)


class VectorStore:
    """FAISS-based vector store for chunks."""

    def __init__(self, embedding_model: EmbeddingModel, index_path: Optional[str] = None):
        self.embedding_model = embedding_model
        self.dimension = embedding_model.dimension
        self.index_path = index_path

        # Initialize FAISS index
        self.index = faiss.IndexFlatIP(self.dimension)  # Inner product for cosine similarity

        # Store chunk data separately (FAISS only stores vectors)
        self.chunks: dict[int, Chunk] = {}  # faiss_id -> Chunk
        self.doc_metadata: dict[str, DocumentMetadata] = {}  # doc_id -> metadata
        self.next_id = 0

        # Load existing index if provided
        if index_path and os.path.exists(index_path):
            self._load(index_path)

    def add_chunks(self, chunks: list[Chunk], doc_metadata: DocumentMetadata):
        """Add chunks to the vector store."""
        if not chunks:
            return

        # Store document metadata
        self.doc_metadata[doc_metadata.document_id] = doc_metadata

        # Generate embeddings
        texts = [chunk.content for chunk in chunks]
        embeddings = self.embedding_model.embed(texts)

        # Normalize for cosine similarity
        faiss.normalize_L2(embeddings)

        # Add to index
        for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            chunk.embedding = embedding
            self.chunks[self.next_id] = chunk
            self.next_id += 1

        self.index.add(embeddings)
        logger.info(f"Added {len(chunks)} chunks from document {doc_metadata.document_id}")

    def search(
        self,
        query: str,
        top_k: int = 5,
        allowed_doc_ids: Optional[set[str]] = None,
        min_score: float = 0.2,  # Lowered threshold for hybrid search
        use_hybrid: bool = True
    ) -> list[RetrievedChunk]:
        """
        Search for relevant chunks using hybrid search (semantic + keywords).

        Args:
            query: Search query
            top_k: Number of results to return
            allowed_doc_ids: Filter by document IDs (for RBAC)
            min_score: Minimum similarity score threshold
            use_hybrid: Whether to use hybrid search (semantic + keywords)

        Returns:
            List of RetrievedChunk objects
        """
        # Generate query embedding
        query_embedding = self.embedding_model.embed_query(query)
        query_embedding = query_embedding.reshape(1, -1)
        faiss.normalize_L2(query_embedding)

        # Search more candidates for hybrid scoring
        search_k = min(top_k * 5, max(self.index.ntotal, 1))
        if search_k == 0:
            return []

        scores, indices = self.index.search(query_embedding, search_k)

        # Keyword matcher for hybrid search
        keyword_matcher = KeywordMatcher() if use_hybrid else None

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue

            chunk = self.chunks.get(idx)
            if not chunk:
                continue

            doc_metadata = self.doc_metadata.get(chunk.document_id)
            if not doc_metadata:
                continue

            # RBAC filter
            if allowed_doc_ids and chunk.document_id not in allowed_doc_ids:
                continue

            # Calculate hybrid score
            semantic_score = float(score)

            if use_hybrid and keyword_matcher:
                keyword_score = keyword_matcher.calculate_keyword_score(query, chunk.content)
                # Combine scores: 70% semantic, 30% keyword
                hybrid_score = 0.7 * semantic_score + 0.3 * keyword_score
            else:
                hybrid_score = semantic_score

            if hybrid_score < min_score:
                continue

            results.append(RetrievedChunk(
                chunk=chunk,
                document_metadata=doc_metadata,
                similarity_score=hybrid_score
            ))

        # Sort by hybrid score
        results.sort(key=lambda x: x.similarity_score, reverse=True)

        return results[:top_k * 2]  # Return more for reranking

    def save(self, path: str):
        """Save index and metadata to disk."""
        os.makedirs(path, exist_ok=True)

        # Save FAISS index
        faiss.write_index(self.index, os.path.join(path, "index.faiss"))

        # Save metadata
        metadata = {
            "chunks": {
                str(k): {
                    "chunk_id": v.chunk_id,
                    "document_id": v.document_id,
                    "content": v.content,
                    "page_number": v.page_number,
                    "section_number": v.section_number,
                    "section_title": v.section_title,
                    "paragraph_number": v.paragraph_number,
                    "start_char": v.start_char,
                    "end_char": v.end_char
                }
                for k, v in self.chunks.items()
            },
            "doc_metadata": {
                k: v.to_dict() for k, v in self.doc_metadata.items()
            },
            "next_id": self.next_id
        }

        with open(os.path.join(path, "metadata.json"), "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

        logger.info(f"Saved vector store to {path}")

    def _load(self, path: str):
        """Load index and metadata from disk."""
        # Load FAISS index
        self.index = faiss.read_index(os.path.join(path, "index.faiss"))

        # Load metadata
        with open(os.path.join(path, "metadata.json"), "r", encoding="utf-8") as f:
            metadata = json.load(f)

        # Reconstruct chunks
        for k, v in metadata["chunks"].items():
            self.chunks[int(k)] = Chunk(
                chunk_id=v["chunk_id"],
                document_id=v["document_id"],
                content=v["content"],
                page_number=v["page_number"],
                section_number=v["section_number"],
                section_title=v["section_title"],
                paragraph_number=v["paragraph_number"],
                start_char=v["start_char"],
                end_char=v["end_char"]
            )

        # Reconstruct document metadata
        for k, v in metadata["doc_metadata"].items():
            self.doc_metadata[k] = DocumentMetadata(
                document_id=v["document_id"],
                filename=v["filename"],
                document_type=DocumentType(v["document_type"]),
                title=v["title"],
                version=v["version"],
                effective_date=datetime.fromisoformat(v["effective_date"]) if v["effective_date"] else None,
                expiry_date=datetime.fromisoformat(v["expiry_date"]) if v["expiry_date"] else None,
                regulator=v["regulator"],
                category=v["category"],
                classification=v["classification"],
                allowed_roles=[UserRole(r) for r in v["allowed_roles"]],
                source_path=v["source_path"],
                ingestion_date=datetime.fromisoformat(v["ingestion_date"]),
                checksum=v["checksum"]
            )

        self.next_id = metadata["next_id"]
        logger.info(f"Loaded vector store from {path} ({len(self.chunks)} chunks)")


# =============================================================================
# RBAC (Role-Based Access Control)
# =============================================================================

class RBACManager:
    """Manages document access based on user roles."""

    def __init__(self, vector_store: VectorStore):
        self.vector_store = vector_store

    def get_allowed_documents(self, user_role: UserRole) -> set[str]:
        """Get document IDs the user is allowed to access."""
        allowed = set()

        for doc_id, metadata in self.vector_store.doc_metadata.items():
            if self._has_access(user_role, metadata.allowed_roles):
                allowed.add(doc_id)

        return allowed

    def _has_access(self, user_role: UserRole, allowed_roles: list[UserRole]) -> bool:
        """Check if user role has access."""
        # Admin has access to everything
        if user_role == UserRole.ADMIN:
            return True

        return user_role in allowed_roles


# =============================================================================
# AUDIT LOG
# =============================================================================

class AuditLogger:
    """Audit logging for compliance tracking."""

    def __init__(self, log_path: str = "audit_logs"):
        self.log_path = Path(log_path)
        self.log_path.mkdir(exist_ok=True)

    def log_query(
        self,
        user_id: str,
        user_role: UserRole,
        query: str,
        query_context: QueryContext,
        retrieved_chunks: list[RetrievedChunk],
        response: CopilotResponse,
        human_review_required: bool
    ) -> AuditLogEntry:
        """Log a query and response for audit."""
        entry = AuditLogEntry(
            log_id=str(uuid.uuid4()),
            timestamp=datetime.utcnow(),
            user_id=user_id,
            user_role=user_role,
            query=query,
            query_context=asdict(query_context),
            retrieved_documents=list(set(c.document_metadata.document_id for c in retrieved_chunks)),
            retrieved_chunks=[c.chunk.chunk_id for c in retrieved_chunks],
            response_summary=response.answer[:500] if response.answer else "",
            confidence_score=response.confidence,
            human_review_required=human_review_required
        )

        # Write to daily log file
        date_str = entry.timestamp.strftime("%Y-%m-%d")
        log_file = self.log_path / f"audit_{date_str}.jsonl"

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(entry), default=str, ensure_ascii=False) + "\n")

        logger.info(f"Audit log entry created: {entry.log_id}")
        return entry

    def mark_human_review(
        self,
        log_id: str,
        reviewer_id: str,
        notes: str
    ):
        """Mark an entry as reviewed by a human."""
        # In production, this would update the database
        logger.info(f"Human review completed for {log_id} by {reviewer_id}")


# =============================================================================
# LLM INTEGRATION
# =============================================================================

class LLMClient(ABC):
    """Abstract base class for LLM clients."""

    @abstractmethod
    def generate(self, prompt: str, system_prompt: str) -> str:
        """Generate response from LLM."""
        pass


class OpenAIClient(LLMClient):
    """OpenAI API client."""

    def __init__(
        self,
        model: str = "gpt-4o",
        temperature: float = 0.1,
        api_key: Optional[str] = None
    ):
        try:
            import openai
            # Use provided API key or fall back to environment variable
            api_key = api_key or os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise ValueError(
                    "OpenAI API key is required. "
                    "Set OPENAI_API_KEY environment variable or "
                    "pass api_key parameter."
                )
            self.client = openai.OpenAI(api_key=api_key)
        except ImportError:
            raise ImportError("openai is required: pip install openai")

        self.model = model
        self.temperature = temperature

    def generate(self, prompt: str, system_prompt: str) -> str:
        """Generate response using OpenAI API."""
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=self.temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ]
        )
        return response.choices[0].message.content


class AnthropicClient(LLMClient):
    """Anthropic (Claude) API client."""

    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        temperature: float = 0.1,
        api_key: Optional[str] = None
    ):
        try:
            import anthropic
            # Use provided API key or fall back to environment variable
            api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
            if not api_key:
                raise ValueError(
                    "Anthropic API key is required. "
                    "Set ANTHROPIC_API_KEY environment variable or "
                    "pass api_key parameter."
                )
            self.client = anthropic.Anthropic(api_key=api_key)
        except ImportError:
            raise ImportError("anthropic is required: pip install anthropic")

        self.model = model
        self.temperature = temperature

    def generate(self, prompt: str, system_prompt: str) -> str:
        """Generate response using Anthropic API."""
        response = self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            temperature=self.temperature,
            system=system_prompt,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        return response.content[0].text


# =============================================================================
# RESPONSE GENERATOR
# =============================================================================

class ResponseGenerator:
    """Generate responses with citations based on retrieved chunks."""

    SYSTEM_PROMPT = """אתה יועץ רגולציה וציות מומחה בבנק. תפקידך לספק תשובות מדויקות ומבוססות מקורות לשאלות בנושאי רגולציה, נהלים ומדיניות.

## עקרונות יסוד - חובה לעקוב!

### 1. מקורות בלבד
- ענה אך ורק על בסיס המקורות שסופקו. אסור להמציא או להוסיף מידע שאינו במקורות.
- אם המידע לא מופיע במקורות - ציין זאת במפורש.
- העדף ציטוט ישיר מהמקור על פרפרזה.

### 2. ציטוטים מדויקים
- לכל עובדה, מספר, או הנחיה - חובה לציין מקור: [1], [2] וכו'.
- ציין מסמך, סעיף ועמוד כשזמינים.
- אם מידע מופיע במספר מקורות - ציין את כולם.

### 3. כנות לגבי אי-ודאות
- אם המקורות לא מספקים תשובה מלאה - אמור זאת.
- אם יש סתירות בין מקורות - הצג את שתי הגישות.
- אל תנחש - עדיף "לא נמצא במקורות" מאשר תשובה שגויה.

### 4. פורמט התשובה
```
[תשובה ברורה עם ציטוטים [1], [2] משולבים בטקסט]

📚 מקורות:
[1] שם המסמך, סעיף X, עמוד Y
[2] שם המסמך, סעיף X, עמוד Y
```

### 5. שפה ומקצועיות
- השתמש בשפה מקצועית אך ברורה.
- הימנע מהמלצות שמחוץ לסמכותך - הפנה לגורם המתאים.
- היה תמציתי אך מקיף."""

    USER_PROMPT_TEMPLATE = """## שאלה
{query}

## הקשר המשתמש
- תפקיד: {user_role}
- מחלקה: {department}
- מדינה: {country}
- קו מוצרים: {product_line}

## מקורות זמינים (מדורגים לפי רלוונטיות)
{sources}

## הנחיות
1. ענה על השאלה בהתבסס אך ורק על המקורות לעיל.
2. ציין [1], [2] וכו' לכל מידע שאתה מספק.
3. אם המידע אינו מספיק - ציין מה חסר.
4. הוסף סיכום מקורות בסוף התשובה."""

    # Confidence thresholds - improved
    HIGH_CONFIDENCE_THRESHOLD = 0.75
    MEDIUM_CONFIDENCE_THRESHOLD = 0.55
    MIN_SOURCES_FOR_HIGH_CONFIDENCE = 2
    HUMAN_REVIEW_THRESHOLD = 0.5

    def __init__(self, llm_client: LLMClient):
        self.llm_client = llm_client

    def generate(
        self,
        query: str,
        retrieved_chunks: list[RetrievedChunk],
        context: QueryContext
    ) -> CopilotResponse:
        """Generate response with citations."""
        query_id = str(uuid.uuid4())

        # Check if we have sufficient sources
        if not retrieved_chunks:
            return CopilotResponse(
                query_id=query_id,
                answer="לא מצאתי מידע רלוונטי במקורות הזמינים לי. אנא פנה לצוות הציות לקבלת מענה.",
                confidence=0.0,
                citations=[],
                sources_used=0,
                has_sufficient_sources=False,
                warnings=["לא נמצאו מקורות רלוונטיים"]
            )

        # Calculate advanced confidence score
        confidence, confidence_factors = self._calculate_confidence(query, retrieved_chunks)

        # Format sources for prompt
        sources_text = self._format_sources(retrieved_chunks)

        # Build prompt
        prompt = self.USER_PROMPT_TEMPLATE.format(
            query=query,
            user_role=context.user_role.value,
            department=context.department or "לא צוין",
            country=context.country or "לא צוין",
            product_line=context.product_line or "לא צוין",
            sources=sources_text
        )

        # Generate response
        answer = self.llm_client.generate(prompt, self.SYSTEM_PROMPT)

        # Build citations
        citations = [c.to_citation_dict() for c in retrieved_chunks]

        # Determine warnings based on confidence factors
        warnings = self._generate_warnings(confidence, confidence_factors, retrieved_chunks)

        return CopilotResponse(
            query_id=query_id,
            answer=answer,
            confidence=confidence,
            citations=citations,
            sources_used=len(retrieved_chunks),
            has_sufficient_sources=len(retrieved_chunks) >= self.MIN_SOURCES_FOR_HIGH_CONFIDENCE,
            warnings=warnings
        )

    def _calculate_confidence(
        self,
        query: str,
        chunks: list[RetrievedChunk]
    ) -> tuple[float, dict]:
        """
        Calculate advanced confidence score based on multiple factors.

        Returns:
            tuple: (confidence_score, factors_dict)
        """
        factors = {}

        # Factor 1: Retrieval scores (40% weight)
        scores = [c.similarity_score for c in chunks]
        avg_score = sum(scores) / len(scores)
        max_score = max(scores)
        top_3_avg = sum(sorted(scores, reverse=True)[:3]) / min(3, len(scores))
        factors["retrieval_quality"] = top_3_avg

        # Factor 2: Score consistency (15% weight)
        # High variance = less confident (sources disagree on relevance)
        if len(scores) > 1:
            score_variance = np.var(scores)
            consistency = 1.0 - min(score_variance * 2, 0.5)  # Lower variance = higher consistency
        else:
            consistency = 0.7  # Single source penalty
        factors["consistency"] = consistency

        # Factor 3: Number of sources (15% weight)
        source_count_score = min(len(chunks) / 3, 1.0)  # Optimal at 3+ sources
        factors["source_count"] = source_count_score

        # Factor 4: Source diversity (15% weight)
        # Multiple documents = higher confidence
        unique_docs = len(set(c.document_metadata.document_id for c in chunks))
        diversity = min(unique_docs / 2, 1.0)  # Optimal at 2+ documents
        factors["diversity"] = diversity

        # Factor 5: Query-content keyword overlap (15% weight)
        keyword_matcher = KeywordMatcher()
        keyword_scores = [
            keyword_matcher.calculate_keyword_score(query, c.chunk.content)
            for c in chunks[:3]
        ]
        keyword_overlap = sum(keyword_scores) / len(keyword_scores) if keyword_scores else 0
        factors["keyword_match"] = keyword_overlap

        # Calculate weighted confidence
        confidence = (
            0.40 * factors["retrieval_quality"] +
            0.15 * factors["consistency"] +
            0.15 * factors["source_count"] +
            0.15 * factors["diversity"] +
            0.15 * factors["keyword_match"]
        )

        # Apply ceiling and floor
        confidence = max(0.1, min(0.95, confidence))

        # Boost if top score is very high
        if max_score > 0.85:
            confidence = min(confidence * 1.1, 0.95)

        return confidence, factors

    def _generate_warnings(
        self,
        confidence: float,
        factors: dict,
        chunks: list[RetrievedChunk]
    ) -> list[str]:
        """Generate contextual warnings based on confidence factors."""
        warnings = []

        if confidence < self.HUMAN_REVIEW_THRESHOLD:
            warnings.append("⚠️ תשובה זו דורשת אישור גורם מוסמך לפני שימוש")

        if factors.get("source_count", 0) < 0.5:
            warnings.append("📄 התשובה מבוססת על מקור בודד - מומלץ לוודא מול מקורות נוספים")

        if factors.get("diversity", 0) < 0.5:
            warnings.append("📚 כל המקורות מאותו מסמך - שקול לבדוק מסמכים נוספים")

        if factors.get("keyword_match", 0) < 0.3:
            warnings.append("🔍 התאמה חלקית למילות המפתח בשאלה - ייתכן שהתשובה חלקית")

        if factors.get("consistency", 0) < 0.6:
            warnings.append("📊 פיזור גבוה בין רלוונטיות המקורות")

        return warnings

    def _format_sources(self, chunks: list[RetrievedChunk]) -> str:
        """Format sources for the prompt with relevance indicators."""
        sources = []
        for i, chunk in enumerate(chunks, 1):
            citation = chunk.chunk.get_citation(chunk.document_metadata)
            relevance = "🟢" if chunk.similarity_score > 0.7 else "🟡" if chunk.similarity_score > 0.5 else "🟠"
            sources.append(
                f"[{i}] {relevance} רלוונטיות: {chunk.similarity_score:.0%}\n"
                f"    {citation}\n"
                f"    ---\n"
                f"    {chunk.chunk.content}\n"
            )
        return "\n".join(sources)


# =============================================================================
# MAIN COPILOT CLASS
# =============================================================================

class ComplianceCopilot:
    """Main Copilot class orchestrating the enhanced RAG pipeline."""

    def __init__(
        self,
        vector_store_path: Optional[str] = None,
        llm_provider: str = "openai",  # "openai" or "anthropic"
        embedding_model: str = "intfloat/multilingual-e5-base",  # Better model for Hebrew
        use_reranker: bool = True,
        use_query_expansion: bool = True,
        openai_api_key: Optional[str] = None,
        anthropic_api_key: Optional[str] = None
    ):
        """
        Initialize the Compliance Copilot with enhanced retrieval.

        Args:
            vector_store_path: Path to load/save vector store
            llm_provider: LLM provider ("openai" or "anthropic")
            embedding_model: Embedding model to use
            use_reranker: Whether to use cross-encoder reranking
            use_query_expansion: Whether to expand queries with synonyms
            openai_api_key: OpenAI API key (optional, falls back to OPENAI_API_KEY env var)
            anthropic_api_key: Anthropic API key (optional, falls back to ANTHROPIC_API_KEY env var)
        """
        logger.info("Initializing Compliance Copilot with enhanced retrieval...")

        # Initialize components
        self.embedding_model = EmbeddingModel(embedding_model)
        self.vector_store = VectorStore(self.embedding_model, vector_store_path)
        self.rbac = RBACManager(self.vector_store)
        self.audit_logger = AuditLogger()
        self.chunker = SemanticChunker()

        # Enhanced retrieval components
        self.use_reranker = use_reranker
        self.use_query_expansion = use_query_expansion

        if use_reranker:
            self.reranker = Reranker()
        else:
            self.reranker = None

        if use_query_expansion:
            self.query_expander = QueryExpander()
        else:
            self.query_expander = None

        # Initialize parsers
        self.parsers = {
            DocumentType.PDF: PDFParser(),
            DocumentType.DOCX: DOCXParser(),
            DocumentType.TXT: TXTParser(),
        }

        # Initialize LLM
        if llm_provider == "openai":
            self.llm = OpenAIClient(api_key=openai_api_key)
        elif llm_provider == "anthropic":
            self.llm = AnthropicClient(api_key=anthropic_api_key)
        else:
            raise ValueError(f"Unknown LLM provider: {llm_provider}")

        self.response_generator = ResponseGenerator(self.llm)
        logger.info("Compliance Copilot initialized successfully")

    def ingest_document(
        self,
        file_path: str,
        metadata: DocumentMetadata
    ) -> int:
        """
        Ingest a document into the vector store.

        Returns:
            Number of chunks created
        """
        path = Path(file_path)

        # Get parser
        parser = self.parsers.get(metadata.document_type)
        if not parser:
            raise ValueError(f"No parser for document type: {metadata.document_type}")

        # Calculate checksum
        with open(path, "rb") as f:
            metadata.checksum = hashlib.sha256(f.read()).hexdigest()

        # Extract sections
        sections = parser.extract_sections(path)

        # Create chunks
        chunks = []
        for section in sections:
            chunk = Chunk(
                chunk_id=str(uuid.uuid4()),
                document_id=metadata.document_id,
                content=section["content"],
                page_number=section.get("page"),
                section_number=section.get("section_number"),
                section_title=section.get("section_title"),
                paragraph_number=None,
                start_char=0,
                end_char=len(section["content"])
            )
            chunks.append(chunk)

        # Add to vector store
        self.vector_store.add_chunks(chunks, metadata)

        logger.info(f"Ingested document {metadata.document_id}: {len(chunks)} chunks")
        return len(chunks)

    def query(
        self,
        query: str,
        context: QueryContext,
        top_k: int = 5
    ) -> CopilotResponse:
        """
        Answer a query using enhanced RAG with reranking and query expansion.

        Args:
            query: User's question
            context: Query context (user role, department, etc.)
            top_k: Number of chunks to retrieve

        Returns:
            CopilotResponse with answer and citations
        """
        logger.info(f"Processing query: {query[:50]}...")

        # Get allowed documents based on RBAC
        allowed_docs = self.rbac.get_allowed_documents(context.user_role)

        if not allowed_docs:
            response = CopilotResponse(
                query_id=str(uuid.uuid4()),
                answer="אין לך הרשאות לצפות במסמכים הזמינים במערכת. אנא פנה למנהל המערכת.",
                confidence=0.0,
                citations=[],
                sources_used=0,
                has_sufficient_sources=False,
                warnings=["אין הרשאות לצפייה במסמכים"]
            )
            return response

        # Step 1: Query Expansion (if enabled)
        queries_to_search = [query]
        if self.use_query_expansion and self.query_expander:
            queries_to_search = self.query_expander.expand(query)
            logger.info(f"Expanded to {len(queries_to_search)} queries")

        # Step 2: Retrieve with all query variants (hybrid search)
        all_chunks = []
        seen_chunk_ids = set()

        for q in queries_to_search:
            chunks = self.vector_store.search(
                query=q,
                top_k=top_k * 2,  # Get more for reranking
                allowed_doc_ids=allowed_docs,
                use_hybrid=True
            )
            for chunk in chunks:
                if chunk.chunk.chunk_id not in seen_chunk_ids:
                    all_chunks.append(chunk)
                    seen_chunk_ids.add(chunk.chunk.chunk_id)

        logger.info(f"Retrieved {len(all_chunks)} unique chunks")

        # Step 3: Rerank (if enabled)
        if self.use_reranker and self.reranker and self.reranker.enabled:
            retrieved_chunks = self.reranker.rerank(query, all_chunks, top_k)
            logger.info(f"Reranked to top {len(retrieved_chunks)} chunks")
        else:
            # Sort by score and take top_k
            all_chunks.sort(key=lambda x: x.similarity_score, reverse=True)
            retrieved_chunks = all_chunks[:top_k]

        # Step 4: Generate response
        response = self.response_generator.generate(
            query=query,
            retrieved_chunks=retrieved_chunks,
            context=context
        )

        # Determine if human review is required
        human_review_required = response.confidence < ResponseGenerator.HUMAN_REVIEW_THRESHOLD
        logger.info(f"Response confidence: {response.confidence:.2%}, human review: {human_review_required}")

        # Audit log
        self.audit_logger.log_query(
            user_id=context.user_id,
            user_role=context.user_role,
            query=query,
            query_context=context,
            retrieved_chunks=retrieved_chunks,
            response=response,
            human_review_required=human_review_required
        )

        return response

    def save(self, path: str):
        """Save the vector store to disk."""
        self.vector_store.save(path)

    def load(self, path: str):
        """Load the vector store from disk."""
        self.vector_store._load(path)


# =============================================================================
# USAGE EXAMPLE
# =============================================================================

def main():
    """Example usage of the Compliance Copilot."""

    # Initialize copilot
    copilot = ComplianceCopilot(
        llm_provider="openai",  # or "anthropic"
        embedding_model="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )

    # Example: Ingest a document
    doc_metadata = DocumentMetadata(
        document_id="DOC-2024-001",
        filename="aml_policy_2024.pdf",
        document_type=DocumentType.PDF,
        title="מדיניות איסור הלבנת הון 2024",
        version="3.0",
        effective_date=datetime(2024, 1, 1),
        expiry_date=None,
        regulator="בנק ישראל",
        category="AML",
        classification="Internal",
        allowed_roles=[UserRole.COMPLIANCE_OFFICER, UserRole.LEGAL, UserRole.AUDITOR],
        source_path="/documents/policies/aml_policy_2024.pdf"
    )

    # Ingest document (uncomment when you have the actual file)
    # num_chunks = copilot.ingest_document(
    #     file_path="/path/to/aml_policy_2024.pdf",
    #     metadata=doc_metadata
    # )
    # print(f"Ingested {num_chunks} chunks")

    # Example: Query
    context = QueryContext(
        user_id="user123",
        user_role=UserRole.COMPLIANCE_OFFICER,
        department="Compliance",
        country="Israel",
        product_line="Retail Banking"
    )

    # query_response = copilot.query(
    #     query="מהם סכומי הסף לדיווח על פעולות חשודות?",
    #     context=context,
    #     top_k=5
    # )

    # print("=" * 50)
    # print("תשובה:")
    # print(query_response.answer)
    # print("\n" + "=" * 50)
    # print("מקורות:")
    # for citation in query_response.citations:
    #     print(f"  - {citation['document_title']}, {citation['section']}, עמוד {citation['page']}")
    # print(f"\nרמת ביטחון: {query_response.confidence:.2f}")
    # if query_response.warnings:
    #     print(f"אזהרות: {', '.join(query_response.warnings)}")

    # Save vector store
    # copilot.save("./vector_store")

    print("Compliance Copilot initialized successfully!")
    print("Uncomment the example code to ingest documents and run queries.")


if __name__ == "__main__":
    main()
