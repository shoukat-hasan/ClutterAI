"""Data-driven classification rule definitions across all 9 categories (25+ document types)."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.categories import is_valid_category

WEIGHT_STRONG = 0.60
WEIGHT_MEDIUM = 0.30
WEIGHT_WEAK = 0.12
WEIGHT_FILENAME = 0.25


@dataclass(frozen=True)
class SignalSpec:
    """One weighted keyword/phrase signal for a document rule."""

    name: str
    phrase: str
    weight: float
    is_filename: bool = False


@dataclass(frozen=True)
class DocumentRule:
    """Rule definition mapping a controlled (category, subcategory, document_type) to signals."""

    category: str
    subcategory: str
    document_type: str
    signals: tuple[SignalSpec, ...]


def _s(phrase: str, weight: float, name: str | None = None, *, is_filename: bool = False) -> SignalSpec:
    return SignalSpec(
        name=name or phrase,
        phrase=phrase,
        weight=weight,
        is_filename=is_filename,
    )


DOCUMENT_RULES: tuple[DocumentRule, ...] = (
    # ---------------- FINANCE ----------------
    DocumentRule(
        category="Finance",
        subcategory="Bills",
        document_type="Electricity bill",
        signals=(
            _s("consumer number", WEIGHT_STRONG),
            _s("units consumed", WEIGHT_STRONG),
            _s("meter reading", WEIGHT_MEDIUM),
            _s("k-electric", WEIGHT_MEDIUM),
            _s("lesco", WEIGHT_MEDIUM),
            _s("iesco", WEIGHT_MEDIUM),
            _s("kilowatt", WEIGHT_WEAK),
            _s("due date", WEIGHT_WEAK),
            _s("electricity", WEIGHT_FILENAME, "filename: electricity", is_filename=True),
            _s("electric", WEIGHT_FILENAME, "filename: electric", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Bills",
        document_type="Gas bill",
        signals=(
            _s("ssgc", WEIGHT_STRONG),
            _s("sngpl", WEIGHT_STRONG),
            _s("gas charges", WEIGHT_STRONG),
            _s("mmbtu", WEIGHT_MEDIUM),
            _s("meter rent", WEIGHT_MEDIUM),
            _s("gas bill", WEIGHT_MEDIUM),
            _s("due date", WEIGHT_WEAK),
            _s("gas", WEIGHT_FILENAME, "filename: gas", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Bills",
        document_type="Water bill",
        signals=(
            _s("kwsc", WEIGHT_STRONG),
            _s("water and sewerage", WEIGHT_STRONG),
            _s("water charges", WEIGHT_STRONG),
            _s("sewerage", WEIGHT_MEDIUM),
            _s("gallons", WEIGHT_WEAK),
            _s("water", WEIGHT_FILENAME, "filename: water", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Bills",
        document_type="Internet bill",
        signals=(
            _s("ptcl", WEIGHT_STRONG),
            _s("stormfiber", WEIGHT_STRONG),
            _s("nayatel", WEIGHT_STRONG),
            _s("broadband", WEIGHT_MEDIUM),
            _s("fiber internet", WEIGHT_MEDIUM),
            _s("mbps", WEIGHT_WEAK),
            _s("internet", WEIGHT_FILENAME, "filename: internet", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Bills",
        document_type="Mobile bill",
        signals=(
            _s("jazz", WEIGHT_MEDIUM),
            _s("zong", WEIGHT_MEDIUM),
            _s("telenor", WEIGHT_MEDIUM),
            _s("ufone", WEIGHT_MEDIUM),
            _s("postpaid bill", WEIGHT_STRONG),
            _s("mobile charges", WEIGHT_STRONG),
            _s("sim number", WEIGHT_WEAK),
            _s("mobile", WEIGHT_FILENAME, "filename: mobile", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Bank_Statements",
        document_type="Bank statement",
        signals=(
            _s("statement of account", WEIGHT_STRONG),
            _s("opening balance", WEIGHT_STRONG),
            _s("closing balance", WEIGHT_MEDIUM),
            _s("hbl", WEIGHT_MEDIUM),
            _s("ubl", WEIGHT_MEDIUM),
            _s("mcb", WEIGHT_MEDIUM),
            _s("meezan", WEIGHT_MEDIUM),
            _s("allied bank", WEIGHT_MEDIUM),
            _s("alfalah", WEIGHT_MEDIUM),
            _s("faysal bank", WEIGHT_MEDIUM),
            _s("standard chartered", WEIGHT_MEDIUM),
            _s("iban", WEIGHT_WEAK),
            _s("statement", WEIGHT_FILENAME, "filename: statement", is_filename=True),
            _s("bank", WEIGHT_FILENAME, "filename: bank", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Invoices",
        document_type="Sales tax invoice",
        signals=(
            _s("sales tax invoice", WEIGHT_STRONG),
            _s("invoice number", WEIGHT_STRONG),
            _s("strn", WEIGHT_MEDIUM),
            _s("subtotal", WEIGHT_MEDIUM),
            _s("billing address", WEIGHT_WEAK),
            _s("tax rate", WEIGHT_WEAK),
            _s("invoice", WEIGHT_FILENAME, "filename: invoice", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Tax_Documents",
        document_type="Tax document",
        signals=(
            _s("fbr", WEIGHT_STRONG),
            _s("income tax return", WEIGHT_STRONG),
            _s("ntn", WEIGHT_MEDIUM),
            _s("withholding", WEIGHT_MEDIUM),
            _s("challan", WEIGHT_MEDIUM),
            _s("taxable income", WEIGHT_MEDIUM),
            _s("tax year", WEIGHT_WEAK),
            _s("tax", WEIGHT_FILENAME, "filename: tax", is_filename=True),
            _s("fbr", WEIGHT_FILENAME, "filename: fbr", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Finance",
        subcategory="Receipts",
        document_type="Payment receipt",
        signals=(
            _s("payment receipt", WEIGHT_STRONG),
            _s("paid in full", WEIGHT_STRONG),
            _s("amount received", WEIGHT_MEDIUM),
            _s("transaction reference", WEIGHT_MEDIUM),
            _s("cashier", WEIGHT_WEAK),
            _s("receipt", WEIGHT_FILENAME, "filename: receipt", is_filename=True),
        ),
    ),
    # ---------------- PERSONAL ----------------
    DocumentRule(
        category="Personal",
        subcategory="Identity_Documents",
        document_type="CNIC / Identity document",
        signals=(
            _s("nadra", WEIGHT_STRONG),
            _s("national identity card", WEIGHT_STRONG),
            _s("cnic", WEIGHT_MEDIUM),
            _s("identity number", WEIGHT_MEDIUM),
            _s("date of expiry", WEIGHT_WEAK),
            _s("cnic", WEIGHT_FILENAME, "filename: cnic", is_filename=True),
            _s("nadra", WEIGHT_FILENAME, "filename: nadra", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Personal",
        subcategory="Identity_Documents",
        document_type="Passport document",
        signals=(
            _s("passport number", WEIGHT_STRONG),
            _s("machine readable passport", WEIGHT_STRONG),
            _s("passport", WEIGHT_MEDIUM),
            _s("issuing authority", WEIGHT_MEDIUM),
            _s("nationality", WEIGHT_WEAK),
            _s("passport", WEIGHT_FILENAME, "filename: passport", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Personal",
        subcategory="Family",
        document_type="Family record",
        signals=(
            _s("family registration certificate", WEIGHT_STRONG),
            _s("birth certificate", WEIGHT_STRONG),
            _s("nikahnama", WEIGHT_STRONG),
            _s("marital status", WEIGHT_MEDIUM),
            _s("guardian", WEIGHT_WEAK),
            _s("certificate", WEIGHT_FILENAME, "filename: certificate", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Personal",
        subcategory="Correspondence",
        document_type="Personal letter",
        signals=(
            _s("yours sincerely", WEIGHT_MEDIUM),
            _s("personal correspondence", WEIGHT_STRONG),
            _s("dear friend", WEIGHT_MEDIUM),
            _s("warm regards", WEIGHT_WEAK),
            _s("letter", WEIGHT_FILENAME, "filename: letter", is_filename=True),
        ),
    ),
    # ---------------- EDUCATION ----------------
    DocumentRule(
        category="Education",
        subcategory="Transcripts",
        document_type="Academic transcript",
        signals=(
            _s("academic transcript", WEIGHT_STRONG),
            _s("hec", WEIGHT_MEDIUM),
            _s("cgpa", WEIGHT_STRONG),
            _s("credit hours", WEIGHT_MEDIUM),
            _s("semester", WEIGHT_MEDIUM),
            _s("grade point", WEIGHT_WEAK),
            _s("transcript", WEIGHT_FILENAME, "filename: transcript", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Education",
        subcategory="Certificates",
        document_type="Degree certificate",
        signals=(
            _s("bachelor of science", WEIGHT_STRONG),
            _s("master of science", WEIGHT_STRONG),
            _s("conferred the degree", WEIGHT_STRONG),
            _s("university", WEIGHT_MEDIUM),
            _s("graduation", WEIGHT_MEDIUM),
            _s("diploma", WEIGHT_MEDIUM),
            _s("degree", WEIGHT_FILENAME, "filename: degree", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Education",
        subcategory="Assignments",
        document_type="Course assignment",
        signals=(
            _s("assignment submission", WEIGHT_STRONG),
            _s("course code", WEIGHT_MEDIUM),
            _s("roll number", WEIGHT_MEDIUM),
            _s("instructor", WEIGHT_WEAK),
            _s("rubric", WEIGHT_WEAK),
            _s("assignment", WEIGHT_FILENAME, "filename: assignment", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Education",
        subcategory="Notes",
        document_type="Lecture notes",
        signals=(
            _s("lecture notes", WEIGHT_STRONG),
            _s("syllabus", WEIGHT_MEDIUM),
            _s("learning objectives", WEIGHT_MEDIUM),
            _s("chapter summary", WEIGHT_MEDIUM),
            _s("notes", WEIGHT_FILENAME, "filename: notes", is_filename=True),
        ),
    ),
    # ---------------- WORK ----------------
    DocumentRule(
        category="Personal",
        subcategory="CV",
        document_type="CV / Resume",
        signals=(
            _s("curriculum vitae", WEIGHT_STRONG),
            _s("work experience", WEIGHT_STRONG),
            _s("professional summary", WEIGHT_MEDIUM),
            _s("technical skills", WEIGHT_MEDIUM),
            _s("references available", WEIGHT_WEAK),
            _s("resume", WEIGHT_FILENAME, "filename: resume", is_filename=True),
            _s("cv", WEIGHT_FILENAME, "filename: cv", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Work",
        subcategory="Reports",
        document_type="Status report",
        signals=(
            _s("executive summary", WEIGHT_STRONG),
            _s("quarterly report", WEIGHT_STRONG),
            _s("key performance", WEIGHT_MEDIUM),
            _s("milestone", WEIGHT_WEAK),
            _s("report", WEIGHT_FILENAME, "filename: report", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Work",
        subcategory="Contracts",
        document_type="Employment contract",
        signals=(
            _s("employment agreement", WEIGHT_STRONG),
            _s("offer of employment", WEIGHT_STRONG),
            _s("probation period", WEIGHT_MEDIUM),
            _s("monthly salary", WEIGHT_MEDIUM),
            _s("notice period", WEIGHT_WEAK),
            _s("offer", WEIGHT_FILENAME, "filename: offer", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Work",
        subcategory="Meeting_Notes",
        document_type="Meeting minutes",
        signals=(
            _s("minutes of meeting", WEIGHT_STRONG),
            _s("action items", WEIGHT_STRONG),
            _s("attendees", WEIGHT_MEDIUM),
            _s("agenda", WEIGHT_WEAK),
            _s("minutes", WEIGHT_FILENAME, "filename: minutes", is_filename=True),
        ),
    ),
    # ---------------- LEGAL ----------------
    DocumentRule(
        category="Legal",
        subcategory="Agreements",
        document_type="Contract / NDA",
        signals=(
            _s("hereinafter", WEIGHT_STRONG),
            _s("non-disclosure agreement", WEIGHT_STRONG),
            _s("nda", WEIGHT_MEDIUM),
            _s("governing law", WEIGHT_MEDIUM),
            _s("witnesseth", WEIGHT_MEDIUM),
            _s("indemnify", WEIGHT_WEAK),
            _s("agreement", WEIGHT_FILENAME, "filename: agreement", is_filename=True),
            _s("nda", WEIGHT_FILENAME, "filename: nda", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Legal",
        subcategory="Notices",
        document_type="Legal notice",
        signals=(
            _s("legal notice", WEIGHT_STRONG),
            _s("affidavit", WEIGHT_STRONG),
            _s("solemnly affirm", WEIGHT_MEDIUM),
            _s("advocate", WEIGHT_MEDIUM),
            _s("notary", WEIGHT_WEAK),
            _s("notice", WEIGHT_FILENAME, "filename: notice", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Legal",
        subcategory="Policies",
        document_type="Policy document",
        signals=(
            _s("privacy policy", WEIGHT_STRONG),
            _s("terms and conditions", WEIGHT_STRONG),
            _s("data retention", WEIGHT_MEDIUM),
            _s("compliance", WEIGHT_WEAK),
            _s("policy", WEIGHT_FILENAME, "filename: policy", is_filename=True),
        ),
    ),
    # ---------------- HEALTH ----------------
    DocumentRule(
        category="Health",
        subcategory="Lab_Reports",
        document_type="Lab report",
        signals=(
            _s("lab report", WEIGHT_STRONG),
            _s("patient name", WEIGHT_MEDIUM),
            _s("reference range", WEIGHT_STRONG),
            _s("hemoglobin", WEIGHT_MEDIUM),
            _s("pathology", WEIGHT_MEDIUM),
            _s("specimen", WEIGHT_WEAK),
            _s("lab", WEIGHT_FILENAME, "filename: lab", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Health",
        subcategory="Prescriptions",
        document_type="Medical prescription",
        signals=(
            _s("prescription", WEIGHT_STRONG),
            _s("patient name", WEIGHT_MEDIUM),
            _s("dosage", WEIGHT_MEDIUM),
            _s("physician", WEIGHT_MEDIUM),
            _s("tablet", WEIGHT_WEAK),
            _s("prescription", WEIGHT_FILENAME, "filename: prescription", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Health",
        subcategory="Insurance",
        document_type="Health insurance",
        signals=(
            _s("health insurance", WEIGHT_STRONG),
            _s("claim number", WEIGHT_STRONG),
            _s("policyholder", WEIGHT_MEDIUM),
            _s("deductible", WEIGHT_MEDIUM),
            _s("insurance", WEIGHT_FILENAME, "filename: insurance", is_filename=True),
        ),
    ),
    # ---------------- TRAVEL ----------------
    DocumentRule(
        category="Travel",
        subcategory="Tickets",
        document_type="Boarding pass / E-ticket",
        signals=(
            _s("boarding pass", WEIGHT_STRONG),
            _s("e-ticket", WEIGHT_STRONG),
            _s("pnr", WEIGHT_MEDIUM),
            _s("flight number", WEIGHT_MEDIUM),
            _s("departure gate", WEIGHT_WEAK),
            _s("ticket", WEIGHT_FILENAME, "filename: ticket", is_filename=True),
            _s("boarding", WEIGHT_FILENAME, "filename: boarding", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Travel",
        subcategory="Bookings",
        document_type="Travel booking",
        signals=(
            _s("booking reference", WEIGHT_STRONG),
            _s("hotel reservation", WEIGHT_STRONG),
            _s("check-in", WEIGHT_MEDIUM),
            _s("check-out", WEIGHT_MEDIUM),
            _s("itinerary", WEIGHT_MEDIUM),
            _s("booking", WEIGHT_FILENAME, "filename: booking", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Travel",
        subcategory="Visas",
        document_type="Visa document",
        signals=(
            _s("visa application", WEIGHT_STRONG),
            _s("embassy", WEIGHT_MEDIUM),
            _s("consulate", WEIGHT_MEDIUM),
            _s("entry permit", WEIGHT_STRONG),
            _s("visa", WEIGHT_FILENAME, "filename: visa", is_filename=True),
        ),
    ),
    # ---------------- BUSINESS ----------------
    DocumentRule(
        category="Business",
        subcategory="Proposals",
        document_type="Quotation / Proposal",
        signals=(
            _s("business proposal", WEIGHT_STRONG),
            _s("quotation", WEIGHT_STRONG),
            _s("scope of work", WEIGHT_MEDIUM),
            _s("valid until", WEIGHT_WEAK),
            _s("quotation", WEIGHT_FILENAME, "filename: quotation", is_filename=True),
            _s("proposal", WEIGHT_FILENAME, "filename: proposal", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Business",
        subcategory="Purchase_Documents",
        document_type="Purchase order / Delivery challan",
        signals=(
            _s("purchase order", WEIGHT_STRONG),
            _s("delivery challan", WEIGHT_STRONG),
            _s("po number", WEIGHT_MEDIUM),
            _s("dispatched", WEIGHT_WEAK),
            _s("vendor code", WEIGHT_WEAK),
            _s("challan", WEIGHT_FILENAME, "filename: challan", is_filename=True),
        ),
    ),
    DocumentRule(
        category="Business",
        subcategory="Client_Docs",
        document_type="Client statement of work",
        signals=(
            _s("statement of work", WEIGHT_STRONG),
            _s("client deliverables", WEIGHT_STRONG),
            _s("stakeholders", WEIGHT_MEDIUM),
            _s("acceptance criteria", WEIGHT_WEAK),
            _s("sow", WEIGHT_FILENAME, "filename: sow", is_filename=True),
        ),
    ),
)

for _rule in DOCUMENT_RULES:
    if not is_valid_category(_rule.category, _rule.subcategory):
        raise RuntimeError(
            f"Invalid CATEGORY_TREE entry in rule: {_rule.category}/{_rule.subcategory}"
        )
