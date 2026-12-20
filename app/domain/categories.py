"""Controlled category tree (single source of truth)."""

from __future__ import annotations

from typing import Iterator

CATEGORY_TREE: dict[str, tuple[str, ...]] = {
    "Finance": ("Bank_Statements", "Bills", "Invoices", "Tax_Documents", "Receipts"),
    "Education": ("Notes", "Assignments", "Transcripts", "Certificates"),
    "Personal": ("Identity_Documents", "CV", "Family", "Correspondence", "Records"),
    "Work": ("Reports", "Presentations", "Contracts", "Meeting_Notes"),
    "Legal": ("Agreements", "Notices", "Policies", "Court_Documents"),
    "Health": ("Prescriptions", "Lab_Reports", "Insurance", "Records"),
    "Travel": ("Tickets", "Bookings", "Visas", "Itineraries"),
    "Business": ("Proposals", "Client_Docs", "Purchase_Documents", "Accounts"),
    "Other": ("General", "Needs_Review"),
    "Needs_Review": ("Uncertain",),
}


def format_category_label(name: str) -> str:
    """Format an internal category or subcategory identifier for plain UI display."""
    return name.replace("_", " ")


def is_valid_category(category: str, subcategory: str) -> bool:
    """Return True if (category, subcategory) exists in CATEGORY_TREE."""
    subs = CATEGORY_TREE.get(category)
    return subs is not None and subcategory in subs


def is_needs_review_category(category: str, subcategory: str) -> bool:
    """Treat both `Needs_Review/*` and `Other/Needs_Review` identically."""
    return category == "Needs_Review" or (category == "Other" and subcategory == "Needs_Review")


def normalize_category_pair(category: str, subcategory: str) -> tuple[str, str]:
    """Normalize any Needs Review representation to `(Other, Needs_Review)`."""
    if is_needs_review_category(category, subcategory):
        return "Other", "Needs_Review"
    return category, subcategory


def iter_menu_categories() -> Iterator[tuple[str, tuple[str, ...]]]:
    """Yield menu categories with Needs Review listed exactly once."""
    for category, subcategories in CATEGORY_TREE.items():
        if category == "Needs_Review":
            continue
        if category == "Other":
            yield ("Other", ("General",))
        else:
            yield (category, subcategories)
    yield ("Other", ("Needs_Review",))
