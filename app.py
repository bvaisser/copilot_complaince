"""
Compliance Copilot - Streamlit UI
=================================

ממשק משתמש גרפי להעלאת מסמכים ושאילת שאלות.

להרצה:
    streamlit run app.py
"""

import streamlit as st
import tempfile
import os
from datetime import datetime
from pathlib import Path

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

from copilot_regulation import (
    ComplianceCopilot,
    DocumentMetadata,
    DocumentType,
    UserRole,
    QueryContext
)

# =============================================================================
# CONFIGURATION
# =============================================================================

st.set_page_config(
    page_title="Compliance Copilot",
    page_icon="📋",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for RTL support and styling
st.markdown("""
<style>
    .rtl {
        direction: rtl;
        text-align: right;
    }
    .chat-message {
        padding: 1rem;
        border-radius: 0.5rem;
        margin-bottom: 1rem;
    }
    .user-message {
        background-color: #2d4a6b;
        color: #E0E0E0;
        border: 1px solid #3a5a7a;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.3);
    }
    .assistant-message {
        background-color: #2a2a3e;
        color: #E0E0E0;
        border: 1px solid #3a3a4e;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.3);
    }
    .citation-box {
        background-color: #3d2e1f;
        color: #E0E0E0;
        padding: 0.5rem;
        border-radius: 0.3rem;
        margin-top: 0.5rem;
        font-size: 0.9rem;
        border: 1px solid #5a4a3a;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3);
    }
    .warning-box {
        background-color: #4a2a2a;
        color: #FFB3B3;
        padding: 0.5rem;
        border-radius: 0.3rem;
        margin-top: 0.5rem;
        border: 1px solid #6a3a3a;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3);
    }
    .success-box {
        background-color: #1a3a2a;
        color: #B3FFB3;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
        border: 1px solid #2a5a3a;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.3);
    }
    .stTextInput > div > div > input {
        direction: rtl;
        background-color: #2a2a3e;
        color: #E0E0E0;
    }
    /* Additional dark theme styling */
    .main .block-container {
        background-color: #1e1e2e;
    }
    h1, h2, h3, h4, h5, h6 {
        color: #E0E0E0;
    }
    p, div, span {
        color: #E0E0E0;
    }
    /* Chat message styling */
    [data-testid="stChatMessage"] {
        background-color: #2a2a3e;
    }
    /* Sidebar styling */
    [data-testid="stSidebar"] {
        background-color: #1e1e2e;
    }
    /* Button styling */
    .stButton > button {
        background-color: #4A90E2;
        color: white;
        border: none;
        border-radius: 0.3rem;
    }
    .stButton > button:hover {
        background-color: #5aa0f2;
    }
</style>
""", unsafe_allow_html=True)


# =============================================================================
# SESSION STATE INITIALIZATION
# =============================================================================

def init_session_state():
    """Initialize session state variables."""
    if "copilot" not in st.session_state:
        st.session_state.copilot = None

    if "messages" not in st.session_state:
        st.session_state.messages = []

    if "documents" not in st.session_state:
        st.session_state.documents = []

    if "initialized" not in st.session_state:
        st.session_state.initialized = False

    if "openai_api_key" not in st.session_state:
        st.session_state.openai_api_key = ""


def initialize_copilot():
    """Initialize the Copilot system."""
    if st.session_state.copilot is None:
        # Check if API key is set
        api_key = st.session_state.get("openai_api_key", "")
        if not api_key:
            # Try to get from environment variable
            import os
            api_key = os.getenv("OPENAI_API_KEY")
        
        if not api_key:
            st.error("⚠️ נדרש מפתח API של OpenAI. אנא הזן אותו בהגדרות.")
            return False
        
        with st.spinner("מאתחל את המערכת..."):
            try:
                # Pass API key only if provided, otherwise let it use env var
                copilot_kwargs = {
                    "llm_provider": "openai",
                    "vector_store_path": None
                }
                if api_key:
                    copilot_kwargs["openai_api_key"] = api_key
                
                st.session_state.copilot = ComplianceCopilot(**copilot_kwargs)
                st.session_state.initialized = True
            except Exception as e:
                st.error(f"שגיאה באתחול המערכת: {str(e)}")
                return False
    return True


# =============================================================================
# DOCUMENT UPLOAD
# =============================================================================

def get_document_type(filename: str) -> DocumentType:
    """Determine document type from filename."""
    ext = filename.lower().split(".")[-1]
    mapping = {
        "pdf": DocumentType.PDF,
        "docx": DocumentType.DOCX,
        "doc": DocumentType.DOCX,
        "txt": DocumentType.TXT,
    }
    return mapping.get(ext, DocumentType.TXT)


def upload_document():
    """Handle document upload in sidebar."""
    st.sidebar.header("📄 העלאת מסמכים")

    uploaded_file = st.sidebar.file_uploader(
        "בחר קובץ להעלאה",
        type=["pdf", "docx", "txt"],
        help="תומך בקבצי PDF, Word ו-TXT"
    )

    if uploaded_file:
        st.sidebar.markdown("---")
        st.sidebar.subheader("פרטי המסמך")

        # Document metadata form
        doc_title = st.sidebar.text_input(
            "כותרת המסמך",
            value=uploaded_file.name.rsplit(".", 1)[0]
        )

        doc_version = st.sidebar.text_input("גרסה", value="1.0")

        doc_category = st.sidebar.selectbox(
            "קטגוריה",
            ["AML", "Credit Risk", "Operational Risk", "Compliance", "Legal", "HR", "אחר"]
        )

        doc_regulator = st.sidebar.text_input("רגולטור", value="בנק ישראל")

        doc_classification = st.sidebar.selectbox(
            "סיווג",
            ["Internal", "Confidential", "Public"]
        )

        allowed_roles = st.sidebar.multiselect(
            "הרשאות צפייה",
            ["Admin", "Compliance Officer", "Legal", "Auditor", "Employee"],
            default=["Admin", "Compliance Officer"]
        )

        if st.sidebar.button("📥 העלה מסמך", type="primary", use_container_width=True):
            upload_and_process_document(
                uploaded_file,
                doc_title,
                doc_version,
                doc_category,
                doc_regulator,
                doc_classification,
                allowed_roles
            )


def upload_and_process_document(
    uploaded_file,
    title,
    version,
    category,
    regulator,
    classification,
    allowed_roles
):
    """Process and ingest the uploaded document."""
    if not initialize_copilot():
        return

    # Map role strings to UserRole enum
    role_mapping = {
        "Admin": UserRole.ADMIN,
        "Compliance Officer": UserRole.COMPLIANCE_OFFICER,
        "Legal": UserRole.LEGAL,
        "Auditor": UserRole.AUDITOR,
        "Employee": UserRole.EMPLOYEE
    }

    roles = [role_mapping[r] for r in allowed_roles if r in role_mapping]
    if not roles:
        roles = [UserRole.ADMIN]

    # Save uploaded file temporarily
    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{uploaded_file.name.split('.')[-1]}") as tmp_file:
        tmp_file.write(uploaded_file.getvalue())
        tmp_path = tmp_file.name

    try:
        # Create metadata
        doc_id = f"DOC-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

        metadata = DocumentMetadata(
            document_id=doc_id,
            filename=uploaded_file.name,
            document_type=get_document_type(uploaded_file.name),
            title=title,
            version=version,
            effective_date=datetime.now(),
            expiry_date=None,
            regulator=regulator,
            category=category,
            classification=classification,
            allowed_roles=roles,
            source_path=tmp_path
        )

        # Ingest document
        with st.spinner(f"מעבד את המסמך '{title}'..."):
            num_chunks = st.session_state.copilot.ingest_document(
                file_path=tmp_path,
                metadata=metadata
            )

        # Add to documents list
        st.session_state.documents.append({
            "id": doc_id,
            "title": title,
            "filename": uploaded_file.name,
            "category": category,
            "chunks": num_chunks,
            "timestamp": datetime.now()
        })

        st.sidebar.success(f"✅ המסמך נוסף בהצלחה!\nנוצרו {num_chunks} קטעים.")

        # Add system message to chat
        st.session_state.messages.append({
            "role": "system",
            "content": f"📄 המסמך '{title}' נוסף למאגר ({num_chunks} קטעים)"
        })

    except Exception as e:
        st.sidebar.error(f"❌ שגיאה בעיבוד המסמך: {str(e)}")

    finally:
        # Cleanup temp file
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


# =============================================================================
# DOCUMENTS LIST
# =============================================================================

def show_documents_list():
    """Display list of uploaded documents in sidebar."""
    if st.session_state.documents:
        st.sidebar.markdown("---")
        st.sidebar.header("📚 מסמכים במאגר")

        for doc in st.session_state.documents:
            with st.sidebar.expander(f"📄 {doc['title']}", expanded=False):
                st.write(f"**קובץ:** {doc['filename']}")
                st.write(f"**קטגוריה:** {doc['category']}")
                st.write(f"**קטעים:** {doc['chunks']}")
                st.write(f"**נוסף:** {doc['timestamp'].strftime('%H:%M %d/%m/%Y')}")


# =============================================================================
# CHAT INTERFACE
# =============================================================================

def chat_interface():
    """Main chat interface."""
    st.title("🤖 Compliance Copilot")
    st.markdown("שאל שאלות על מסמכי הרגולציה והנהלים שלך")

    # Check if documents are loaded
    if not st.session_state.documents:
        st.info("👈 העלה מסמכים דרך התפריט בצד כדי להתחיל")

    # Display chat messages
    for message in st.session_state.messages:
        if message["role"] == "user":
            with st.chat_message("user"):
                st.markdown(f'<div class="rtl">{message["content"]}</div>', unsafe_allow_html=True)

        elif message["role"] == "assistant":
            with st.chat_message("assistant"):
                st.markdown(f'<div class="rtl">{message["content"]}</div>', unsafe_allow_html=True)

                # Show citations if available
                if "citations" in message and message["citations"]:
                    with st.expander("📚 מקורות"):
                        for i, citation in enumerate(message["citations"], 1):
                            st.markdown(f"""
                            **[{i}] {citation.get('document_title', 'מסמך')}**
                            - סעיף: {citation.get('section', 'לא צוין')}
                            - עמוד: {citation.get('page', 'לא צוין')}
                            - רלוונטיות: {citation.get('relevance_score', 0):.0%}
                            """)

                # Show confidence
                if "confidence" in message:
                    confidence = message["confidence"]
                    color = "green" if confidence > 0.7 else "orange" if confidence > 0.5 else "red"
                    st.markdown(f"רמת ביטחון: :{color}[{confidence:.0%}]")

                # Show warnings
                if "warnings" in message and message["warnings"]:
                    for warning in message["warnings"]:
                        st.warning(f"⚠️ {warning}")

        elif message["role"] == "system":
            with st.chat_message("assistant", avatar="ℹ️"):
                st.info(message["content"])

    # Chat input
    if prompt := st.chat_input("שאל שאלה על המסמכים..."):
        process_user_question(prompt)


def process_user_question(question: str):
    """Process user question and get response."""
    # Add user message
    st.session_state.messages.append({
        "role": "user",
        "content": question
    })

    # Display user message
    with st.chat_message("user"):
        st.markdown(f'<div class="rtl">{question}</div>', unsafe_allow_html=True)

    # Check if copilot is initialized and has documents
    if not st.session_state.copilot or not st.session_state.documents:
        response_text = "אנא העלה מסמכים תחילה כדי שאוכל לענות על שאלות."
        st.session_state.messages.append({
            "role": "assistant",
            "content": response_text
        })
        with st.chat_message("assistant"):
            st.markdown(f'<div class="rtl">{response_text}</div>', unsafe_allow_html=True)
        return

    # Get response from copilot
    with st.chat_message("assistant"):
        with st.spinner("מחפש תשובה..."):
            try:
                context = QueryContext(
                    user_id="streamlit_user",
                    user_role=UserRole.ADMIN,  # Default to admin for demo
                    department="General",
                    country="Israel"
                )

                response = st.session_state.copilot.query(
                    query=question,
                    context=context,
                    top_k=5
                )

                # Display response
                st.markdown(f'<div class="rtl">{response.answer}</div>', unsafe_allow_html=True)

                # Show citations
                if response.citations:
                    with st.expander("📚 מקורות"):
                        for i, citation in enumerate(response.citations, 1):
                            st.markdown(f"""
                            **[{i}] {citation.get('document_title', 'מסמך')}**
                            - סעיף: {citation.get('section', 'לא צוין')}
                            - עמוד: {citation.get('page', 'לא צוין')}
                            - רלוונטיות: {citation.get('relevance_score', 0):.0%}
                            """)

                # Show confidence
                confidence = response.confidence
                color = "green" if confidence > 0.7 else "orange" if confidence > 0.5 else "red"
                st.markdown(f"רמת ביטחון: :{color}[{confidence:.0%}]")

                # Show warnings
                if response.warnings:
                    for warning in response.warnings:
                        st.warning(f"⚠️ {warning}")

                # Save to messages
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": response.answer,
                    "citations": response.citations,
                    "confidence": response.confidence,
                    "warnings": response.warnings
                })

            except Exception as e:
                error_msg = f"שגיאה בעיבוד השאלה: {str(e)}"
                st.error(error_msg)
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": error_msg
                })


# =============================================================================
# SIDEBAR SETTINGS
# =============================================================================

def sidebar_settings():
    """Additional sidebar settings."""
    st.sidebar.markdown("---")
    st.sidebar.header("⚙️ הגדרות")

    # API Key input
    st.sidebar.subheader("🔑 מפתח API")
    api_key_input = st.sidebar.text_input(
        "OpenAI API Key",
        value=st.session_state.get("openai_api_key", ""),
        type="password",
        help="הזן את מפתח ה-API של OpenAI. ניתן גם להגדיר משתנה סביבה OPENAI_API_KEY"
    )
    
    if api_key_input != st.session_state.get("openai_api_key", ""):
        st.session_state.openai_api_key = api_key_input
        # Reset copilot if API key changed
        if st.session_state.copilot is not None:
            st.session_state.copilot = None
            st.session_state.initialized = False
            st.sidebar.info("מפתח API עודכן. המערכת תתאתחל בפעם הבאה.")

    # User role selection
    user_role = st.sidebar.selectbox(
        "תפקיד משתמש",
        ["Admin", "Compliance Officer", "Legal", "Auditor", "Employee"],
        index=0
    )

    # Clear chat button
    if st.sidebar.button("🗑️ נקה שיחה", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

    # Clear all data button
    if st.sidebar.button("🔄 אתחל מחדש", use_container_width=True):
        st.session_state.copilot = None
        st.session_state.messages = []
        st.session_state.documents = []
        st.session_state.initialized = False
        st.rerun()

    # About section
    st.sidebar.markdown("---")
    st.sidebar.markdown("""
    ### 📋 אודות
    **Compliance Copilot** - מערכת RAG לפרשנות מסמכי רגולציה ונהלים.

    ✅ ציטוטים מדויקים
    ✅ הרשאות גישה (RBAC)
    ✅ Audit Log מלא
    ✅ "אני לא יודע" כשאין מקור
    """)


# =============================================================================
# MAIN
# =============================================================================

def main():
    """Main application."""
    init_session_state()

    # Sidebar
    upload_document()
    show_documents_list()
    sidebar_settings()

    # Main chat interface
    chat_interface()


if __name__ == "__main__":
    main()
