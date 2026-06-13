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

    async def apply(self, job_id: str, *, dry_run: bool = False) -> dict[str, Any]:
        if not Path(self._profile.resume_path).exists():
            raise ValueError(f"Resume file not found: {self._profile.resume_path}")

        url = f"https://www.linkedin.com/jobs/view/{job_id}/"
        await self._page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(2.0)

        job_title, company = await self._extract_job_context()

        easy_apply_btn = self._page.locator(_EASY_APPLY_SELECTOR).first
        if not await easy_apply_btn.is_visible(timeout=5000):
            return {
                "status": "not_easy_apply",
                "job_id": job_id,
                "url": url,
                "steps_completed": 0,
                "questions_answered": [],
            }

        await easy_apply_btn.click()
        await asyncio.sleep(1.0)

        questions_answered: list[dict[str, str]] = []
        steps_completed = 0

        for _ in range(20):
            modal = self._page.locator(_MODAL_SELECTOR)
            if not await modal.is_visible(timeout=3000):
                raise LinkedInScraperException("Easy Apply modal closed unexpectedly")

            await self._fill_step(modal, job_title, company, questions_answered)

            submit_btn = self._page.locator(_SUBMIT_BTN_SELECTOR)
            if await submit_btn.is_visible(timeout=1000):
                if dry_run:
                    discard_btn = self._page.locator(_DISCARD_BTN_SELECTOR).first
                    if await discard_btn.is_visible(timeout=2000):
                        await discard_btn.click()
                    return {
                        "status": "dry_run",
                        "job_id": job_id,
                        "url": url,
                        "steps_completed": steps_completed,
                        "questions_answered": questions_answered,
                    }
                await submit_btn.click()
                await asyncio.sleep(2.0)
                steps_completed += 1
                return {
                    "status": "applied",
                    "job_id": job_id,
                    "url": url,
                    "steps_completed": steps_completed,
                    "questions_answered": questions_answered,
                }

            review_btn = self._page.locator(_REVIEW_BTN_SELECTOR)
            if await review_btn.is_visible(timeout=1000):
                await review_btn.click()
                await asyncio.sleep(1.0)
                steps_completed += 1
                continue

            next_btn = self._page.locator(_NEXT_BTN_SELECTOR)
            if await next_btn.is_visible(timeout=1000):
                await next_btn.click()
                await asyncio.sleep(1.0)
                steps_completed += 1
                continue

            raise LinkedInScraperException("No navigation button found in Easy Apply modal")

        raise LinkedInScraperException("Easy Apply modal exceeded step limit")

    async def _extract_job_context(self) -> tuple[str, str]:
        try:
            title = await self._page.evaluate("() => document.title")
            if " at " in title:
                job_part, rest = title.split(" at ", 1)
                return job_part.strip(), rest.split(" | ")[0].strip()
        except Exception:
            pass
        return "this job", "this company"

    async def _sample_answer(
        self, label: str, job_title: str, company: str
    ) -> tuple[str | None, str]:
        try:
            result = await self._ctx.sample(
                f"LinkedIn job application question.\n"
                f"Job: {job_title} at {company}\n"
                f'Question: "{label}"\n'
                f"Answer briefly and professionally:",
                max_tokens=128,
            )
            answer = result.text.strip() if result.text else ""
            if not answer:
                logger.warning("LLM sampling returned empty answer for field: %r", label)
                return None, "llm_sampling"
            return answer, "llm_sampling"
        except Exception:
            logger.warning("LLM sampling failed for field: %r", label, exc_info=True)
            return None, "llm_sampling"

    async def _fill_step(
        self,
        modal: Any,
        job_title: str,
        company: str,
        questions_answered: list[dict[str, str]],
    ) -> None:
        pass  # implemented in Task 5
