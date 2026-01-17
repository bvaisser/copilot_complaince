# Compliance Copilot - מערכת RAG לפרשנות רגולציה ונהלים

## סקירה כללית

מערכת Copilot מבוססת RAG (Retrieval-Augmented Generation) לפרשנות מסמכי רגולציה, נהלים ומדיניות בסביבה בנקאית. המערכת מספקת תשובות מדויקות עם ציטוטים מלאים למקור (מסמך, סעיף, עמוד), תוך שמירה על עקרונות Governance: הרשאות גישה (RBAC), תיעוד מלא (Audit Log), ומנגנון "Human in the Loop".

---

## ארכיטקטורה

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              COMPLIANCE COPILOT                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐    ┌────────────┐ │
│  │  Document    │───▶│  Ingestion   │───▶│   Vector     │───▶│   Query    │ │
│  │  Store       │    │  Pipeline    │    │   Store      │    │   Engine   │ │
│  │  (PDF/DOCX)  │    │              │    │   (FAISS)    │    │            │ │
│  └──────────────┘    └──────────────┘    └──────────────┘    └────────────┘ │
│                             │                    │                  │        │
│                             ▼                    ▼                  ▼        │
│                      ┌──────────────┐    ┌──────────────┐    ┌────────────┐ │
│                      │  Chunking    │    │  Embeddings  │    │    LLM     │ │
│                      │  Strategy    │    │  (Multilang) │    │ (GPT/Claude)│ │
│                      └──────────────┘    └──────────────┘    └────────────┘ │
│                                                                              │
│  ┌───────────────────────────────────────────────────────────────────────┐  │
│  │                         GOVERNANCE LAYER                               │  │
│  │  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐    │  │
│  │  │    RBAC     │    │  Audit Log  │    │  Human-in-the-Loop      │    │  │
│  │  │  Manager    │    │   Logger    │    │  (Low Confidence Flag)  │    │  │
│  │  └─────────────┘    └─────────────┘    └─────────────────────────┘    │  │
│  └───────────────────────────────────────────────────────────────────────┘  │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## רכיבי המערכת

### 1. Data Models (מודלים)

#### `DocumentType` (Enum)
סוגי מסמכים נתמכים:
- `PDF` - מסמכי PDF
- `DOCX` - מסמכי Word
- `HTML` - דפי HTML
- `TXT` - קבצי טקסט

#### `UserRole` (Enum)
תפקידי משתמש עבור RBAC:
- `ADMIN` - מנהל מערכת (גישה לכל המסמכים)
- `COMPLIANCE_OFFICER` - קצין ציות
- `LEGAL` - משפטי
- `AUDITOR` - מבקר
- `EMPLOYEE` - עובד רגיל

#### `DocumentMetadata`
מטא-דאטה מלא למסמך רגולטורי:

| שדה | תיאור | דוגמה |
|-----|-------|-------|
| `document_id` | מזהה ייחודי | `"DOC-2024-001"` |
| `filename` | שם הקובץ | `"aml_policy.pdf"` |
| `document_type` | סוג המסמך | `DocumentType.PDF` |
| `title` | כותרת המסמך | `"מדיניות איסור הלבנת הון"` |
| `version` | גרסה | `"3.0"` |
| `effective_date` | תאריך תחילת תוקף | `datetime(2024, 1, 1)` |
| `expiry_date` | תאריך פקיעה | `None` (ללא תפוגה) |
| `regulator` | גוף מפקח | `"בנק ישראל"` |
| `category` | קטגוריה | `"AML"`, `"Credit Risk"` |
| `classification` | סיווג | `"Internal"`, `"Confidential"` |
| `allowed_roles` | תפקידים מורשים | `[UserRole.COMPLIANCE_OFFICER]` |
| `source_path` | נתיב מקור | `"/documents/policies/..."` |
| `checksum` | חתימה דיגיטלית | SHA256 hash |

#### `Chunk`
קטע טקסט מתוך מסמך עם מידע ציטוט מלא:

| שדה | תיאור |
|-----|-------|
| `chunk_id` | מזהה ייחודי (UUID) |
| `document_id` | מזהה המסמך המקורי |
| `content` | תוכן הטקסט |
| `page_number` | מספר עמוד (אם רלוונטי) |
| `section_number` | מספר סעיף (לדוג' `"3.2.1"`) |
| `section_title` | כותרת הסעיף |
| `paragraph_number` | מספר פסקה |
| `start_char` / `end_char` | מיקום בטקסט המקורי |
| `embedding` | וקטור embedding |

**מתודה חשובה:**
```python
def get_citation(self, doc_metadata: DocumentMetadata) -> str:
    """יוצר ציטוט קריא לאדם"""
    # פלט: "מסמך: מדיניות AML, גרסה 3.0, סעיף 3.2.1 (דיווח פעולות חשודות), עמוד 15"
```

#### `QueryContext`
הקשר שאילתה - משפר את הרלוונטיות של התשובות:

| שדה | תיאור | דוגמה |
|-----|-------|-------|
| `user_id` | מזהה משתמש | `"user123"` |
| `user_role` | תפקיד | `UserRole.COMPLIANCE_OFFICER` |
| `department` | מחלקה | `"Compliance"` |
| `country` | מדינה | `"Israel"` |
| `product_line` | קו מוצרים | `"Retail Banking"` |
| `customer_type` | סוג לקוח | `"retail"`, `"corporate"` |

#### `RetrievedChunk`
תוצאת retrieval - chunk עם ציון רלוונטיות:

```python
@dataclass
class RetrievedChunk:
    chunk: Chunk                      # הקטע שנשלף
    document_metadata: DocumentMetadata  # מטא-דאטה של המסמך
    similarity_score: float           # ציון דמיון (0-1)
```

#### `CopilotResponse`
תשובת המערכת:

| שדה | תיאור |
|-----|-------|
| `query_id` | מזהה השאילתה (UUID) |
| `answer` | התשובה המלאה |
| `confidence` | רמת ביטחון (0-1) |
| `citations` | רשימת ציטוטים מפורטת |
| `sources_used` | מספר מקורות שנעשה בהם שימוש |
| `has_sufficient_sources` | האם יש מספיק מקורות |
| `warnings` | אזהרות (לדוג' "דורש אישור גורם מוסמך") |

#### `AuditLogEntry`
רשומת Audit Log:

| שדה | תיאור |
|-----|-------|
| `log_id` | מזהה הרשומה |
| `timestamp` | חותמת זמן |
| `user_id` / `user_role` | פרטי המשתמש |
| `query` | השאלה המקורית |
| `query_context` | הקשר מלא |
| `retrieved_documents` | מסמכים שנשלפו |
| `retrieved_chunks` | קטעים שנשלפו |
| `response_summary` | תקציר התשובה |
| `confidence_score` | ציון ביטחון |
| `human_review_required` | האם נדרש אישור אנושי |
| `human_review_completed` | האם אושר |
| `human_reviewer_id` | מזהה המאשר |

---

### 2. Document Parsers (פרסור מסמכים)

#### `DocumentParser` (Abstract Base Class)
ממשק בסיסי לכל parser:

```python
class DocumentParser(ABC):
    @abstractmethod
    def parse(self, file_path: Path) -> tuple[str, dict]:
        """מחזיר (טקסט_מלא, metadata)"""
        pass

    @abstractmethod
    def extract_sections(self, file_path: Path) -> list[dict]:
        """מחזיר רשימת סעיפים עם מטא-דאטה"""
        pass
```

#### `PDFParser`
פרסור מסמכי PDF:

**תהליך העבודה:**
1. קריאת כל עמודי ה-PDF
2. חילוץ טקסט מכל עמוד
3. זיהוי סעיפים לפי תבנית מספור (לדוג' `"1.2.3"`)
4. שמירת מיפוי עמוד-לתוכן

**זיהוי סעיפים:**
```python
# Regex לזיהוי כותרות סעיפים
section_match = re.match(r'^(\d+(?:\.\d+)*)\s*[.\-]?\s*(.+)$', line)
# מזהה: "1.", "1.1", "1.1.1", "3.2.1 כותרת הסעיף"
```

**פלט:**
```python
{
    "content": "תוכן הסעיף...",
    "page": 15,
    "section_number": "3.2.1",
    "section_title": "דיווח על פעולות חשודות"
}
```

#### `DOCXParser`
פרסור מסמכי Word:

**תהליך העבודה:**
1. קריאת מסמך DOCX
2. זיהוי סעיפים לפי סגנונות Heading
3. חילוץ מטא-דאטה מ-core properties

**זיהוי סעיפים:**
- מזהה סגנונות `Heading 1`, `Heading 2` וכו'
- תומך גם בסגנונות בעברית (`כותרת`)

---

### 3. Chunking Strategy (פיצול לקטעים)

#### `SemanticChunker`
אסטרטגיית פיצול סמנטי:

**פרמטרים:**
```python
SemanticChunker(
    max_chunk_size=1000,  # מקסימום תווים בקטע
    min_chunk_size=100,   # מינימום תווים
    overlap=100           # חפיפה בין קטעים
)
```

**אלגוריתם:**
1. **אם יש סעיפים מזוהים** - משתמש בהם כבסיס לחלוקה
2. **אם סעיף גדול מדי** - מפצל לפי גודל עם שמירה על גבולות משפטים
3. **אם אין סעיפים** - fallback לחלוקה לפי גודל

**חלוקה לפי גודל (fallback):**
```python
def _size_based_chunk(self, text: str) -> list[dict]:
    # 1. מנסה לחתוך בגבול פסקה ("\n\n")
    # 2. אם לא - בגבול משפט (".", "!", "?", "\n")
    # 3. שומר על חפיפה (overlap) לשמירת הקשר
```

---

### 4. Embeddings & Vector Store

#### `EmbeddingModel`
מודל embeddings מרובה שפות:

**מודל ברירת מחדל:**
```python
model_name = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
```

**אלטרנטיבות:**
- `intfloat/multilingual-e5-large` - איכות גבוהה יותר, איטי יותר
- `sentence-transformers/LaBSE` - טוב לעברית

**מתודות:**
```python
def embed(self, texts: list[str]) -> np.ndarray:
    """יוצר embeddings לרשימת טקסטים"""

def embed_query(self, query: str) -> np.ndarray:
    """יוצר embedding לשאילתה בודדת"""
```

#### `VectorStore`
מאגר וקטורים מבוסס FAISS:

**אתחול:**
```python
VectorStore(
    embedding_model=EmbeddingModel(),
    index_path="./vector_store"  # אופציונלי - טעינה מדיסק
)
```

**הוספת chunks:**
```python
def add_chunks(self, chunks: list[Chunk], doc_metadata: DocumentMetadata):
    # 1. יוצר embeddings לכל הקטעים
    # 2. מנרמל לcosine similarity
    # 3. מוסיף ל-FAISS index
    # 4. שומר mapping בין faiss_id ל-Chunk
```

**חיפוש:**
```python
def search(
    self,
    query: str,
    top_k: int = 5,
    allowed_doc_ids: set[str] = None,  # RBAC filtering
    min_score: float = 0.3             # סף מינימלי
) -> list[RetrievedChunk]:
```

**אלגוריתם חיפוש:**
1. יצירת embedding לשאילתה
2. נרמול (cosine similarity)
3. חיפוש ב-FAISS
4. סינון לפי RBAC (מסמכים מורשים)
5. סינון לפי min_score
6. החזרת top_k תוצאות

**שמירה וטעינה:**
```python
def save(self, path: str):
    # שומר: index.faiss + metadata.json

def _load(self, path: str):
    # טוען מדיסק
```

---

### 5. RBAC (Role-Based Access Control)

#### `RBACManager`
ניהול הרשאות גישה למסמכים:

```python
class RBACManager:
    def get_allowed_documents(self, user_role: UserRole) -> set[str]:
        """מחזיר רשימת document_ids שהמשתמש יכול לגשת אליהם"""
```

**חוקי גישה:**
- `ADMIN` - גישה לכל המסמכים
- תפקידים אחרים - רק למסמכים שהם ברשימת `allowed_roles`

**שימוש:**
```python
# בעת חיפוש - מסננים תוצאות לפי הרשאות
allowed_docs = self.rbac.get_allowed_documents(context.user_role)
results = self.vector_store.search(query, allowed_doc_ids=allowed_docs)
```

---

### 6. Audit Logger

#### `AuditLogger`
תיעוד מלא של כל שאילתה לצרכי ציות וביקורת:

**מבנה קבצים:**
```
audit_logs/
├── audit_2024-01-15.jsonl
├── audit_2024-01-16.jsonl
└── audit_2024-01-17.jsonl
```

**פורמט JSONL:**
```json
{
  "log_id": "uuid-...",
  "timestamp": "2024-01-17T10:30:00",
  "user_id": "user123",
  "user_role": "compliance_officer",
  "query": "מהם סכומי הסף לדיווח?",
  "query_context": {"department": "Compliance", ...},
  "retrieved_documents": ["DOC-2024-001", "DOC-2024-002"],
  "retrieved_chunks": ["chunk-uuid-1", "chunk-uuid-2"],
  "response_summary": "על פי מדיניות AML...",
  "confidence_score": 0.85,
  "human_review_required": false
}
```

**Human Review:**
```python
def mark_human_review(self, log_id: str, reviewer_id: str, notes: str):
    """מסמן שהתשובה אושרה על ידי אדם"""
```

---

### 7. LLM Integration

#### `LLMClient` (Abstract Base Class)
ממשק אחיד ל-LLMs שונים:

```python
class LLMClient(ABC):
    @abstractmethod
    def generate(self, prompt: str, system_prompt: str) -> str:
        pass
```

#### `OpenAIClient`
```python
OpenAIClient(
    model="gpt-4o",
    temperature=0.1  # נמוך לתשובות עקביות
)
```

#### `AnthropicClient`
```python
AnthropicClient(
    model="claude-sonnet-4-20250514",
    temperature=0.1
)
```

---

### 8. Response Generator

#### `ResponseGenerator`
יצירת תשובות עם ציטוטים:

**System Prompt:**
```
אתה יועץ רגולציה וציות בבנק. תפקידך לענות על שאלות בנושאי רגולציה, נהלים ומדיניות.

כללים חשובים:
1. ענה אך ורק על בסיס המקורות שסופקו לך. אל תמציא מידע.
2. לכל טענה או מידע - ציין את המקור המדויק (מסמך, סעיף, עמוד).
3. אם אין לך מספיק מידע לענות - אמור "לא מצאתי מידע מספיק במקורות הזמינים לי".
4. השתמש בשפה מקצועית אך ברורה.
5. אם יש סתירות בין מקורות - ציין זאת ופרט את הגישות השונות.
6. אל תמליץ על פעולות שמחוץ לסמכותך - הפנה לגורם המתאים.
```

**חישוב Confidence:**
```python
avg_score = sum(scores) / len(scores)
max_score = max(scores)
confidence = min(max_score, avg_score * 1.2)
```

**ספי החלטה:**
```python
HIGH_CONFIDENCE_THRESHOLD = 0.7   # ביטחון גבוה
HUMAN_REVIEW_THRESHOLD = 0.5      # מתחת - דורש אישור אנושי
MIN_SOURCES_FOR_ANSWER = 1        # מינימום מקורות
```

**אזהרות אוטומטיות:**
- `confidence < 0.5`: "תשובה זו דורשת אישור גורם מוסמך לפני שימוש"
- מקור בודד: "התשובה מבוססת על מקור בודד - מומלץ לוודא מול מקורות נוספים"

---

### 9. Main Copilot Class

#### `ComplianceCopilot`
המחלקה הראשית שמאגדת את כל הרכיבים:

**אתחול:**
```python
copilot = ComplianceCopilot(
    vector_store_path="./vector_store",  # נתיב לשמירה/טעינה
    llm_provider="openai",               # או "anthropic"
    embedding_model="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
```

**Ingest מסמך:**
```python
def ingest_document(self, file_path: str, metadata: DocumentMetadata) -> int:
    """
    מזין מסמך למערכת.

    תהליך:
    1. חישוב checksum (SHA256)
    2. פרסור לפי סוג המסמך
    3. חילוץ סעיפים
    4. יצירת chunks
    5. יצירת embeddings
    6. הוספה ל-vector store

    Returns:
        מספר ה-chunks שנוצרו
    """
```

**שאילתה:**
```python
def query(self, query: str, context: QueryContext, top_k: int = 5) -> CopilotResponse:
    """
    עונה על שאלה באמצעות RAG.

    תהליך:
    1. בדיקת הרשאות (RBAC)
    2. Retrieval מה-vector store
    3. יצירת תשובה עם ציטוטים
    4. קביעת צורך ב-human review
    5. רישום ב-audit log

    Returns:
        CopilotResponse עם תשובה, ציטוטים, ואזהרות
    """
```

---

## התקנה

### דרישות מערכת
- Python 3.10+
- 4GB+ RAM (עבור embedding model)

### התקנת dependencies

```bash
pip install faiss-cpu sentence-transformers pypdf python-docx openai anthropic tiktoken
```

### משתני סביבה

```bash
# עבור OpenAI
export OPENAI_API_KEY="sk-..."

# עבור Anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
```

---

## שימוש

### דוגמה בסיסית

```python
from copilot_regulation import (
    ComplianceCopilot,
    DocumentMetadata,
    DocumentType,
    UserRole,
    QueryContext
)
from datetime import datetime

# אתחול
copilot = ComplianceCopilot(llm_provider="openai")

# הגדרת מטא-דאטה למסמך
metadata = DocumentMetadata(
    document_id="DOC-2024-001",
    filename="aml_policy.pdf",
    document_type=DocumentType.PDF,
    title="מדיניות איסור הלבנת הון 2024",
    version="3.0",
    effective_date=datetime(2024, 1, 1),
    expiry_date=None,
    regulator="בנק ישראל",
    category="AML",
    classification="Internal",
    allowed_roles=[UserRole.COMPLIANCE_OFFICER, UserRole.LEGAL],
    source_path="/documents/aml_policy.pdf"
)

# הזנת מסמך
num_chunks = copilot.ingest_document(
    file_path="/path/to/aml_policy.pdf",
    metadata=metadata
)
print(f"נוצרו {num_chunks} קטעים")

# שמירת ה-index
copilot.save("./vector_store")
```

### שאילתה

```python
# הגדרת הקשר משתמש
context = QueryContext(
    user_id="user123",
    user_role=UserRole.COMPLIANCE_OFFICER,
    department="Compliance",
    country="Israel",
    product_line="Retail Banking"
)

# שאילתה
response = copilot.query(
    query="מהם סכומי הסף לדיווח על פעולות חשודות?",
    context=context,
    top_k=5
)

# הדפסת תשובה
print("תשובה:")
print(response.answer)

print("\nמקורות:")
for citation in response.citations:
    print(f"  - {citation['document_title']}, סעיף {citation['section']}, עמוד {citation['page']}")

print(f"\nרמת ביטחון: {response.confidence:.0%}")

if response.warnings:
    print(f"\nאזהרות:")
    for warning in response.warnings:
        print(f"  ⚠️ {warning}")
```

### פלט לדוגמה

```
תשובה:
על פי מדיניות איסור הלבנת הון [1], סכומי הסף לדיווח על פעולות חשודות הם:

1. פעולות במזומן מעל 50,000 ש"ח - דיווח מיידי [1]
2. העברות בינלאומיות מעל 10,000 דולר - דיווח תוך 24 שעות [1]
3. פעולות חריגות ללא סף מינימלי - לפי שיקול דעת הפקיד [2]

יש לשים לב כי סכומים אלו עודכנו בינואר 2024 [1].

מקורות:
  - מדיניות איסור הלבנת הון 2024, סעיף 3.2.1, עמוד 15
  - נוהל דיווח פעולות חשודות, סעיף 2.1, עמוד 8

רמת ביטחון: 87%
```

---

## זרימת עבודה (Flow)

### 1. Ingestion Flow

```
┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐
│  קובץ   │───▶│ Parser  │───▶│Chunking │───▶│Embedding│───▶│  FAISS  │
│PDF/DOCX │    │         │    │         │    │         │    │  Index  │
└─────────┘    └─────────┘    └─────────┘    └─────────┘    └─────────┘
                   │              │              │
                   ▼              ▼              ▼
              ┌─────────┐    ┌─────────┐    ┌─────────┐
              │Metadata │    │ Sections│    │ Vectors │
              │Extraction│    │Detection│    │  Store  │
              └─────────┘    └─────────┘    └─────────┘
```

### 2. Query Flow

```
┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐
│ שאילתה │───▶│  RBAC   │───▶│Retrieval│───▶│   LLM   │───▶│ תשובה + │
│+ Context│    │ Filter  │    │ Top-K   │    │Generate │    │ Citations│
└─────────┘    └─────────┘    └─────────┘    └─────────┘    └─────────┘
                   │              │              │              │
                   ▼              ▼              ▼              ▼
              ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐
              │Allowed  │    │Relevance│    │Citations│    │  Audit  │
              │Documents│    │ Scores  │    │Formatting│   │   Log   │
              └─────────┘    └─────────┘    └─────────┘    └─────────┘
```

---

## הרחבות עתידיות

### API Layer (FastAPI)
```python
# api.py
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel

app = FastAPI()
copilot = ComplianceCopilot(...)

@app.post("/query")
async def query(request: QueryRequest, user: User = Depends(get_current_user)):
    response = copilot.query(request.query, user.context)
    return response.to_dict()
```

### Human Review Workflow
```python
# הוספת endpoint לאישור תשובות
@app.post("/review/{log_id}")
async def submit_review(log_id: str, review: ReviewRequest):
    copilot.audit_logger.mark_human_review(
        log_id=log_id,
        reviewer_id=review.reviewer_id,
        notes=review.notes
    )
```

### Streaming Response
```python
# תמיכה ב-streaming לתשובות ארוכות
async def query_stream(query: str, context: QueryContext):
    async for chunk in copilot.query_stream(query, context):
        yield chunk
```

---

## אבטחה ו-Compliance

### עקרונות מובנים

1. **RBAC** - גישה למסמכים רק למשתמשים מורשים
2. **Audit Trail** - תיעוד מלא של כל שאילתה
3. **No Hallucination** - תשובות רק על בסיס מקורות
4. **Human-in-the-Loop** - flag אוטומטי לתשובות ברמת ביטחון נמוכה
5. **Source Citations** - ציטוט מדויק לכל מידע

### המלצות נוספות

- [ ] הוספת MFA לגישה למערכת
- [ ] הצפנת נתונים at-rest
- [ ] הגבלת rate-limiting
- [ ] retention policy ל-audit logs
- [ ] backup אוטומטי ל-vector store

---

## רישיון

Internal Use Only - לשימוש פנימי בלבד

---

## יצירת קשר

לשאלות ותמיכה - צוות Data & AI
