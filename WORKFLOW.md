# תהליך העבודה - מאיתור מסמך ועד טעינה למערכת

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   1. איתור     │────▶│   2. פרסור     │────▶│   3. פיצול     │────▶│   4. אינדוקס   │
│   והגדרה       │     │   וחילוץ       │     │   לקטעים       │     │   ואחסון       │
└─────────────────┘     └─────────────────┘     └─────────────────┘     └─────────────────┘
```

---

## 1. איתור והגדרת המסמך

**מה קורה:** מזהים מסמך רגולטורי חדש ומגדירים את המטא-דאטה שלו.

**פעולות:**
- איתור קובץ המסמך (PDF/DOCX)
- הגדרת מזהה ייחודי (`document_id`)
- מילוי מטא-דאטה: כותרת, גרסה, תאריך תוקף, רגולטור, קטגוריה
- הגדרת הרשאות גישה (אילו תפקידים יכולים לראות את המסמך)

**קוד:**
```python
from copilot_regulation import DocumentMetadata, DocumentType, UserRole
from datetime import datetime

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
    allowed_roles=[UserRole.COMPLIANCE_OFFICER, UserRole.LEGAL, UserRole.AUDITOR],
    source_path="/documents/policies/aml_policy.pdf"
)
```

**פלט:** אובייקט `DocumentMetadata` מוכן להזנה.

---

## 2. פרסור וחילוץ תוכן

**מה קורה:** המערכת קוראת את הקובץ, מחלצת את הטקסט ומזהה את מבנה הסעיפים.

**פעולות:**
- בחירת parser מתאים (PDF/DOCX)
- חילוץ טקסט מכל עמוד
- זיהוי כותרות סעיפים (לפי מספור `1.2.3` או סגנונות Heading)
- חישוב checksum לזיהוי שינויים עתידיים

**קוד (פנימי):**
```python
# המערכת בוחרת parser לפי סוג המסמך
parser = PDFParser()  # או DOCXParser

# חילוץ סעיפים עם מטא-דאטה
sections = parser.extract_sections(file_path)

# דוגמה לפלט:
# [
#   {"content": "...", "page": 1, "section_number": "1", "section_title": "מבוא"},
#   {"content": "...", "page": 3, "section_number": "2.1", "section_title": "הגדרות"},
#   ...
# ]
```

**פלט:** רשימת סעיפים עם מיקום מדויק (עמוד, מספר סעיף, כותרת).

---

## 3. פיצול לקטעים (Chunking)

**מה קורה:** כל סעיף מפוצל לקטעים בגודל אופטימלי לחיפוש.

**פעולות:**
- בדיקת גודל כל סעיף
- סעיף קטן (עד 1000 תווים) → נשאר כמות שהוא
- סעיף גדול → מפוצל בגבולות משפטים עם חפיפה
- יצירת `Chunk` לכל קטע עם מזהה ייחודי ומידע ציטוט

**קוד (פנימי):**
```python
chunker = SemanticChunker(
    max_chunk_size=1000,  # מקסימום תווים
    min_chunk_size=100,   # מינימום תווים
    overlap=100           # חפיפה לשמירת הקשר
)

# יצירת chunks
for section in sections:
    chunk = Chunk(
        chunk_id="uuid-...",
        document_id="DOC-2024-001",
        content=section["content"],
        page_number=section["page"],
        section_number=section["section_number"],
        section_title=section["section_title"],
        start_char=0,
        end_char=len(section["content"])
    )
    chunks.append(chunk)
```

**פלט:** רשימת `Chunk` objects מוכנים להמרה לוקטורים.

---

## 4. אינדוקס ואחסון

**מה קורה:** כל קטע מומר לוקטור מספרי ונשמר ב-FAISS לחיפוש מהיר.

**פעולות:**
- יצירת embedding לכל chunk (וקטור 384 ממדים)
- נרמול לחיפוש cosine similarity
- הוספה ל-FAISS index
- שמירת mapping בין וקטור למטא-דאטה
- שמירה לדיסק (אופציונלי)

**קוד:**
```python
from copilot_regulation import ComplianceCopilot

# אתחול המערכת
copilot = ComplianceCopilot(llm_provider="openai")

# טעינת המסמך - כל 4 השלבים מתבצעים אוטומטית
num_chunks = copilot.ingest_document(
    file_path="/path/to/aml_policy.pdf",
    metadata=metadata
)

print(f"נוצרו {num_chunks} קטעים")

# שמירה לדיסק
copilot.save("./vector_store")
```

**פלט:**
- מסמך מאונדקס ומוכן לחיפוש
- קבצים בדיסק: `index.faiss` + `metadata.json`

---

## סיכום התהליך

| שלב | קלט | פלט | זמן משוער* |
|-----|-----|-----|-----------|
| 1. איתור והגדרה | קובץ + פרטים | `DocumentMetadata` | ידני |
| 2. פרסור וחילוץ | קובץ PDF/DOCX | רשימת סעיפים | ~1 שניה לעמוד |
| 3. פיצול לקטעים | סעיפים | `Chunk` objects | מיידי |
| 4. אינדוקס ואחסון | chunks | FAISS index | ~0.5 שניה ל-chunk |

*זמנים משוערים, תלוי בחומרה ובגודל המסמך.

---

## דוגמה מלאה - מא' עד ת'

```python
from copilot_regulation import (
    ComplianceCopilot,
    DocumentMetadata,
    DocumentType,
    UserRole
)
from datetime import datetime

# שלב 1: הגדרת המסמך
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

# שלבים 2-4: פרסור, פיצול, ואינדוקס (אוטומטי)
copilot = ComplianceCopilot(llm_provider="openai")
num_chunks = copilot.ingest_document("/path/to/aml_policy.pdf", metadata)

# שמירה
copilot.save("./vector_store")

print(f"המסמך נטען בהצלחה! נוצרו {num_chunks} קטעים.")
```
