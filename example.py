"""
דוגמה מלאה לשימוש ב-Compliance Copilot
======================================

קובץ זה מדגים:
1. אתחול המערכת
2. הכנסת מסמך
3. שאילתות
4. שמירה וטעינה
"""

import os
from datetime import datetime
from pathlib import Path

from copilot_regulation import (
    ComplianceCopilot,
    DocumentMetadata,
    DocumentType,
    UserRole,
    QueryContext
)


def create_sample_document():
    """יוצר מסמך לדוגמה לבדיקה."""
    sample_path = Path("sample_documents")
    sample_path.mkdir(exist_ok=True)

    # יצירת מסמך טקסט לדוגמה (במקום PDF)
    sample_file = sample_path / "sample_policy.txt"

    sample_content = """
מדיניות איסור הלבנת הון - בנק ישראל 2024
========================================

1. מבוא
-------
מסמך זה מגדיר את מדיניות הבנק למניעת הלבנת הון ומימון טרור.
המדיניות מבוססת על הוראות בנק ישראל וחוק איסור הלבנת הון.

1.1 מטרות המדיניות
המדיניות נועדה להבטיח עמידה בדרישות הרגולציה ולהגן על הבנק מפני סיכוני הלבנת הון.

2. הגדרות
---------
2.1 פעולה חשודה
פעולה שאינה מתיישבת עם פעילות עסקית רגילה של הלקוח או שמעוררת חשד להלבנת הון.

2.2 פעולה בלתי רגילה
פעולה החורגת מדפוס הפעילות הרגיל של הלקוח.

3. סכומי סף לדיווח
------------------
3.1 דיווח על פעולות במזומן
כל פעולה במזומן בסכום העולה על 50,000 ש"ח מחייבת דיווח מיידי.

3.2 העברות בינלאומיות
העברות בינלאומיות בסכום העולה על 10,000 דולר מחייבות דיווח תוך 24 שעות.

3.3 פעולות חשודות
פעולות חשודות ידווחו ללא סף מינימלי, לפי שיקול דעת הפקיד.

4. תהליך הדיווח
---------------
4.1 זיהוי
הפקיד מזהה פעולה חשודה או בלתי רגילה.

4.2 תיעוד
הפקיד מתעד את הפעולה ואת הנסיבות בטופס ייעודי.

4.3 דיווח
הדיווח מועבר לקצין הציות תוך שעה מרגע הזיהוי.

4.4 בדיקה
קצין הציות בודק את הדיווח ומחליט על המשך טיפול.

5. סנקציות
----------
5.1 סנקציות פנימיות
עובד שלא ידווח על פעולה חשודה צפוי לסנקציות משמעתיות.

5.2 סנקציות רגולטוריות
הבנק עלול להיות מוטלות עליו סנקציות כספיות ורגולטוריות.

6. הדרכה
--------
כל עובד יעבור הדרכה שנתית בנושא איסור הלבנת הון.
ההדרכה תכלול עדכונים רגולטוריים ומקרי בוחן.
"""

    with open(sample_file, "w", encoding="utf-8") as f:
        f.write(sample_content)

    print(f"נוצר מסמך לדוגמה: {sample_file}")
    return sample_file


def main():
    """הדגמה מלאה של המערכת."""

    print("=" * 60)
    print("Compliance Copilot - דוגמה מלאה")
    print("=" * 60)

    # =====================================================
    # שלב 1: אתחול המערכת
    # =====================================================
    print("\n[1] מאתחל את המערכת...")

    copilot = ComplianceCopilot(
        llm_provider="openai",
        vector_store_path=None  # מתחילים מאפס
    )

    print("    ✓ המערכת אותחלה בהצלחה")

    # =====================================================
    # שלב 2: יצירת מסמך לדוגמה
    # =====================================================
    print("\n[2] יוצר מסמך לדוגמה...")

    sample_file = create_sample_document()

    # =====================================================
    # שלב 3: הגדרת מטא-דאטה והכנסת המסמך
    # =====================================================
    print("\n[3] מכניס את המסמך למערכת...")

    metadata = DocumentMetadata(
        document_id="DOC-2024-AML-001",
        filename="sample_policy.txt",
        document_type=DocumentType.TXT,
        title="מדיניות איסור הלבנת הון 2024",
        version="1.0",
        effective_date=datetime(2024, 1, 1),
        expiry_date=None,
        regulator="בנק ישראל",
        category="AML",
        classification="Internal",
        allowed_roles=[
            UserRole.ADMIN,
            UserRole.COMPLIANCE_OFFICER,
            UserRole.LEGAL,
            UserRole.AUDITOR
        ],
        source_path=str(sample_file)
    )

    # הכנסת המסמך
    num_chunks = copilot.ingest_document(
        file_path=str(sample_file),
        metadata=metadata
    )

    print(f"    ✓ המסמך נוסף בהצלחה - נוצרו {num_chunks} קטעים")

    # =====================================================
    # שלב 4: שמירת ה-index
    # =====================================================
    print("\n[4] שומר את ה-index לדיסק...")

    copilot.save("./vector_store")
    print("    ✓ נשמר בתיקייה ./vector_store")

    # =====================================================
    # שלב 5: שאילתות
    # =====================================================
    print("\n[5] מריץ שאילתות לדוגמה...")

    # הגדרת הקשר משתמש
    context = QueryContext(
        user_id="user123",
        user_role=UserRole.COMPLIANCE_OFFICER,
        department="Compliance",
        country="Israel",
        product_line="Retail Banking"
    )

    # רשימת שאלות לדוגמה
    questions = [
        "מהם סכומי הסף לדיווח על פעולות במזומן?",
        "מהו תהליך הדיווח על פעולה חשודה?",
        "מהן הסנקציות על אי דיווח?",
    ]

    for i, question in enumerate(questions, 1):
        print(f"\n{'─' * 50}")
        print(f"שאלה {i}: {question}")
        print("─" * 50)

        response = copilot.query(
            query=question,
            context=context,
            top_k=3
        )

        print(f"\nתשובה:")
        print(response.answer)

        print(f"\nרמת ביטחון: {response.confidence:.0%}")
        print(f"מספר מקורות: {response.sources_used}")

        if response.citations:
            print("\nמקורות:")
            for citation in response.citations[:2]:  # מציג עד 2 מקורות
                print(f"  • {citation['document_title']}, סעיף {citation['section']}")

        if response.warnings:
            print("\nאזהרות:")
            for warning in response.warnings:
                print(f"  ⚠️ {warning}")

    # =====================================================
    # שלב 6: דוגמה למשתמש ללא הרשאות
    # =====================================================
    print(f"\n{'=' * 60}")
    print("דוגמה למשתמש ללא הרשאות (EMPLOYEE)")
    print("=" * 60)

    unauthorized_context = QueryContext(
        user_id="employee456",
        user_role=UserRole.EMPLOYEE,  # אין הרשאה למסמך זה
        department="Marketing"
    )

    response = copilot.query(
        query="מהם סכומי הסף לדיווח?",
        context=unauthorized_context
    )

    print(f"\nתשובה: {response.answer}")

    # =====================================================
    # סיום
    # =====================================================
    print(f"\n{'=' * 60}")
    print("הדוגמה הסתיימה בהצלחה!")
    print("=" * 60)
    print("\nקבצים שנוצרו:")
    print("  • sample_documents/sample_policy.txt - מסמך לדוגמה")
    print("  • vector_store/ - מאגר הוקטורים")
    print("  • audit_logs/ - לוגים לביקורת")


def demo_load_existing():
    """דוגמה לטעינת index קיים."""

    print("טוען index קיים...")

    copilot = ComplianceCopilot(
        llm_provider="openai",
        vector_store_path="./vector_store"  # טוען מהדיסק
    )

    context = QueryContext(
        user_id="user789",
        user_role=UserRole.COMPLIANCE_OFFICER
    )

    response = copilot.query("מהן הסנקציות?", context)
    print(response.answer)


if __name__ == "__main__":
    main()

    # להרצת דוגמה עם index קיים:
    # demo_load_existing()
