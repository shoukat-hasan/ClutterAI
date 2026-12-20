"""ClutterAI Streamlit web demo mirroring the desktop Archival Spruce & Carbon-Pine UI.

Strictly isolated from the PySide6 desktop app: reuses only pure-Python domain,
extractor, classifier, organizer, and optional Groq gate modules. Uploaded files are
processed in a temporary directory solely during extraction and discarded immediately;
organized output is built in memory as a downloadable ZIP archive.
"""

from __future__ import annotations

import io
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import __version__
from app.ai.cloud_gate import CloudPolicy
from app.ai.groq_client import GroqClient
from app.config import (
    CONFIDENCE_HIGH_THRESHOLD,
    CONFIDENCE_REVIEW_THRESHOLD,
    DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES,
    DEFAULT_GROQ_MODEL,
    OUTPUT_DIR_NAME,
    SUPPORTED_EXTENSIONS,
)
from app.core.classifier import DocumentClassifier
from app.core.filename import sanitize_filename
from app.core.organizer import build_destination
from app.domain.categories import (
    CATEGORY_TREE,
    format_category_label,
    is_needs_review_category,
    iter_menu_categories,
)
from app.domain.models import ExtractionResult, ScannedFile
from app.extractors.registry import ExtractorRegistry
from app.safety.conflict_resolver import ConflictResolver

# Exact Archival Spruce & Carbon-Pine palette tokens (matches app/ui/theme.py)
DAYLIGHT = {
    "bg": "#EAEAE4",
    "surface": "#F4F4EF",
    "surface-raised": "#FFFFFF",
    "ink": "#161B1A",
    "ink-soft": "#525C58",
    "line": "#D1D5CE",
    "primary": "#0F6B5E",
    "on-primary": "#FFFFFF",
    "primary-soft": "#D4E7E2",
    "marker": "#E6F23C",
    "ok": "#197B55",
    "danger": "#B8324A",
}

NIGHT_DESK = {
    "bg": "#0E1312",
    "surface": "#161D1B",
    "surface-raised": "#1F2826",
    "ink": "#ECF2EE",
    "ink-soft": "#98A8A2",
    "line": "#2A3633",
    "primary": "#3EC4AC",
    "on-primary": "#0E1312",
    "primary-soft": "#1A3B35",
    "marker": "#E6F23C",
    "ok": "#49D193",
    "danger": "#F06A82",
}

CATEGORY_COLORS = {
    "Finance": ("#0B7C78", "#FFFFFF"),
    "Education": ("#D98A1F", "#161B1A"),
    "Personal": ("#C2477F", "#FFFFFF"),
    "Work": ("#4F7A28", "#FFFFFF"),
    "Legal": ("#8A3FC0", "#FFFFFF"),
    "Health": ("#B83E35", "#FFFFFF"),
    "Travel": ("#2E8FD0", "#FFFFFF"),
    "Business": ("#3E5C76", "#FFFFFF"),
    "Other": ("#8A89A6", "#161B1A"),
    "Needs_Review": ("#E6F23C", "#161B1A"),
}

STAGES = ("Scan", "Review", "Plan", "Apply", "History", "Settings")


@dataclass
class WebDocItem:
    id: int
    filename: str
    extension: str
    size_bytes: int
    data: bytes
    category: str
    subcategory: str
    document_type: str
    suggested_filename: str
    confidence: float
    source: str
    reason: str
    sensitive: bool
    extraction_ok: bool
    extraction_error: str | None
    used_ocr: bool
    is_reviewed: bool = False
    excerpt_preview: str = ""

    @property
    def band(self) -> str:
        if not self.extraction_ok:
            return "failed"
        if is_needs_review_category(self.category, self.subcategory):
            return "needs_review"
        if self.confidence >= CONFIDENCE_HIGH_THRESHOLD:
            return "confident"
        if self.confidence >= CONFIDENCE_REVIEW_THRESHOLD:
            return "worth_a_look"
        return "needs_review"


class _SessionGroqClient(GroqClient):
    """Uses an optional session-only API key entered in the browser (never persisted)."""

    def __init__(self, api_key: str, model: str) -> None:
        super().__init__(model=model)
        self._session_key = api_key.strip()

    def classify_excerpt(self, excerpt: str, *, model: str | None = None) -> str:
        if not self._session_key:
            from app.ai.groq_client import CloudUnavailable

            raise CloudUnavailable("No session API key provided.")
        payload = {
            "model": model or self._model,
            "messages": __import__("app.ai.prompts", fromlist=["build_messages"]).build_messages(
                excerpt
            ),
            "temperature": 0.1,
            "max_completion_tokens": 1024,
            "response_format": {"type": "json_object"},
        }
        response = self._post_with_retries(payload, self._session_key)
        body = response.json()
        return body["choices"][0]["message"]["content"]


def _init_state() -> None:
    defaults: dict[str, Any] = {
        "theme": "Daylight",
        "stage": "Scan",
        "docs": [],
        "unsupported_note": "",
        "history": [],
        "cloud_audit": [],
        "cloud_enabled": False,
        "cloud_consent": False,
        "groq_model": DEFAULT_GROQ_MODEL,
        "groq_session_key": "",
        "local_only_cats": list(DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES),
        "cloud_notice": "",
        "zip_ready_bytes": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _tokens() -> dict[str, str]:
    return NIGHT_DESK if st.session_state["theme"] == "Night desk" else DAYLIGHT


def _inject_css(t: dict[str, str]) -> None:
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@500;600;700&family=Hanken+Grotesk:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');

        :root {{
            --bg: {t['bg']};
            --surface: {t['surface']};
            --surface-raised: {t['surface-raised']};
            --ink: {t['ink']};
            --ink-soft: {t['ink-soft']};
            --line: {t['line']};
            --primary: {t['primary']};
            --on-primary: {t['on-primary']};
            --primary-soft: {t['primary-soft']};
            --marker: {t['marker']};
            --ok: {t['ok']};
            --danger: {t['danger']};
        }}

        html, body, [data-testid="stAppViewContainer"], .stApp {{
            background-color: var(--bg) !important;
            color: var(--ink) !important;
            font-family: 'Hanken Grotesk', system-ui, sans-serif !important;
        }}
        [data-testid="stHeader"] {{
            background: transparent !important;
        }}
        .block-container {{
            max-width: 1180px !important;
            padding-top: 1.2rem !important;
            padding-bottom: 4.5rem !important;
        }}
        h1, h2, h3, .clutter-display {{
            font-family: 'Bricolage Grotesque', system-ui, sans-serif !important;
            color: var(--ink) !important;
            letter-spacing: -0.02em;
        }}
        .clutter-soft {{
            color: var(--ink-soft) !important;
            font-size: 0.94rem;
        }}
        .clutter-mono {{
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.80rem;
        }}
        .clutter-card {{
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 12px;
            padding: 18px 20px;
            margin-bottom: 12px;
        }}
        .clutter-card-raised {{
            background: var(--surface-raised);
            border: 1px solid var(--line);
            border-radius: 12px;
            padding: 18px 20px;
            margin-bottom: 12px;
        }}
        .clutter-kpi {{
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 12px;
            padding: 16px 20px;
        }}
        .clutter-kpi-num {{
            font-family: 'Bricolage Grotesque', sans-serif;
            font-size: 2.3rem;
            font-weight: 600;
            line-height: 1.05;
            color: var(--ink);
        }}
        .clutter-kpi-lbl {{
            color: var(--ink-soft);
            font-size: 0.85rem;
            margin-top: 4px;
            display: flex;
            align-items: center;
            gap: 7px;
        }}
        .clutter-dot {{
            width: 9px;
            height: 9px;
            border-radius: 999px;
            display: inline-block;
        }}
        .clutter-pill {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: var(--surface-raised);
            color: var(--ink);
            border: 1px solid var(--line);
            border-radius: 999px;
            padding: 4px 12px;
            font-size: 0.8rem;
            font-weight: 500;
            margin-right: 6px;
        }}
        .clutter-pill-ok {{
            background: color-mix(in srgb, var(--ok) 14%, transparent);
            color: var(--ok);
            border: 1px solid color-mix(in srgb, var(--ok) 35%, transparent);
            border-radius: 999px;
            padding: 3px 11px;
            font-size: 0.78rem;
            font-weight: 600;
        }}
        .clutter-tab {{
            display: inline-block;
            border-radius: 6px 6px 0 0;
            padding: 2px 10px;
            font-size: 0.76rem;
            font-weight: 600;
        }}
        .clutter-path-pill {{
            background: var(--primary-soft);
            color: var(--ink);
            border-radius: 6px;
            padding: 2px 8px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.78rem;
        }}
        .clutter-brand {{
            display: flex;
            align-items: center;
            gap: 10px;
            font-family: 'Bricolage Grotesque', sans-serif;
            font-weight: 600;
            font-size: 1.1rem;
            color: var(--ink);
            padding: 4px 0;
        }}
        .clutter-nr-edge {{
            border-left: 4px solid var(--marker) !important;
        }}
        .clutter-mode-strip {{
            position: fixed;
            left: 0;
            right: 0;
            bottom: 0;
            height: 34px;
            background: var(--primary-soft);
            border-top: 1px solid var(--line);
            color: var(--ink);
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 24px;
            font-size: 0.82rem;
            z-index: 999;
        }}
        .clutter-mode-strip.done {{
            background: var(--surface);
            color: var(--ok);
            font-weight: 600;
        }}
        div.stButton > button[kind="primary"] {{
            background-color: var(--primary) !important;
            color: var(--on-primary) !important;
            border: none !important;
            border-radius: 6px !important;
            font-weight: 600 !important;
        }}
        div.stButton > button {{
            border-radius: 6px !important;
            border: 1px solid var(--line) !important;
            background: var(--surface-raised) !important;
            color: var(--ink) !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _brand_svg(t: dict[str, str]) -> str:
    return (
        f'<svg width="24" height="24" viewBox="0 0 24 24" fill="none">'
        f'<path d="M3 6.5C3 5.4 3.9 4.5 5 4.5H9.4L11.3 6.7H19C20.1 6.7 21 7.6 21 8.7V17.5'
        f'C21 18.6 20.1 19.5 19 19.5H5C3.9 19.5 3 18.6 3 17.5V6.5Z" '
        f'fill="{t["primary"]}24" stroke="{t["primary"]}" stroke-width="1.8" stroke-linejoin="round"/>'
        f'<line x1="7.4" y1="13.4" x2="16.6" y2="13.4" stroke="{t["ink"]}" stroke-width="1.7" stroke-linecap="round"/>'
        f'<circle cx="16.6" cy="10.2" r="1.8" fill="{t["marker"]}"/></svg>'
    )


def _cat_badge(category: str, subcategory: str = "") -> str:
    key = "Needs_Review" if is_needs_review_category(category, subcategory) else category
    bg, fg = CATEGORY_COLORS.get(key, CATEGORY_COLORS["Other"])
    label = format_category_label(key)
    border = "border: 1px solid #161B1A;" if key == "Needs_Review" else ""
    return f'<span class="clutter-tab" style="background:{bg};color:{fg};{border}">{label}</span>'


def _sample_pack() -> list[tuple[str, bytes]]:
    return [
        (
            "ke_electricity_bill_dec.txt",
            (
                "K-Electric Electricity Bill\n"
                "Consumer Number: 0400012345678\n"
                "Units Consumed: 350\n"
                "Meter Reading: 18200\n"
                "Due Date: 2026-12-28\n"
                "Total Payable: PKR 16,400\n"
            ).encode("utf-8"),
        ),
        (
            "hbl_bank_statement.txt",
            (
                "HBL Bank Statement of Account\n"
                "Opening Balance: 120000\n"
                "Closing Balance: 145500\n"
                "IBAN: PK36HABB0000001234567890\n"
            ).encode("utf-8"),
        ),
        (
            "nadra_cnic_copy.txt",
            (
                "NADRA National Identity Card\n"
                "Identity Number: 42101-1234567-1\n"
                "Date of Expiry: 2032-05-10\n"
            ).encode("utf-8"),
        ),
        (
            "ali_khan_cv.txt",
            (
                "Curriculum Vitae — Ali Khan\n"
                "Work Experience: Senior Python Developer\n"
                "Professional Summary: Built desktop and backend systems.\n"
                "Technical Skills: Python, SQL, PySide6, Streamlit.\n"
                "References available on request.\n"
            ).encode("utf-8"),
        ),
        (
            "cbc_lab_report.txt",
            (
                "Pathology Lab Report\n"
                "Patient Name: Test Patient\n"
                "Hemoglobin: 14.1 g/dL\n"
                "Reference Range: 13.0 - 17.0\n"
                "Specimen: Whole Blood\n"
            ).encode("utf-8"),
        ),
        (
            "team_lunch_note.txt",
            (
                "Quick reminder about Friday dinner meetup at 8pm.\n"
                "Bring ideas for next quarter outing.\n"
            ).encode("utf-8"),
        ),
    ]


def _classify_uploaded_entries(entries: list[tuple[str, bytes]]) -> tuple[list[WebDocItem], str]:
    registry = ExtractorRegistry()
    policy = CloudPolicy(
        cloud_enabled=bool(st.session_state["cloud_enabled"]),
        consent_at=(
            datetime.now(timezone.utc).isoformat() if st.session_state["cloud_consent"] else None
        ),
        local_only_categories=frozenset(st.session_state["local_only_cats"]),
    )
    groq_key = st.session_state["groq_session_key"].strip()
    groq_client = (
        _SessionGroqClient(groq_key, st.session_state["groq_model"])
        if (policy.cloud_enabled and policy.consent_at and groq_key)
        else None
    )
    classifier = DocumentClassifier(groq_client=groq_client)

    docs: list[WebDocItem] = []
    unsupported_counts: Counter[str] = Counter()
    any_unreachable = False

    with tempfile.TemporaryDirectory(prefix="clutterai_web_") as tmp_str:
        tmp_dir = Path(tmp_str)
        for idx, (raw_name, content) in enumerate(entries, start=1):
            safe_name = sanitize_filename(Path(raw_name).name)
            ext = Path(safe_name).suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                unsupported_counts[ext or "(none)"] += 1
                continue

            tmp_file = tmp_dir / f"{idx}_{safe_name}"
            tmp_file.write_bytes(content)

            extractor = registry.get_extractor(ext)
            if extractor is None:
                unsupported_counts[ext or "(none)"] += 1
                continue

            ex_res: ExtractionResult = extractor.extract(str(tmp_file))
            meta = ScannedFile(
                path=str(tmp_file),
                filename=safe_name,
                extension=ext,
                size_bytes=len(content),
                modified_at=datetime.now(timezone.utc),
                mime_type=None,
            )
            cls, audit_ev, unreachable = classifier.classify_with_audit(
                meta,
                ex_res,
                policy=policy,
                groq_model=st.session_state["groq_model"],
            )
            if unreachable:
                any_unreachable = True
            if audit_ev is not None:
                st.session_state["cloud_audit"].insert(
                    0,
                    {
                        "filename": safe_name,
                        "sent_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
                        "excerpt_chars": audit_ev.excerpt_chars,
                        "model": audit_ev.model,
                        "excerpt_hash": audit_ev.excerpt_hash[:16] + "…",
                    },
                )

            preview = (ex_res.text or "").strip()[:360] if ex_res.success else ""
            docs.append(
                WebDocItem(
                    id=idx,
                    filename=safe_name,
                    extension=ext,
                    size_bytes=len(content),
                    data=content,
                    category=cls.category,
                    subcategory=cls.subcategory,
                    document_type=cls.document_type,
                    suggested_filename=cls.suggested_filename,
                    confidence=cls.confidence,
                    source=cls.source,
                    reason=cls.reason,
                    sensitive=cls.sensitive,
                    extraction_ok=ex_res.success,
                    extraction_error=ex_res.error_code,
                    used_ocr=ex_res.used_ocr,
                    excerpt_preview=preview,
                )
            )

    st.session_state["cloud_notice"] = (
        "Can't reach Groq. Continuing on this PC only." if any_unreachable else ""
    )

    note = ""
    if unsupported_counts:
        total_u = sum(unsupported_counts.values())
        noun = "file" if total_u == 1 else "files"
        top = ", ".join(f"{e} {c}" for e, c in unsupported_counts.most_common(3))
        note = f"{total_u} unsupported {noun} skipped ({top})"
    return docs, note


def _build_plan_rows(docs: list[WebDocItem]) -> list[dict[str, Any]]:
    virtual_root = Path("C:/__clutterai_virtual__")
    resolver = ConflictResolver()
    taken: set[str] = set()
    rows: list[dict[str, Any]] = []
    for doc in sorted(docs, key=lambda d: d.filename.lower()):
        dest = build_destination(virtual_root, doc.category, doc.subcategory, doc.suggested_filename)
        is_nr = is_needs_review_category(doc.category, doc.subcategory)
        final_dest = resolver.resolve(dest, taken)
        rel_dest = final_dest.relative_to(virtual_root).as_posix()
        rows.append(
            {
                "doc": doc,
                "action": "needs_review" if is_nr else "move",
                "dest_rel": rel_dest,
                "renamed": final_dest.name != dest.name,
            }
        )
    return rows


def _build_zip_bytes(plan_rows: list[dict[str, Any]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for row in plan_rows:
            doc: WebDocItem = row["doc"]
            if row["action"] == "move":
                zf.writestr(row["dest_rel"], doc.data)
            else:
                zf.writestr(f"_Unchanged_Needs_Review/{doc.filename}", doc.data)
    return buf.getvalue()


def _render_top_bar(t: dict[str, str]) -> None:
    cols = st.columns([2.2, 0.75, 0.85, 0.72, 0.78, 0.85, 0.90])
    with cols[0]:
        st.markdown(
            f'<div class="clutter-brand">{_brand_svg(t)}<span>ClutterAI</span>'
            f'<span class="clutter-pill" style="font-size:0.7rem;padding:2px 8px;">Web Demo</span></div>',
            unsafe_allow_html=True,
        )
    has_docs = bool(st.session_state["docs"])
    for idx, stage in enumerate(STAGES):
        with cols[idx + 1]:
            disabled = stage in {"Review", "Plan", "Apply"} and not has_docs
            btn_type = "primary" if st.session_state["stage"] == stage else "secondary"
            if st.button(stage, key=f"nav_{stage}", disabled=disabled, type=btn_type, use_container_width=True):
                st.session_state["stage"] = stage
                st.rerun()
    st.markdown(f'<hr style="border:none;border-top:1px solid {t["line"]};margin:4px 0 18px 0;"/>', unsafe_allow_html=True)


def _render_scan_screen(t: dict[str, str]) -> None:
    st.markdown('<h1 class="clutter-display">Pick documents to tidy.</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="clutter-soft">ClutterAI reads your files in memory and builds an organized ZIP. '
        'Nothing is stored on the server.</p>',
        unsafe_allow_html=True,
    )

    col_left, col_right = st.columns([1.8, 1.0], gap="large")
    with col_left:
        st.markdown(
            f'<div class="clutter-card" style="border-style:dashed;border-width:1.5px;text-align:center;padding:26px 20px;">'
            f'<div style="font-weight:600;font-size:1.05rem;">Upload documents to classify</div>'
            f'<div class="clutter-soft" style="margin-top:4px;">PDF, Word, Excel, PowerPoint, TXT, CSV and document images</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        uploaded = st.file_uploader(
            "Choose files",
            accept_multiple_files=True,
            label_visibility="collapsed",
            key="uploader",
        )
        b1, b2, _sp = st.columns([1.1, 1.15, 1.0])
        with b1:
            if st.button("Scan & read files", type="primary", disabled=not uploaded, use_container_width=True):
                entries = [(f.name, f.getvalue()) for f in uploaded]
                with st.spinner("Reading and classifying in memory…"):
                    docs, note = _classify_uploaded_entries(entries)
                st.session_state["docs"] = docs
                st.session_state["unsupported_note"] = note
                st.session_state["zip_ready_bytes"] = None
                st.session_state["stage"] = "Review" if docs else "Scan"
                st.rerun()
        with b2:
            if st.button("Load sample pack (6 files)", use_container_width=True):
                with st.spinner("Loading sample documents…"):
                    docs, note = _classify_uploaded_entries(_sample_pack())
                st.session_state["docs"] = docs
                st.session_state["unsupported_note"] = note
                st.session_state["zip_ready_bytes"] = None
                st.session_state["stage"] = "Review"
                st.rerun()

        if st.session_state["unsupported_note"]:
            st.info(st.session_state["unsupported_note"])

        st.markdown(
            '<div style="margin-top:14px;">'
            '<span class="clutter-pill">In-memory only</span>'
            '<span class="clutter-pill">Zero overwrites</span>'
            '<span class="clutter-pill">Safe ZIP export</span>'
            '</div>',
            unsafe_allow_html=True,
        )

    with col_right:
        hist = st.session_state["history"]
        st.markdown('<div class="clutter-card">', unsafe_allow_html=True)
        st.markdown("**Desktop app vs Web demo**")
        st.markdown(
            '<div class="clutter-soft" style="margin-top:6px;">'
            'Browsers cannot move files inside your Windows folders directly. '
            'This web demo runs the exact same ClutterAI classifier and lets you '
            'download an organized <code>ClutterAI_Organized.zip</code>.'
            '</div>',
            unsafe_allow_html=True,
        )
        if hist:
            last = hist[0]
            st.markdown(
                f'<hr style="border:none;border-top:1px solid {t["line"]};margin:12px 0;"/>'
                f'<div style="font-weight:600;">Last run</div>'
                f'<div class="clutter-soft">{last["when"]} — {last["moved"]} ready in ZIP</div>',
                unsafe_allow_html=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)


def _render_review_screen(t: dict[str, str]) -> None:
    docs: list[WebDocItem] = st.session_state["docs"]
    if not docs:
        st.session_state["stage"] = "Scan"
        st.rerun()

    hdr_l, hdr_r = st.columns([2.2, 1.2])
    with hdr_l:
        st.markdown('<h1 class="clutter-display">Review classifications</h1>', unsafe_allow_html=True)
        if st.session_state["cloud_notice"]:
            st.warning(st.session_state["cloud_notice"])
        if st.session_state["unsupported_note"]:
            st.caption(st.session_state["unsupported_note"])
    with hdr_r:
        a1, a2 = st.columns(2)
        with a1:
            if st.button("Accept all confident", use_container_width=True):
                for d in docs:
                    if d.band == "confident":
                        d.is_reviewed = True
                st.rerun()
        with a2:
            if st.button("Build plan", type="primary", use_container_width=True):
                st.session_state["stage"] = "Plan"
                st.rerun()

    band_counts = Counter(d.band for d in docs)
    filter_choice = st.selectbox(
        "Filter",
        options=["all", "confident", "worth_a_look", "needs_review", "failed"],
        format_func=lambda k: {
            "all": f"All ({len(docs)})",
            "confident": f"Confident ({band_counts['confident']})",
            "worth_a_look": f"Worth a look ({band_counts['worth_a_look']})",
            "needs_review": f"Needs review ({band_counts['needs_review']})",
            "failed": f"Couldn't read ({band_counts['failed']})",
        }[k],
        label_visibility="collapsed",
    )

    visible = [d for d in docs if filter_choice == "all" or d.band == filter_choice]
    menu_pairs = [
        (cat, sub)
        for cat, subs in iter_menu_categories()
        for sub in subs
    ]

    for doc in visible:
        edge = "clutter-nr-edge" if doc.band in {"needs_review", "failed"} else ""
        src_lbl = (
            "Set by you"
            if doc.source == "manual"
            else ("Checked with Groq" if doc.source == "ai" else "Matched on this PC")
        )
        lock_html = '<span class="clutter-pill-ok">Stays on PC</span>' if doc.sensitive else ""
        st.markdown(
            f'<div class="clutter-card {edge}">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;">'
            f'<div style="font-weight:600;font-size:1rem;">{doc.filename}</div>'
            f'<div style="display:flex;align-items:center;gap:8px;">{lock_html}{_cat_badge(doc.category, doc.subcategory)}</div>'
            f'</div>'
            f'<div class="clutter-soft" style="margin-top:6px;">'
            f'<b>Looks like:</b> {format_category_label(doc.category)} &gt; {format_category_label(doc.subcategory)} &gt; {doc.document_type} '
            f'&nbsp;|&nbsp; <b>Confidence:</b> {doc.confidence:.0%} &nbsp;|&nbsp; {src_lbl}'
            f'</div>'
            f'<div class="clutter-soft" style="margin-top:4px;">Because: {doc.reason}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        c1, c2, c3 = st.columns([2.2, 0.8, 0.8])
        current_idx = next(
            (i for i, pair in enumerate(menu_pairs) if pair == (doc.category, doc.subcategory)),
            0,
        )
        with c1:
            chosen = st.selectbox(
                f"Category for {doc.filename}",
                options=menu_pairs,
                index=current_idx,
                format_func=lambda p: f"{format_category_label(p[0])} > {format_category_label(p[1])}",
                key=f"cat_{doc.id}",
                label_visibility="collapsed",
            )
            if chosen != (doc.category, doc.subcategory):
                doc.category, doc.subcategory = chosen
                doc.source = "manual"
                doc.reason = "Updated manually in Review."
                doc.is_reviewed = True
                st.rerun()
        with c2:
            if st.button("Accepted" if doc.is_reviewed else "Accept", key=f"acc_{doc.id}", use_container_width=True):
                doc.is_reviewed = True
                st.rerun()
        with c3:
            if doc.excerpt_preview:
                with st.popover("Preview", use_container_width=True):
                    st.code(doc.excerpt_preview, language=None)


def _render_plan_screen(t: dict[str, str]) -> None:
    docs: list[WebDocItem] = st.session_state["docs"]
    plan_rows = _build_plan_rows(docs)
    will_move = sum(1 for r in plan_rows if r["action"] == "move")
    needs_review = sum(1 for r in plan_rows if r["action"] == "needs_review")

    st.markdown('<h1 class="clutter-display">Organization plan</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="clutter-soft">Inspect where every file will go inside '
        f'<span class="clutter-mono">{OUTPUT_DIR_NAME}/</span> before downloading.</p>',
        unsafe_allow_html=True,
    )

    left, right = st.columns(2, gap="medium")
    with left:
        st.markdown('<div class="clutter-card"><b>Now</b>', unsafe_allow_html=True)
        for row in plan_rows:
            doc: WebDocItem = row["doc"]
            st.markdown(
                f'<div style="padding:6px 0;border-bottom:1px solid {t["line"]};" class="clutter-mono">'
                f'{doc.filename} <span class="clutter-soft">({doc.size_bytes:,} B)</span></div>',
                unsafe_allow_html=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in plan_rows:
            doc = row["doc"]
            key = "Needs_Review" if row["action"] == "needs_review" else doc.category
            grouped[key].append(row)

        st.markdown('<div class="clutter-card"><b>After</b>', unsafe_allow_html=True)
        for key, items in grouped.items():
            st.markdown(f'<div style="margin:8px 0 4px 0;">{_cat_badge(key)} <span class="clutter-soft">({len(items)})</span></div>', unsafe_allow_html=True)
            for row in items:
                badge = " (renamed)" if row["renamed"] else ""
                st.markdown(
                    f'<div style="padding:3px 0 3px 12px;">'
                    f'<span class="clutter-path-pill">{row["dest_rel"]}{badge}</span></div>',
                    unsafe_allow_html=True,
                )
        st.markdown("</div>", unsafe_allow_html=True)

    p1, p2, p3, p4, p5 = st.columns([0.8, 0.9, 1.0, 1.1, 1.2])
    with p1:
        st.markdown(f'<span class="clutter-pill">{len(plan_rows)} files</span>', unsafe_allow_html=True)
    with p2:
        st.markdown(f'<span class="clutter-pill">{will_move} will move</span>', unsafe_allow_html=True)
    with p3:
        st.markdown(f'<span class="clutter-pill">{needs_review} need review</span>', unsafe_allow_html=True)
    with p4:
        st.markdown('<span class="clutter-pill-ok">0 will be overwritten</span>', unsafe_allow_html=True)
    with p5:
        if st.button("Confirm & prepare ZIP", type="primary", use_container_width=True):
            zip_bytes = _build_zip_bytes(plan_rows)
            st.session_state["zip_ready_bytes"] = zip_bytes
            st.session_state["history"].insert(
                0,
                {
                    "when": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                    "total": len(plan_rows),
                    "moved": will_move,
                    "needs_review": needs_review,
                    "rows": [
                        {"from": r["doc"].filename, "to": r["dest_rel"], "action": r["action"]}
                        for r in plan_rows
                    ],
                },
            )
            st.session_state["stage"] = "Apply"
            st.rerun()


def _render_apply_screen(t: dict[str, str]) -> None:
    docs: list[WebDocItem] = st.session_state["docs"]
    plan_rows = _build_plan_rows(docs)
    will_move = sum(1 for r in plan_rows if r["action"] == "move")
    needs_review = sum(1 for r in plan_rows if r["action"] == "needs_review")
    zip_bytes = st.session_state["zip_ready_bytes"] or _build_zip_bytes(plan_rows)

    st.markdown('<h1 class="clutter-display">Package ready.</h1>', unsafe_allow_html=True)
    st.markdown(
        f'<p class="clutter-soft">{will_move} organized into folders, {needs_review} kept untouched in Needs Review.</p>',
        unsafe_allow_html=True,
    )

    k1, k2, k3 = st.columns(3, gap="medium")
    for col, num, lbl, dot in (
        (k1, will_move, "Organized in ZIP", t["ok"]),
        (k2, needs_review, "Left for review", t["marker"]),
        (k3, 0, "Overwritten", t["line"]),
    ):
        with col:
            st.markdown(
                f'<div class="clutter-kpi">'
                f'<div class="clutter-kpi-num">{num}</div>'
                f'<div class="clutter-kpi-lbl"><span class="clutter-dot" style="background:{dot};"></span>{lbl}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    st.markdown('<div class="clutter-card" style="margin-top:14px;"><b>Moved files</b>', unsafe_allow_html=True)
    for row in [r for r in plan_rows if r["action"] == "move"][:8]:
        st.markdown(
            f'<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid {t["line"]};">'
            f'<span style="font-weight:500;">{row["doc"].filename}</span>'
            f'<span class="clutter-path-pill">{row["dest_rel"]}</span></div>',
            unsafe_allow_html=True,
        )
    st.markdown("</div>", unsafe_allow_html=True)

    b1, b2, _sp = st.columns([1.3, 0.9, 1.5])
    with b1:
        st.download_button(
            label="Download ClutterAI_Organized.zip",
            data=zip_bytes,
            file_name=f"{OUTPUT_DIR_NAME}.zip",
            mime="application/zip",
            type="primary",
            use_container_width=True,
        )
    with b2:
        if st.button("Back to Scan", use_container_width=True):
            st.session_state["stage"] = "Scan"
            st.rerun()


def _render_history_screen(t: dict[str, str]) -> None:
    st.markdown('<h1 class="clutter-display">History</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="clutter-soft">Runs completed in this browser session and Groq excerpt metadata (never document text).</p>',
        unsafe_allow_html=True,
    )

    hist = st.session_state["history"]
    if not hist:
        st.markdown(
            '<div class="clutter-card" style="text-align:center;padding:34px;">'
            '<div style="font-weight:600;font-size:1.05rem;">No runs yet.</div>'
            '<div class="clutter-soft" style="margin-top:4px;">Prepare a ZIP package and it will appear here.</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    else:
        for run in hist:
            st.markdown(
                f'<div class="clutter-card">'
                f'<div style="font-weight:600;">{run["when"]} — {run["moved"]} organized, {run["needs_review"]} left for review</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.dataframe(run["rows"], use_container_width=True, hide_index=True)

    st.subheader("What was sent (Groq audit)")
    audits = st.session_state["cloud_audit"]
    if not audits:
        st.markdown('<div class="clutter-card"><span class="clutter-soft">Nothing has been sent yet.</span></div>', unsafe_allow_html=True)
    else:
        st.dataframe(audits, use_container_width=True, hide_index=True)


def _render_settings_screen(t: dict[str, str]) -> None:
    st.markdown('<h1 class="clutter-display">Settings</h1>', unsafe_allow_html=True)
    st.markdown('<p class="clutter-soft">Tune appearance and optional session-only Groq checking.</p>', unsafe_allow_html=True)

    st.markdown('<div class="clutter-card"><b>Appearance</b></div>', unsafe_allow_html=True)
    choice = st.radio(
        "Theme",
        options=["Daylight", "Night desk"],
        index=0 if st.session_state["theme"] == "Daylight" else 1,
        horizontal=True,
    )
    if choice != st.session_state["theme"]:
        st.session_state["theme"] = choice
        st.rerun()

    st.markdown('<div class="clutter-card" style="margin-top:12px;"><b>Privacy and cloud</b><br/>'
                '<span class="clutter-soft">Off by default. Browser demo stores API keys in session memory only — never written to disk.</span></div>',
                unsafe_allow_html=True)
    cloud_on = st.toggle(
        "Check uncertain documents with Groq",
        value=bool(st.session_state["cloud_enabled"]),
    )
    if cloud_on:
        consent = st.checkbox(
            "I understand: only masked excerpts (up to 2,000 chars) of uncertain, non-sensitive documents are sent.",
            value=bool(st.session_state["cloud_consent"]),
        )
        st.session_state["cloud_consent"] = consent
    st.session_state["cloud_enabled"] = cloud_on

    st.session_state["local_only_cats"] = st.multiselect(
        "Keep strictly local (never sent to Groq)",
        options=list(DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES),
        default=st.session_state["local_only_cats"],
    )
    key_val = st.text_input(
        "Groq API key (session only)",
        value=st.session_state["groq_session_key"],
        type="password",
        placeholder="Enter your Groq API key for this session",
    )
    st.session_state["groq_session_key"] = key_val
    st.session_state["groq_model"] = st.text_input("Groq model", value=st.session_state["groq_model"])

    st.caption(f"ClutterAI v{__version__} Web Demo — Desktop app remains the primary full-featured local tool.")


def _render_mode_strip() -> None:
    docs = st.session_state["docs"]
    cloud_lbl = (
        "Cloud: on, sensitive files excluded"
        if (st.session_state["cloud_enabled"] and st.session_state["cloud_consent"])
        else "Cloud: off"
    )
    done = st.session_state["stage"] == "Apply" and st.session_state["zip_ready_bytes"] is not None
    cls_name = "clutter-mode-strip done" if done else "clutter-mode-strip"
    msg = (
        "Done. Organized ZIP is ready to download."
        if done
        else "Read-only demo. Files stay in memory and are never saved on the server."
    )
    count_txt = f"{len(docs):,} files" if docs else ""
    st.markdown(
        f'<div class="{cls_name}">'
        f'<span>{msg}</span>'
        f'<span>{cloud_lbl} &nbsp;&nbsp; {count_txt}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(
        page_title="ClutterAI — Local-first Document Organizer",
        page_icon="📁",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    _init_state()
    t = _tokens()
    _inject_css(t)
    _render_top_bar(t)

    stage = st.session_state["stage"]
    if stage == "Scan":
        _render_scan_screen(t)
    elif stage == "Review":
        _render_review_screen(t)
    elif stage == "Plan":
        _render_plan_screen(t)
    elif stage == "Apply":
        _render_apply_screen(t)
    elif stage == "History":
        _render_history_screen(t)
    elif stage == "Settings":
        _render_settings_screen(t)

    _render_mode_strip()


if __name__ == "__main__":
    main()
