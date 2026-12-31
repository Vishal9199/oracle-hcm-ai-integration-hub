"""Tests for HR Policy RAG (MD/TXT/PDF ingestion, BM25 citations, optional LLM fallback, MCP tool & chatbot intent)."""

import io
import importlib.util
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

MCP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = MCP_ROOT.parent
if str(MCP_ROOT) not in sys.path:
    sys.path.insert(0, str(MCP_ROOT))

from app.rag import HRPolicyRAGStore
from app.server import app, mcp


def _make_sample_pdf_bytes(text: str) -> bytes:
    """Builds a minimal valid single-page PDF containing readable text (zero external assets)."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})
    })
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


async def test_rag_markdown_pdf_bm25_citations_and_no_hallucination(tmp_path: Path):
    store = HRPolicyRAGStore(db_path=tmp_path / "rag.db", seed_dir=REPO_ROOT / "knowledge" / "hr-policies")
    docs = store.list_documents()
    assert len(docs) >= 1
    assert any(d["filename"] == "leave-policy.md" for d in docs)

    # 1. Markdown query returns cited carry-forward answer
    res = await store.ask("What is our annual leave carry-forward policy?")
    assert res["grounded"] is True
    assert res["synthesis_mode"] == "extractive"
    assert "5 days" in res["answer"]
    assert res["citations"][0]["filename"] == "leave-policy.md"

    # 2. Real PDF upload & retrieval with page citation
    pdf_bytes = _make_sample_pdf_bytes("Remote work allowance is 500 dollars per year for home office setup.")
    ingested = store.ingest_document("remote-work.pdf", pdf_bytes)
    assert ingested["file_type"] == "pdf" and ingested["chunk_count"] >= 1
    pdf_res = await store.ask("How much is the remote work allowance for home office?")
    assert pdf_res["grounded"] is True
    assert "500" in pdf_res["answer"]
    assert pdf_res["citations"][0]["filename"] == "remote-work.pdf"
    assert pdf_res["citations"][0]["section"] == "Page 1"

    # 3. Unrelated question -> grounded=False (zero hallucination!)
    miss = await store.ask("What is the spacecraft launch trajectory formula?")
    assert miss["grounded"] is False
    assert miss["citations"] == []

    # 4. Delete removes document and chunks
    assert store.delete_document(ingested["doc_id"]) is True
    assert all(d["doc_id"] != ingested["doc_id"] for d in store.list_documents())


async def test_mcp_exposes_search_hr_policy_and_rest_endpoints():
    tools = await mcp.list_tools()
    assert "search_hr_policy" in {t.name for t in tools}

    client = TestClient(app)
    h = client.get("/health").json()
    assert "ragSynthesisMode" in h and h["ragDocumentCount"] >= 1

    r = client.post("/rag/ask", json={"query": "When is a medical certificate required for sick leave?"})
    assert r.status_code == 200
    body = r.json()
    assert body["grounded"] is True
    assert "3 consecutive" in body["answer"]

    bad = client.post("/rag/documents/upload", files={"file": ("evil.exe", b"mz", "application/octet-stream")})
    assert bad.status_code == 400


def test_chatbot_intent_routes_policy_questions_to_rag():
    spec = importlib.util.spec_from_file_location("chat_demo", REPO_ROOT / "scripts" / "chat-demo.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]

    p1 = mod.parse_intent("What is our annual leave carry-forward policy?", "100100")
    assert p1 is not None and p1[0] == "search_hr_policy"

    p2 = mod.parse_intent("How many sick leave days do I get?", "100100")
    assert p2 is not None and p2[0] == "search_hr_policy"

    # Non-policy leave actions MUST still route to live Oracle HCM tools!
    p3 = mod.parse_intent("Show my leave balance", "100100")
    assert p3 is not None and p3[0] == "get_employee_leave_information"

    p4 = mod.parse_intent("Apply annual leave from 2027-05-03 to 2027-05-04", "100100")
    assert p4 is not None and p4[0] == "create_employee_absence"
