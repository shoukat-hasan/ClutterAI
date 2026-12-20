"""Unit tests for filename sanitizer, sensitive detector, rule engine (40+ texts), and classifier."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.core.classifier import DocumentClassifier
from app.core.filename import sanitize_filename
from app.core.rule_engine import RuleEngine
from app.core.sensitive_detector import SensitiveDetector
from app.domain.models import ExtractionResult, ScannedFile


@pytest.mark.parametrize(
    "raw_name,expected_check",
    [
        ("CON.pdf", lambda r: r == "_CON.pdf"),
        ("prn.TXT", lambda r: r == "_prn.txt"),
        ("LPT1.docx", lambda r: r == "_LPT1.docx"),
        ("report. . .", lambda r: not r.endswith((".", " ")) and r.startswith("report")),
        ('bad<>:"/\\|?*name.PDF', lambda r: all(c not in r for c in '<>:"/\\|?*') and r.endswith(".pdf")),
        ("a" * 300 + ".pdf", lambda r: len(r) <= 255 and r.endswith(".pdf")),
    ],
)
def test_sanitize_filename_cases(raw_name: str, expected_check) -> None:
    cleaned = sanitize_filename(raw_name)
    assert expected_check(cleaned), f"Unexpected sanitized name: {cleaned!r}"


def test_sensitive_detector_positives_negatives_and_no_leaks() -> None:
    detector = SensitiveDetector()

    # 1. Dashed CNIC always flagged
    cnic_val = "42101-1234567-9"
    res = detector.scan(f"Applicant ID: {cnic_val} verified.")
    assert "cnic" in res.types
    assert res.count >= 1
    assert cnic_val not in str(res)

    # 2. Undashed 13 digits WITH context flagged
    undashed = "4210112345679"
    res_ctx = detector.scan(f"Customer CNIC number is {undashed} on file.")
    assert "cnic" in res_ctx.types
    assert undashed not in str(res_ctx)

    # 3. Random 13 digits WITHOUT context NOT flagged
    res_no_ctx = detector.scan("Reference batch timestamp 1700000000123 processed today.")
    assert res_no_ctx.count == 0
    assert res_no_ctx.types == ()

    # 4. Pakistani IBAN with spaces flagged
    iban_val = "PK36 MEZN 0002 1101 0102 3456"
    res_iban = detector.scan(f"Remit funds to IBAN {iban_val} immediately.")
    assert "iban" in res_iban.types
    assert "PK36" not in str(res_iban) and "3456" not in str(res_iban)

    # 5. Account / card 10-20 digits with context flagged
    acct_val = "00123456789012"
    res_acct = detector.scan(f"Debit from account {acct_val} completed.")
    assert "account_or_card" in res_acct.types
    assert acct_val not in str(res_acct)

    # 6. Passport keyword flagged
    res_pass = detector.scan("Attached scan of passport number AB1234567.")
    assert "passport" in res_pass.types


# 42 synthetic texts covering all 9 categories, Pakistani samples, one-keyword (<0.70),
# ambiguous penalty, and unknown -> Needs Review.
_RULE_TEST_CASES: list[tuple[str, str, str, str]] = [
    # Finance (11)
    ("K-Electric bill consumer number 4001293 units consumed 350 meter reading 18200 due date 15", "ke_electricity.pdf", "Finance", "confident"),
    ("LESCO electricity billing statement consumer number 99123 units consumed 420", "bill_dec.pdf", "Finance", "worth_a_look"),
    ("SSGC gas charges MMBTU 2.4 meter rent 40 due date 20", "ssgc_gas.pdf", "Finance", "confident"),
    ("SNGPL gas bill gas charges 3200 MMBTU 1.8 meter rent 50", "gas.pdf", "Finance", "confident"),
    ("KWSC water and sewerage charges water charges 950 gallons 4000", "water_bill.pdf", "Finance", "confident"),
    ("PTCL broadband internet fiber internet 50 Mbps charges", "ptcl_internet.pdf", "Finance", "worth_a_look"),
    ("StormFiber fiber internet broadband invoice 100 Mbps", "stormfiber_internet.pdf", "Finance", "worth_a_look"),
    ("Jazz postpaid bill mobile charges 1800 sim number 0300", "jazz_mobile.pdf", "Finance", "confident"),
    ("HBL statement of account opening balance 50000 closing balance 75000 IBAN PK12", "hbl_bank_statement.pdf", "Finance", "confident"),
    ("Meezan statement of account opening balance 120000 closing balance 140000", "statement.pdf", "Finance", "confident"),
    ("Sales tax invoice invoice number INV-99 STRN 123456 subtotal 40000 billing address", "sales_invoice.pdf", "Finance", "confident"),
    ("FBR income tax return NTN 4455667 withholding challan tax year 2026", "fbr_tax_return.pdf", "Finance", "confident"),
    ("Payment receipt paid in full amount received 15000 transaction reference TX99", "payment_receipt.pdf", "Finance", "confident"),
    # Personal (5)
    ("NADRA National Identity Card CNIC identity number date of expiry", "nadra_cnic.pdf", "Personal", "confident"),
    ("Machine readable passport passport number issuing authority nationality", "my_passport.pdf", "Personal", "confident"),
    ("Family Registration Certificate birth certificate marital status", "frc_certificate.pdf", "Personal", "confident"),
    ("Nikahnama marriage registration certificate marital status guardian", "nikahnama_certificate.pdf", "Personal", "worth_a_look"),
    ("Personal correspondence dear friend yours sincerely warm regards", "personal_letter.docx", "Personal", "worth_a_look"),
    # Education (5)
    ("HEC academic transcript CGPA 3.85 credit hours 132 semester Fall", "hec_transcript.pdf", "Education", "confident"),
    ("Conferred the degree Bachelor of Science university graduation diploma", "bs_degree.pdf", "Education", "confident"),
    ("Master of Science conferred the degree university graduation", "ms_degree.pdf", "Education", "confident"),
    ("Assignment submission course code CS-401 roll number 22L-1234 instructor", "cs_assignment.docx", "Education", "worth_a_look"),
    ("Lecture notes syllabus learning objectives chapter summary", "week1_notes.pdf", "Education", "worth_a_look"),
    # Work / Personal CV
    ("Curriculum vitae work experience professional summary technical skills references available", "ali_resume.pdf", "Personal", "confident"),
    ("Quarterly report executive summary key performance milestone", "q4_report.pdf", "Work", "confident"),
    ("Employment agreement offer of employment probation period monthly salary", "job_offer.pdf", "Work", "confident"),
    ("Minutes of meeting action items attendees agenda", "weekly_minutes.docx", "Work", "confident"),
    ("Executive summary quarterly report key performance metrics", "annual_report.pdf", "Work", "confident"),
    # Legal (4)
    ("Non-disclosure agreement hereinafter witnesseth governing law NDA", "client_nda_agreement.pdf", "Legal", "confident"),
    ("Legal notice solemnly affirm advocate notary", "legal_notice.pdf", "Legal", "worth_a_look"),
    ("Affidavit solemnly affirm notary advocate legal notice", "sworn_notice.pdf", "Legal", "confident"),
    ("Privacy policy terms and conditions data retention compliance", "privacy_policy.pdf", "Legal", "confident"),
    # Health (4)
    ("Lab report patient name hemoglobin reference range pathology specimen", "cbc_lab.pdf", "Health", "confident"),
    ("Medical prescription patient name dosage 500mg tablet physician", "dr_prescription.pdf", "Health", "confident"),
    ("Health insurance claim number policyholder deductible", "health_insurance.pdf", "Health", "confident"),
    ("Pathology lab report reference range patient name hemoglobin", "blood_lab.pdf", "Health", "confident"),
    # Travel (4)
    ("Boarding pass e-ticket PNR XY123 flight number PK304 departure gate", "flight_boarding_ticket.pdf", "Travel", "confident"),
    ("Hotel reservation booking reference BR998 check-in check-out itinerary", "hotel_booking.pdf", "Travel", "confident"),
    ("Visa application entry permit embassy consulate", "schengen_visa.pdf", "Travel", "confident"),
    ("E-ticket boarding pass flight number PNR", "eticket_ticket.pdf", "Travel", "confident"),
    # Business (3)
    ("Business proposal quotation scope of work valid until 30 days", "vendor_quotation_proposal.pdf", "Business", "confident"),
    ("Purchase order delivery challan PO number dispatched vendor code", "po_challan.pdf", "Business", "confident"),
    ("Statement of work client deliverables stakeholders acceptance criteria", "project_sow.docx", "Business", "confident"),
]


@pytest.mark.parametrize("text,filename,expected_cat,min_band", _RULE_TEST_CASES)
def test_rule_engine_40_plus_synthetic_texts(
    text: str, filename: str, expected_cat: str, min_band: str
) -> None:
    candidates = RuleEngine().score(text, filename)
    assert candidates, f"No candidates matched for {filename}"
    top = candidates[0]
    assert top.category == expected_cat
    if min_band == "confident":
        assert top.score >= 0.90
    else:
        assert 0.70 <= top.score < 0.90


def test_taxonomy_aligned_subcategories() -> None:
    engine = RuleEngine()
    cases = [
        (
            "Curriculum vitae work experience professional summary technical skills references available",
            "ali_resume.pdf",
            ("Personal", "CV"),
        ),
        (
            "FBR income tax return NTN 4455667 withholding challan tax year 2026",
            "fbr_tax_return.pdf",
            ("Finance", "Tax_Documents"),
        ),
        (
            "NADRA National Identity Card CNIC identity number date of expiry",
            "nadra_cnic.pdf",
            ("Personal", "Identity_Documents"),
        ),
        (
            "Purchase order delivery challan PO number dispatched vendor code",
            "po_challan.pdf",
            ("Business", "Purchase_Documents"),
        ),
        (
            "Conferred the degree Bachelor of Science university graduation diploma",
            "bs_degree.pdf",
            ("Education", "Certificates"),
        ),
    ]
    for text, filename, expected_pair in cases:
        top = engine.score(text, filename)[0]
        assert (top.category, top.subcategory) == expected_pair


def test_rule_engine_one_keyword_ambiguity_and_unknown() -> None:
    engine = RuleEngine()

    # Single strong signal alone must stay < 0.70 (0.60 max)
    single = engine.score("Only mentions consumer number once.", "random.pdf")
    assert single and single[0].score < 0.70

    # Unknown text yields no candidates -> Needs Review in classifier
    assert engine.score("Lorem ipsum dolor sit amet unrelated prose.", "misc.txt") == []

    # Ambiguous text matching two different rules closely gets -0.15 penalty
    ambig = engine.score(
        "consumer number units consumed hereinafter governing law",
        "mixed.pdf",
    )
    assert ambig and ambig[0].ambiguous is True
    assert ambig[0].score < 0.75


def test_classifier_failed_sensitive_and_low_confidence() -> None:
    classifier = DocumentClassifier()
    now = datetime.now(timezone.utc)

    failed_file = ScannedFile("C:/docs/locked.pdf", "locked.pdf", ".pdf", 100, now)
    failed_res = ExtractionResult(text="", success=False, error_code="password_protected")
    cls_failed = classifier.classify(failed_file, failed_res)
    assert cls_failed.category == "Other"
    assert cls_failed.subcategory == "Needs_Review"
    assert cls_failed.confidence == 0.0
    assert "password protected" in cls_failed.reason.lower()

    # Sensitive flag for bank statement and CNIC
    bank_file = ScannedFile("C:/docs/stmt.pdf", "hbl_bank_statement.pdf", ".pdf", 500, now)
    bank_res = ExtractionResult(
        text="HBL statement of account opening balance 1000 closing balance 2000 IBAN PK36MEZN0002110101023456",
        success=True,
    )
    cls_bank = classifier.classify(bank_file, bank_res)
    assert cls_bank.category == "Finance"
    assert cls_bank.sensitive is True

    cnic_file = ScannedFile("C:/docs/id.txt", "scan.txt", ".txt", 200, now)
    cnic_res = ExtractionResult(text="Holder CNIC 42101-7654321-1", success=True)
    cls_cnic = classifier.classify(cnic_file, cnic_res)
    assert cls_cnic.sensitive is True

    # Low confidence keeps candidate in reason and routes to Other > Needs_Review
    low_file = ScannedFile("C:/docs/maybe.txt", "maybe.txt", ".txt", 100, now)
    low_res = ExtractionResult(text="Contains consumer number only.", success=True)
    cls_low = classifier.classify(low_file, low_res)
    assert cls_low.category == "Other"
    assert cls_low.subcategory == "Needs_Review"
    assert "Might be: Electricity bill" in cls_low.reason
