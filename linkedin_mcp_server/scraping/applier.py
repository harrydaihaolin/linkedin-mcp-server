from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from fastmcp import Context
from patchright.async_api import Page

from linkedin_mcp_server.core.exceptions import LinkedInScraperException
from linkedin_mcp_server.tools.apply_profile import ApplyProfile

logger = logging.getLogger(__name__)

# English-only: LinkedIn Easy Apply modal button aria-labels are locale-dependent.
# These selectors work for en-US; non-English sessions will not navigate the modal.
_EASY_APPLY_SELECTOR = 'button[aria-label*="Easy Apply"]'
_MODAL_SELECTOR = '[role="dialog"]'
_NEXT_BTN_SELECTOR = '[role="dialog"] button[aria-label="Continue to next step"]'
_REVIEW_BTN_SELECTOR = '[role="dialog"] button[aria-label="Review your application"]'
_SUBMIT_BTN_SELECTOR = '[role="dialog"] button[aria-label="Submit application"]'
_DISCARD_BTN_SELECTOR = (
    '[role="dialog"] button[aria-label="Dismiss"], '
    '[role="dialog"] button[aria-label="Discard"]'
)


class ApplyEngine:
    def __init__(self, page: Page, ctx: Context, profile: ApplyProfile) -> None:
        self._page = page
        self._ctx = ctx
        self._profile = profile

    # ------------------------------------------------------------------
    # Label → profile value matching (pure logic, no Playwright calls)
    # ------------------------------------------------------------------

    def _match_profile_text(self, label: str) -> tuple[str | None, str]:
        """Return (value, "profile") if label maps to a profile field, else (None, "profile")."""
        label_lower = label.lower()
        p = self._profile

        for skill, years in p.years_of_experience.items():
            if skill.lower() in label_lower:
                return str(years), "profile"
        if "year" in label_lower and "experience" in label_lower and p.years_of_experience:
            first_years = next(iter(p.years_of_experience.values()))
            return str(first_years), "profile"

        mapping: list[tuple[tuple[str, ...], str | None]] = [
            (("phone", "mobile"), p.phone_number),
            (("first name", "given name"), p.first_name),
            (("last name", "family name", "surname"), p.last_name),
            (("street", "address line"), p.street),
            (("city",), p.city),
            (("state", "province"), p.state),
            (("zip", "postal"), p.zipcode),
            (("country",), p.country),
            (("salary", "compensation"), str(p.desired_salary) if p.desired_salary else None),
            (("current ctc", "current compensation"), str(p.current_ctc) if p.current_ctc else None),
            (("notice",), str(p.notice_period_days) if p.notice_period_days else None),
            (("headline",), p.linkedin_headline),
            (("summary",), p.linkedin_summary),
            (("gender",), p.gender),
            (("ethnicity", "race"), p.ethnicity),
            (("disability",), p.disability_status),
            (("veteran",), p.veteran_status),
        ]

        for keywords, value in mapping:
            if value and any(kw in label_lower for kw in keywords):
                return value, "profile"

        return None, "profile"

    def _match_profile_bool(self, label: str) -> tuple[str | None, str]:
        """Return ("Yes"/"No", "profile") if label maps to a bool eligibility field."""
        label_lower = label.lower()
        p = self._profile

        bool_mapping: list[tuple[tuple[str, ...], bool | None]] = [
            (("visa", "sponsorship"), p.requires_visa_sponsorship),
            (("authorized", "work authorization", "eligible to work"), p.authorized_to_work),
            (("citizen", "green card"), p.us_citizen_or_gc),
        ]

        for keywords, value in bool_mapping:
            if value is not None and any(kw in label_lower for kw in keywords):
                return ("Yes" if value else "No"), "profile"

        return None, "profile"
