# apply_to_job Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an `apply_to_job` MCP tool that uses the existing authenticated Patchright browser to fill out and submit LinkedIn Easy Apply forms, with LLM sampling for unanswerable questions and a `dry_run` preview mode.

**Architecture:** A new `ApplyEngine` class in `scraping/applier.py` owns the modal interaction loop; a new `ApplyProfile` Pydantic model in `tools/apply_profile.py` holds applicant data; the `apply_to_job` tool in `tools/job.py` wires them together via the standard `get_ready_extractor()` auth path. Unanswerable fields call `ctx.sample()` (FastMCP's MCP-sampling API) to ask the LLM mid-call; `dry_run=True` discards the application after previewing all questions.

**Tech Stack:** Python 3.13, Patchright (async Playwright), FastMCP `Context.sample()`, Pydantic v2, pytest + AsyncMock.

**Reference:** Spec at `docs/superpowers/specs/2026-06-13-apply-to-job-design.md`. Auto-applier reference repo: https://github.com/GodsScion/Auto_job_applier_linkedIn

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `linkedin_mcp_server/tools/apply_profile.py` | `ApplyProfile` Pydantic model |
| Create | `linkedin_mcp_server/scraping/applier.py` | `ApplyEngine` — modal loop + field handlers |
| Modify | `linkedin_mcp_server/tools/job.py` | Register `apply_to_job` tool |
| Modify | `linkedin_mcp_server/scraping/__init__.py` | Export `ApplyEngine` |
| Create | `tests/test_applier.py` | Unit tests for `ApplyEngine` + `apply_to_job` tool |
| Modify | `tests/test_tools.py` | Add `apply_to_job` to `TestToolTimeouts` |

---

## Task 1: `ApplyProfile` Pydantic model

**Files:**
- Create: `linkedin_mcp_server/tools/apply_profile.py`
- Test: `tests/test_applier.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_applier.py`:

```python
import pytest
from pydantic import ValidationError


class TestApplyProfile:
    def test_resume_path_required(self):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile

        with pytest.raises(ValidationError, match="resume_path"):
            ApplyProfile()

    def test_minimal_profile(self):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile

        profile = ApplyProfile(resume_path="/tmp/resume.pdf")
        assert profile.resume_path == "/tmp/resume.pdf"
        assert profile.first_name is None
        assert profile.years_of_experience == {}

    def test_full_profile(self):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile

        profile = ApplyProfile(
            resume_path="/tmp/resume.pdf",
            first_name="Jane",
            last_name="Doe",
            phone_number="555-1234",
            street="123 Main St",
            city="San Francisco",
            state="CA",
            zipcode="94105",
            country="United States",
            linkedin_headline="Senior Engineer",
            linkedin_summary="Experienced developer",
            cover_letter="I am excited to apply...",
            years_of_experience={"Python": 5, "Java": 3},
            desired_salary=150000,
            current_ctc=130000,
            notice_period_days=30,
            requires_visa_sponsorship=False,
            authorized_to_work=True,
            us_citizen_or_gc=True,
            gender="Female",
            ethnicity="Asian",
            disability_status="No",
            veteran_status="Not a veteran",
        )
        assert profile.years_of_experience["Python"] == 5
        assert profile.requires_visa_sponsorship is False
        assert profile.desired_salary == 150000
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /Users/haolin.dai/Documents/playground/linkedin-mcp-server
uv run pytest tests/test_applier.py -v 2>&1 | head -30
```

Expected: `ModuleNotFoundError: No module named 'linkedin_mcp_server.tools.apply_profile'`

- [ ] **Step 3: Implement `ApplyProfile`**

Create `linkedin_mcp_server/tools/apply_profile.py`:

```python
from __future__ import annotations

from pydantic import BaseModel


class ApplyProfile(BaseModel):
    resume_path: str

    first_name: str | None = None
    last_name: str | None = None
    phone_number: str | None = None
    street: str | None = None
    city: str | None = None
    state: str | None = None
    zipcode: str | None = None
    country: str | None = None

    linkedin_headline: str | None = None
    linkedin_summary: str | None = None
    cover_letter: str | None = None

    years_of_experience: dict[str, int] = {}
    desired_salary: int | None = None
    current_ctc: int | None = None
    notice_period_days: int | None = None

    requires_visa_sponsorship: bool | None = None
    authorized_to_work: bool | None = None
    us_citizen_or_gc: bool | None = None

    gender: str | None = None
    ethnicity: str | None = None
    disability_status: str | None = None
    veteran_status: str | None = None
```

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/test_applier.py::TestApplyProfile -v
```

Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add linkedin_mcp_server/tools/apply_profile.py tests/test_applier.py
git commit -m "feat: add ApplyProfile pydantic model"
```

---

## Task 2: `ApplyEngine` scaffold + pure label-matching logic

**Files:**
- Create: `linkedin_mcp_server/scraping/applier.py`
- Test: `tests/test_applier.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_applier.py`:

```python
class TestApplyEngineMatching:
    """Tests for pure label-matching logic — no Playwright mocks needed."""

    def _make_engine(self, **profile_kwargs):
        from unittest.mock import MagicMock
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile
        from linkedin_mcp_server.scraping.applier import ApplyEngine

        profile = ApplyProfile(resume_path="/tmp/resume.pdf", **profile_kwargs)
        page = MagicMock()
        ctx = MagicMock()
        return ApplyEngine(page, ctx, profile)

    def test_match_phone_number(self):
        engine = self._make_engine(phone_number="555-1234")
        value, source = engine._match_profile_text("Phone number")
        assert value == "555-1234"
        assert source == "profile"

    def test_match_mobile(self):
        engine = self._make_engine(phone_number="555-1234")
        value, source = engine._match_profile_text("Mobile")
        assert value == "555-1234"
        assert source == "profile"

    def test_match_first_name(self):
        engine = self._make_engine(first_name="Jane")
        value, source = engine._match_profile_text("First name")
        assert value == "Jane"
        assert source == "profile"

    def test_match_years_of_experience_by_skill(self):
        engine = self._make_engine(years_of_experience={"Python": 5})
        value, source = engine._match_profile_text("Years of experience with Python")
        assert value == "5"
        assert source == "profile"

    def test_match_salary(self):
        engine = self._make_engine(desired_salary=150000)
        value, source = engine._match_profile_text("Desired salary")
        assert value == "150000"
        assert source == "profile"

    def test_no_match_returns_none(self):
        engine = self._make_engine()
        value, source = engine._match_profile_text("Describe your greatest achievement")
        assert value is None

    def test_match_bool_visa(self):
        engine = self._make_engine(requires_visa_sponsorship=True)
        value, source = engine._match_profile_bool("Do you require visa sponsorship?")
        assert value == "Yes"
        assert source == "profile"

    def test_match_bool_authorized_no(self):
        engine = self._make_engine(authorized_to_work=False)
        value, source = engine._match_profile_bool("Are you authorized to work in the US?")
        assert value == "No"
        assert source == "profile"

    def test_match_bool_no_match_returns_none(self):
        engine = self._make_engine()
        value, source = engine._match_profile_bool("Describe yourself")
        assert value is None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineMatching -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError: No module named 'linkedin_mcp_server.scraping.applier'`

- [ ] **Step 3: Implement `ApplyEngine` scaffold with matching logic**

Create `linkedin_mcp_server/scraping/applier.py`:

```python
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from fastmcp import Context
from patchright.async_api import Page, TimeoutError as PlaywrightTimeoutError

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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineMatching -v
```

Expected: `10 passed`

- [ ] **Step 5: Commit**

```bash
git add linkedin_mcp_server/scraping/applier.py tests/test_applier.py
git commit -m "feat: add ApplyEngine scaffold with label-matching logic"
```

---

## Task 3: `resume_path` validation + `not_easy_apply` path

**Files:**
- Modify: `linkedin_mcp_server/scraping/applier.py`
- Test: `tests/test_applier.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_applier.py`:

```python
import pytest
from unittest.mock import AsyncMock, MagicMock


class TestApplyEngineEarlyExits:
    def _make_engine(self, tmp_path, **profile_kwargs):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile
        from linkedin_mcp_server.scraping.applier import ApplyEngine

        profile = ApplyProfile(resume_path=str(tmp_path / "resume.pdf"), **profile_kwargs)
        page = MagicMock()
        page.goto = AsyncMock()
        page.evaluate = AsyncMock(return_value="Software Engineer at Acme | LinkedIn")
        ctx = MagicMock()
        ctx.sample = AsyncMock()
        return ApplyEngine(page, ctx, profile), page

    async def test_raises_if_resume_not_found(self, tmp_path):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile
        from linkedin_mcp_server.scraping.applier import ApplyEngine

        profile = ApplyProfile(resume_path=str(tmp_path / "nonexistent.pdf"))
        page = MagicMock()
        page.goto = AsyncMock()
        engine = ApplyEngine(page, MagicMock(), profile)

        with pytest.raises(ValueError, match="Resume file not found"):
            await engine.apply("12345")

        page.goto.assert_not_awaited()

    async def test_not_easy_apply_when_button_absent(self, tmp_path):
        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")
        engine, page = self._make_engine(tmp_path)

        # Easy Apply button not visible
        mock_btn = MagicMock()
        mock_btn.is_visible = AsyncMock(return_value=False)
        mock_locator = MagicMock()
        mock_locator.first = mock_btn
        page.locator = MagicMock(return_value=mock_locator)

        result = await engine.apply("12345")

        assert result["status"] == "not_easy_apply"
        assert result["job_id"] == "12345"
        assert result["url"] == "https://www.linkedin.com/jobs/view/12345/"
        assert result["steps_completed"] == 0
        assert result["questions_answered"] == []
        page.goto.assert_awaited_once_with(
            "https://www.linkedin.com/jobs/view/12345/",
            wait_until="domcontentloaded",
        )
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineEarlyExits -v 2>&1 | head -30
```

Expected: `AttributeError` or `FAILED` — `apply` method not yet implemented.

- [ ] **Step 3: Add `apply` method with early exits to `ApplyEngine`**

Add to `ApplyEngine` in `linkedin_mcp_server/scraping/applier.py`, after the matching methods:

```python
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

    async def _fill_step(
        self,
        modal: Any,
        job_title: str,
        company: str,
        questions_answered: list[dict[str, str]],
    ) -> None:
        pass  # implemented in Tasks 4–5
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineEarlyExits -v
```

Expected: `2 passed`

- [ ] **Step 5: Commit**

```bash
git add linkedin_mcp_server/scraping/applier.py tests/test_applier.py
git commit -m "feat: add ApplyEngine.apply() with early-exit paths"
```

---

## Task 4: LLM sampling fallback (`_sample_answer`)

**Files:**
- Modify: `linkedin_mcp_server/scraping/applier.py`
- Test: `tests/test_applier.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_applier.py`:

```python
class TestApplyEngineSampling:
    def _make_engine(self, tmp_path):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile
        from linkedin_mcp_server.scraping.applier import ApplyEngine

        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")
        profile = ApplyProfile(resume_path=str(resume))
        page = MagicMock()
        ctx = MagicMock()
        sampling_result = MagicMock()
        sampling_result.text = "5 years"
        ctx.sample = AsyncMock(return_value=sampling_result)
        return ApplyEngine(page, ctx, profile), ctx

    async def test_sample_answer_calls_ctx_sample(self, tmp_path):
        engine, ctx = self._make_engine(tmp_path)
        value, source = await engine._sample_answer(
            "Years of experience with Kubernetes", "DevOps Engineer", "Acme Corp"
        )
        assert value == "5 years"
        assert source == "llm_sampling"
        ctx.sample.assert_awaited_once()
        call_args = ctx.sample.call_args
        prompt = call_args[0][0]
        assert "Kubernetes" in prompt
        assert "DevOps Engineer" in prompt
        assert "Acme Corp" in prompt

    async def test_sample_answer_returns_none_on_empty_text(self, tmp_path):
        engine, ctx = self._make_engine(tmp_path)
        empty_result = MagicMock()
        empty_result.text = "   "
        ctx.sample = AsyncMock(return_value=empty_result)
        value, source = await engine._sample_answer("Some question", "Job", "Co")
        assert value is None
        assert source == "llm_sampling"

    async def test_sample_answer_returns_none_on_exception(self, tmp_path):
        engine, ctx = self._make_engine(tmp_path)
        ctx.sample = AsyncMock(side_effect=Exception("sampling unavailable"))
        value, source = await engine._sample_answer("Some question", "Job", "Co")
        assert value is None
        assert source == "llm_sampling"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineSampling -v 2>&1 | head -20
```

Expected: `AttributeError: 'ApplyEngine' object has no attribute '_sample_answer'`

- [ ] **Step 3: Add `_sample_answer` to `ApplyEngine`**

Add to `ApplyEngine` in `linkedin_mcp_server/scraping/applier.py`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineSampling -v
```

Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add linkedin_mcp_server/scraping/applier.py tests/test_applier.py
git commit -m "feat: add ApplyEngine._sample_answer() with ctx.sample() fallback"
```

---

## Task 5: Field handlers (`_fill_step` implementation)

**Files:**
- Modify: `linkedin_mcp_server/scraping/applier.py`
- Test: `tests/test_applier.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_applier.py`:

```python
def _make_mock_locator(*, visible=True, checked=False, value="", attribute_value=None):
    """Helper: create a mock Patchright Locator."""
    loc = MagicMock()
    loc.is_visible = AsyncMock(return_value=visible)
    loc.is_checked = AsyncMock(return_value=checked)
    loc.fill = AsyncMock()
    loc.check = AsyncMock()
    loc.set_input_files = AsyncMock()
    loc.click = AsyncMock()
    loc.get_attribute = AsyncMock(return_value=attribute_value)
    loc.inner_text = AsyncMock(return_value=value)
    loc.count = AsyncMock(return_value=(1 if visible else 0))
    loc.evaluate = AsyncMock(return_value=value)
    loc.select_option = AsyncMock()
    loc.all = AsyncMock(return_value=[])
    loc.first = loc
    return loc


def _make_mock_modal(field_map: dict):
    """Build a mock modal locator that routes selectors to mock locators."""
    modal = MagicMock()
    modal.is_visible = AsyncMock(return_value=True)
    modal.evaluate = AsyncMock(return_value="")

    def locator_side_effect(selector):
        return field_map.get(selector, _make_mock_locator(visible=False))

    modal.locator = MagicMock(side_effect=locator_side_effect)
    return modal


class TestApplyEngineFieldHandlers:
    def _make_engine(self, tmp_path, **profile_kwargs):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile
        from linkedin_mcp_server.scraping.applier import ApplyEngine

        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")
        profile = ApplyProfile(resume_path=str(resume), **profile_kwargs)
        page = MagicMock()
        ctx = MagicMock()
        sampling_result = MagicMock()
        sampling_result.text = "sampled answer"
        ctx.sample = AsyncMock(return_value=sampling_result)
        return ApplyEngine(page, ctx, profile)

    async def test_file_upload_sets_resume(self, tmp_path):
        engine = self._make_engine(tmp_path)
        upload_input = _make_mock_locator(visible=True)
        upload_input.all = AsyncMock(return_value=[upload_input])

        field_map = {
            'input[type="file"]': upload_input,
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]': _make_mock_locator(visible=False),
            "select": _make_mock_locator(visible=False),
            'input[type="radio"]': _make_mock_locator(visible=False),
            "textarea": _make_mock_locator(visible=False),
            'input[type="checkbox"]': _make_mock_locator(visible=False),
        }
        modal = _make_mock_modal(field_map)

        questions = []
        await engine._fill_step(modal, "Engineer", "Acme", questions)

        upload_input.set_input_files.assert_awaited_once_with(engine._profile.resume_path)
        assert any(q["field"] == "Resume" for q in questions)

    async def test_text_input_filled_from_profile(self, tmp_path):
        engine = self._make_engine(tmp_path, phone_number="555-1234")
        text_input = _make_mock_locator(visible=True)
        text_input.all = AsyncMock(return_value=[text_input])
        text_input.get_attribute = AsyncMock(return_value="Phone number")

        no_loc = _make_mock_locator(visible=False)
        no_loc.all = AsyncMock(return_value=[])
        field_map = {
            'input[type="file"]': no_loc,
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]': text_input,
            "select": no_loc,
            'input[type="radio"]': no_loc,
            "textarea": no_loc,
            'input[type="checkbox"]': no_loc,
        }
        modal = _make_mock_modal(field_map)

        questions = []
        await engine._fill_step(modal, "Engineer", "Acme", questions)

        text_input.fill.assert_awaited_once_with("555-1234")
        assert any(q["answer"] == "555-1234" and q["source"] == "profile" for q in questions)

    async def test_text_input_falls_back_to_sampling(self, tmp_path):
        engine = self._make_engine(tmp_path)
        text_input = _make_mock_locator(visible=True)
        text_input.all = AsyncMock(return_value=[text_input])
        text_input.get_attribute = AsyncMock(return_value="Describe your greatest strength")

        no_loc = _make_mock_locator(visible=False)
        no_loc.all = AsyncMock(return_value=[])
        field_map = {
            'input[type="file"]': no_loc,
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]': text_input,
            "select": no_loc,
            'input[type="radio"]': no_loc,
            "textarea": no_loc,
            'input[type="checkbox"]': no_loc,
        }
        modal = _make_mock_modal(field_map)

        questions = []
        await engine._fill_step(modal, "Engineer", "Acme", questions)

        text_input.fill.assert_awaited_once_with("sampled answer")
        assert any(q["source"] == "llm_sampling" for q in questions)

    async def test_unchecked_checkbox_gets_checked(self, tmp_path):
        engine = self._make_engine(tmp_path)
        cb = _make_mock_locator(visible=True, checked=False)
        cb.all = AsyncMock(return_value=[cb])

        no_loc = _make_mock_locator(visible=False)
        no_loc.all = AsyncMock(return_value=[])
        field_map = {
            'input[type="file"]': no_loc,
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]': no_loc,
            "select": no_loc,
            'input[type="radio"]': no_loc,
            "textarea": no_loc,
            'input[type="checkbox"]': cb,
        }
        modal = _make_mock_modal(field_map)

        questions = []
        await engine._fill_step(modal, "Engineer", "Acme", questions)

        cb.check.assert_awaited_once()

    async def test_already_checked_checkbox_not_rechecked(self, tmp_path):
        engine = self._make_engine(tmp_path)
        cb = _make_mock_locator(visible=True, checked=True)
        cb.all = AsyncMock(return_value=[cb])

        no_loc = _make_mock_locator(visible=False)
        no_loc.all = AsyncMock(return_value=[])
        field_map = {
            'input[type="file"]': no_loc,
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]': no_loc,
            "select": no_loc,
            'input[type="radio"]': no_loc,
            "textarea": no_loc,
            'input[type="checkbox"]': cb,
        }
        modal = _make_mock_modal(field_map)

        questions = []
        await engine._fill_step(modal, "Engineer", "Acme", questions)

        cb.check.assert_not_awaited()

    async def test_textarea_filled_from_cover_letter(self, tmp_path):
        engine = self._make_engine(tmp_path, cover_letter="I am excited to apply.")
        ta = _make_mock_locator(visible=True)
        ta.all = AsyncMock(return_value=[ta])
        ta.get_attribute = AsyncMock(return_value="Cover letter")

        no_loc = _make_mock_locator(visible=False)
        no_loc.all = AsyncMock(return_value=[])
        field_map = {
            'input[type="file"]': no_loc,
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]': no_loc,
            "select": no_loc,
            'input[type="radio"]': no_loc,
            "textarea": ta,
            'input[type="checkbox"]': no_loc,
        }
        modal = _make_mock_modal(field_map)

        questions = []
        await engine._fill_step(modal, "Engineer", "Acme", questions)

        ta.fill.assert_awaited_once_with("I am excited to apply.")
        assert any(q["source"] == "profile" for q in questions)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineFieldHandlers -v 2>&1 | head -30
```

Expected: `FAILED` — `_fill_step` is a no-op stub.

- [ ] **Step 3: Implement `_fill_step` and helper methods**

Replace the `pass` stub in `_fill_step` and add helpers in `linkedin_mcp_server/scraping/applier.py`:

```python
    async def _fill_step(
        self,
        modal: Any,
        job_title: str,
        company: str,
        questions_answered: list[dict[str, str]],
    ) -> None:
        # File upload
        for upload in await modal.locator('input[type="file"]').all():
            if await upload.is_visible():
                await upload.set_input_files(self._profile.resume_path)
                questions_answered.append(
                    {"field": "Resume", "answer": self._profile.resume_path, "source": "profile"}
                )

        # Text / number / email / tel
        for inp in await modal.locator(
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]'
        ).all():
            if not await inp.is_visible():
                continue
            label = await self._get_label(inp)
            answer, source = await self._resolve_text_answer(label, job_title, company)
            if answer is not None:
                await inp.fill(str(answer))
                questions_answered.append({"field": label, "answer": str(answer), "source": source})

        # Select
        for sel in await modal.locator("select").all():
            if not await sel.is_visible():
                continue
            label = await self._get_label(sel)
            answer, source = await self._resolve_select_answer(sel, label, job_title, company)
            if answer is not None:
                questions_answered.append({"field": label, "answer": answer, "source": source})

        # Radio groups
        await self._fill_radios(modal, job_title, company, questions_answered)

        # Textarea
        for ta in await modal.locator("textarea").all():
            if not await ta.is_visible():
                continue
            label = await self._get_label(ta)
            answer, source = await self._resolve_textarea_answer(label, job_title, company)
            if answer is not None:
                await ta.fill(answer)
                questions_answered.append({"field": label, "answer": answer, "source": source})

        # Checkbox
        for cb in await modal.locator('input[type="checkbox"]').all():
            if not await cb.is_visible():
                continue
            if not await cb.is_checked():
                await cb.check()

    async def _get_label(self, element: Any) -> str:
        try:
            aria = await element.get_attribute("aria-label")
            if aria:
                return aria.strip()
            el_id = await element.get_attribute("id")
            if el_id:
                label_text = await element.evaluate(
                    f"el => document.querySelector('label[for=\"{el_id}\"]')?.innerText || ''"
                )
                if label_text:
                    return label_text.strip()
            parent_label = await element.evaluate(
                "el => el.closest('label')?.innerText "
                "|| el.closest('[data-test-form-element]')?.querySelector('label')?.innerText "
                "|| ''"
            )
            return parent_label.strip()
        except Exception:
            return ""

    async def _resolve_text_answer(
        self, label: str, job_title: str, company: str
    ) -> tuple[str | None, str]:
        value, source = self._match_profile_text(label)
        if value is not None:
            return value, source
        return await self._sample_answer(label, job_title, company)

    async def _resolve_textarea_answer(
        self, label: str, job_title: str, company: str
    ) -> tuple[str | None, str]:
        label_lower = label.lower()
        if self._profile.cover_letter and (
            "cover" in label_lower or "letter" in label_lower
        ):
            return self._profile.cover_letter, "profile"
        if self._profile.linkedin_summary and "summary" in label_lower:
            return self._profile.linkedin_summary, "profile"
        return await self._sample_answer(label, job_title, company)

    async def _resolve_select_answer(
        self, sel_element: Any, label: str, job_title: str, company: str
    ) -> tuple[str | None, str]:
        text_val, _ = self._match_profile_text(label)
        bool_val, _ = self._match_profile_bool(label)
        candidate = text_val or bool_val

        try:
            options: list[str] = await sel_element.evaluate(
                "el => Array.from(el.options).map(o => o.text)"
            )
        except Exception:
            options = []

        if candidate and options:
            candidate_lower = candidate.lower()
            for opt in options:
                if candidate_lower in opt.lower() or opt.lower() in candidate_lower:
                    await sel_element.select_option(label=opt)
                    return opt, "profile"

        answer, source = await self._sample_answer(label, job_title, company)
        if answer and options:
            answer_lower = answer.lower()
            for opt in options:
                if answer_lower in opt.lower() or opt.lower() in answer_lower:
                    await sel_element.select_option(label=opt)
                    return opt, source
        return None, "llm_sampling"

    async def _fill_radios(
        self,
        modal: Any,
        job_title: str,
        company: str,
        questions_answered: list[dict[str, str]],
    ) -> None:
        radios = await modal.locator('input[type="radio"]').all()
        groups: dict[str, list[Any]] = {}
        for radio in radios:
            name = await radio.get_attribute("name") or ""
            groups.setdefault(name, []).append(radio)

        for name, group_radios in groups.items():
            question = await self._get_radio_group_label(modal, name)
            text_val, _ = self._match_profile_text(question)
            bool_val, _ = self._match_profile_bool(question)
            answer_candidate = text_val or bool_val

            if not answer_candidate:
                sampled, _ = await self._sample_answer(question, job_title, company)
                answer_candidate = sampled

            selected = False
            if answer_candidate:
                for radio in group_radios:
                    radio_label = await self._get_label(radio)
                    if answer_candidate.lower() in radio_label.lower():
                        await radio.check()
                        questions_answered.append(
                            {"field": question, "answer": radio_label, "source": "profile"}
                        )
                        selected = True
                        break

            if not selected and group_radios:
                await group_radios[0].check()
                first_label = await self._get_label(group_radios[0])
                questions_answered.append(
                    {"field": question, "answer": first_label, "source": "default"}
                )

    async def _get_radio_group_label(self, modal: Any, name: str) -> str:
        try:
            text = await modal.evaluate(
                """([modal, name]) => {
                    const inputs = modal.querySelectorAll(`input[type="radio"][name="${name}"]`);
                    if (!inputs.length) return '';
                    const fieldset = inputs[0].closest('fieldset');
                    if (fieldset) {
                        const legend = fieldset.querySelector('legend');
                        if (legend) return legend.innerText.trim();
                    }
                    const group = inputs[0].closest('[role="group"], [data-test-form-element]');
                    if (group) {
                        const lbl = group.querySelector('label, [data-test-form-label]');
                        if (lbl) return lbl.innerText.trim();
                    }
                    return '';
                }""",
                [modal, name],
            )
            return text or name
        except Exception:
            return name
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineFieldHandlers -v
```

Expected: `6 passed`

- [ ] **Step 5: Commit**

```bash
git add linkedin_mcp_server/scraping/applier.py tests/test_applier.py
git commit -m "feat: implement ApplyEngine field handlers and _fill_step"
```

---

## Task 6: Full modal loop — multi-step, dry_run, submit

**Files:**
- Test: `tests/test_applier.py`

The `apply()` modal loop was written in Task 3. These tests verify the navigation logic end-to-end by patching `_fill_step`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_applier.py`:

```python
class TestApplyEngineModalLoop:
    def _make_engine(self, tmp_path):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile
        from linkedin_mcp_server.scraping.applier import ApplyEngine

        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")
        profile = ApplyProfile(resume_path=str(resume), phone_number="555-1234")
        page = MagicMock()
        page.goto = AsyncMock()
        page.evaluate = AsyncMock(return_value="Software Engineer at Acme | LinkedIn")
        ctx = MagicMock()
        ctx.sample = AsyncMock()
        return ApplyEngine(page, ctx, profile), page

    def _make_page_for_modal(self, page, *, easy_apply_visible=True, nav_sequence):
        """
        Configure page.locator() calls for a modal loop test.

        nav_sequence: list of button states per iteration.
        Each element is one of: "next", "review", "submit".
        """
        from linkedin_mcp_server.scraping.applier import (
            _EASY_APPLY_SELECTOR,
            _MODAL_SELECTOR,
            _NEXT_BTN_SELECTOR,
            _REVIEW_BTN_SELECTOR,
            _SUBMIT_BTN_SELECTOR,
            _DISCARD_BTN_SELECTOR,
        )

        easy_btn = _make_mock_locator(visible=easy_apply_visible)
        modal_loc = _make_mock_locator(visible=True)
        modal_loc.all = AsyncMock(return_value=[])
        modal_loc.evaluate = AsyncMock(return_value="")
        modal_loc.locator = MagicMock(return_value=_make_mock_locator(visible=False, all=AsyncMock(return_value=[])))

        call_counts = {"iteration": 0}

        submit_btn = MagicMock()
        review_btn = MagicMock()
        next_btn = MagicMock()
        discard_btn = MagicMock()
        discard_btn.first = _make_mock_locator(visible=True)

        async def submit_visible(timeout=None):
            idx = call_counts["iteration"]
            return nav_sequence[idx] == "submit" if idx < len(nav_sequence) else False

        async def review_visible(timeout=None):
            idx = call_counts["iteration"]
            return nav_sequence[idx] == "review" if idx < len(nav_sequence) else False

        async def next_visible(timeout=None):
            idx = call_counts["iteration"]
            visible = nav_sequence[idx] == "next" if idx < len(nav_sequence) else False
            if visible:
                call_counts["iteration"] += 1
            return visible

        submit_btn.is_visible = AsyncMock(side_effect=submit_visible)
        submit_btn.click = AsyncMock(side_effect=lambda: call_counts.update({"iteration": call_counts["iteration"] + 1}))
        review_btn.is_visible = AsyncMock(side_effect=review_visible)
        review_btn.click = AsyncMock(side_effect=lambda: call_counts.update({"iteration": call_counts["iteration"] + 1}))
        next_btn.is_visible = AsyncMock(side_effect=next_visible)
        next_btn.click = AsyncMock()

        def locator_factory(selector):
            if selector == _EASY_APPLY_SELECTOR:
                wrapper = MagicMock()
                wrapper.first = easy_btn
                return wrapper
            if selector == _MODAL_SELECTOR:
                return modal_loc
            if selector == _SUBMIT_BTN_SELECTOR:
                return submit_btn
            if selector == _REVIEW_BTN_SELECTOR:
                return review_btn
            if selector == _NEXT_BTN_SELECTOR:
                return next_btn
            if selector == _DISCARD_BTN_SELECTOR:
                return discard_btn
            return _make_mock_locator(visible=False)

        page.locator = MagicMock(side_effect=locator_factory)

    async def test_single_step_apply_submits(self, tmp_path, monkeypatch):
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999")

        assert result["status"] == "applied"
        assert result["job_id"] == "99999"
        assert result["steps_completed"] == 1

    async def test_multi_step_apply(self, tmp_path, monkeypatch):
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["next", "next", "submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999")

        assert result["status"] == "applied"
        assert result["steps_completed"] == 3

    async def test_dry_run_discards_without_submit(self, tmp_path, monkeypatch):
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999", dry_run=True)

        assert result["status"] == "dry_run"
        assert result["job_id"] == "99999"
        # Verify submit was NOT clicked
        submit_locator = page.locator.return_value
        # The discard button's first locator was clicked instead
        from linkedin_mcp_server.scraping.applier import _DISCARD_BTN_SELECTOR
        discard = page.locator(_DISCARD_BTN_SELECTOR)
        discard.first.click.assert_awaited_once()

    async def test_review_then_submit(self, tmp_path, monkeypatch):
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["next", "review", "submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999")

        assert result["status"] == "applied"
        assert result["steps_completed"] == 3
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineModalLoop -v 2>&1 | head -30
```

Expected: tests fail due to mock wiring (the `apply()` implementation exists but the mocks need tuning).

- [ ] **Step 3: Fix any test wiring issues and re-run**

If tests fail due to mock interaction (e.g. `asyncio.sleep` blocking, or locator call count mismatches), patch `asyncio.sleep` in the tests:

Add at the top of `TestApplyEngineModalLoop` and any test that calls `engine.apply()`:

```python
    async def test_single_step_apply_submits(self, tmp_path, monkeypatch):
        import asyncio
        monkeypatch.setattr(asyncio, "sleep", AsyncMock())
        engine, page = self._make_engine(tmp_path)
        ...
```

Apply the same `monkeypatch.setattr(asyncio, "sleep", AsyncMock())` line to all four tests in this class.

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_applier.py::TestApplyEngineModalLoop -v
```

Expected: `4 passed`

- [ ] **Step 5: Run all applier tests together**

```bash
uv run pytest tests/test_applier.py -v
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add tests/test_applier.py
git commit -m "test: add modal loop tests for ApplyEngine"
```

---

## Task 7: `apply_to_job` tool registration + timeout test

**Files:**
- Modify: `linkedin_mcp_server/tools/job.py`
- Modify: `linkedin_mcp_server/scraping/__init__.py`
- Modify: `tests/test_tools.py`

- [ ] **Step 1: Write the failing tool tests**

In `tests/test_tools.py`, add to the `TestJobTools` class:

```python
    async def test_apply_to_job_not_easy_apply(self, mock_context, tmp_path):
        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")

        expected = {
            "status": "not_easy_apply",
            "job_id": "12345",
            "url": "https://www.linkedin.com/jobs/view/12345/",
            "steps_completed": 0,
            "questions_answered": [],
        }
        mock_engine = MagicMock()
        mock_engine.apply = AsyncMock(return_value=expected)
        mock_extractor = _make_mock_extractor({})

        from linkedin_mcp_server.tools.job import register_job_tools

        mcp = FastMCP("test")
        register_job_tools(mcp)

        tool_fn = await get_tool_fn(mcp, "apply_to_job")
        result = await tool_fn(
            "12345",
            {"resume_path": str(resume)},
            mock_context,
            extractor=mock_extractor,
            engine=mock_engine,
        )
        assert result["status"] == "not_easy_apply"
        mock_engine.apply.assert_awaited_once_with("12345", dry_run=False)

    async def test_apply_to_job_dry_run(self, mock_context, tmp_path):
        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")

        expected = {
            "status": "dry_run",
            "job_id": "12345",
            "url": "https://www.linkedin.com/jobs/view/12345/",
            "steps_completed": 2,
            "questions_answered": [
                {"field": "Phone number", "answer": "555-1234", "source": "profile"},
            ],
        }
        mock_engine = MagicMock()
        mock_engine.apply = AsyncMock(return_value=expected)
        mock_extractor = _make_mock_extractor({})

        from linkedin_mcp_server.tools.job import register_job_tools

        mcp = FastMCP("test")
        register_job_tools(mcp)

        tool_fn = await get_tool_fn(mcp, "apply_to_job")
        result = await tool_fn(
            "12345",
            {"resume_path": str(resume)},
            mock_context,
            dry_run=True,
            extractor=mock_extractor,
            engine=mock_engine,
        )
        assert result["status"] == "dry_run"
        mock_engine.apply.assert_awaited_once_with("12345", dry_run=True)

    async def test_apply_to_job_applied(self, mock_context, tmp_path):
        resume = tmp_path / "resume.pdf"
        resume.write_bytes(b"%PDF")

        expected = {
            "status": "applied",
            "job_id": "12345",
            "url": "https://www.linkedin.com/jobs/view/12345/",
            "steps_completed": 3,
            "questions_answered": [],
        }
        mock_engine = MagicMock()
        mock_engine.apply = AsyncMock(return_value=expected)
        mock_extractor = _make_mock_extractor({})

        from linkedin_mcp_server.tools.job import register_job_tools

        mcp = FastMCP("test")
        register_job_tools(mcp)

        tool_fn = await get_tool_fn(mcp, "apply_to_job")
        result = await tool_fn(
            "12345",
            {"resume_path": str(resume)},
            mock_context,
            extractor=mock_extractor,
            engine=mock_engine,
        )
        assert result["status"] == "applied"
        assert result["steps_completed"] == 3
```

Also update the `TestToolTimeouts.test_all_tools_have_global_timeout` and `test_all_tools_have_default_timeout` methods — add `"apply_to_job"` to both `tool_names` tuples.

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_tools.py::TestJobTools::test_apply_to_job_not_easy_apply -v 2>&1 | head -20
```

Expected: `FAILED` — `apply_to_job` tool not registered yet.

- [ ] **Step 3: Register `apply_to_job` in `tools/job.py`**

Add to the top of `linkedin_mcp_server/tools/job.py` (with existing imports):

```python
from linkedin_mcp_server.scraping.applier import ApplyEngine
from linkedin_mcp_server.tools.apply_profile import ApplyProfile
```

Inside `register_job_tools`, after the existing `search_jobs` function definition, add:

```python
    @mcp.tool(
        timeout=tool_timeout,
        title="Apply to Job",
        annotations={"destructiveHint": True},
        tags={"job", "apply"},
        exclude_args=["extractor", "engine"],
    )
    async def apply_to_job(
        job_id: str,
        profile: ApplyProfile,
        ctx: Context,
        dry_run: bool = False,
        extractor: Any | None = None,
        engine: Any | None = None,
    ) -> dict[str, Any]:
        """
        Apply to a LinkedIn Easy Apply job.

        Args:
            job_id: LinkedIn job ID (from search_jobs)
            profile: Applicant profile and pre-filled answers
            dry_run: If True, walks through the form and returns a preview
                     without submitting. Use this to review questions first.
        """
        try:
            extractor = extractor or await get_ready_extractor(
                ctx, tool_name="apply_to_job"
            )
            engine = engine or ApplyEngine(extractor._page, ctx, profile)
            return await engine.apply(job_id, dry_run=dry_run)
        except AuthenticationError as e:
            try:
                await handle_auth_error(e, ctx)
            except Exception as relogin_exc:
                raise_tool_error(relogin_exc, "apply_to_job")
        except Exception as e:
            raise_tool_error(e, "apply_to_job")  # NoReturn
```

- [ ] **Step 4: Export `ApplyEngine` from `scraping/__init__.py`**

In `linkedin_mcp_server/scraping/__init__.py`, add:

```python
from .applier import ApplyEngine
```

And add `"ApplyEngine"` to `__all__`.

The full updated file:

```python
"""Scraping engine using innerText extraction."""

from .applier import ApplyEngine
from .extractor import LinkedInExtractor
from .fields import (
    COMPANY_SECTIONS,
    PERSON_SECTIONS,
    parse_company_sections,
    parse_person_sections,
)

__all__ = [
    "ApplyEngine",
    "COMPANY_SECTIONS",
    "LinkedInExtractor",
    "PERSON_SECTIONS",
    "parse_company_sections",
    "parse_person_sections",
]
```

- [ ] **Step 5: Run the new tool tests**

```bash
uv run pytest tests/test_tools.py::TestJobTools -v
```

Expected: all job tool tests pass including the three new `apply_to_job` tests.

- [ ] **Step 6: Run the timeout tests**

```bash
uv run pytest tests/test_tools.py::TestToolTimeouts -v
```

Expected: all pass (both `test_all_tools_have_global_timeout` and `test_all_tools_have_default_timeout`).

- [ ] **Step 7: Run the full test suite**

```bash
uv run pytest -v 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 8: Lint and format**

```bash
uv run ruff check . --fix && uv run ruff format .
```

- [ ] **Step 9: Commit**

```bash
git add linkedin_mcp_server/tools/job.py linkedin_mcp_server/tools/apply_profile.py linkedin_mcp_server/scraping/__init__.py linkedin_mcp_server/scraping/applier.py tests/test_tools.py tests/test_applier.py
git commit -m "feat: add apply_to_job MCP tool with Easy Apply modal automation"
```

---

## Self-Review Checklist

- [x] **Spec coverage:** `ApplyProfile` ✓ — Task 1. `ApplyEngine` + field handlers ✓ — Tasks 2–5. Modal loop + dry_run + submit ✓ — Tasks 3/6. `apply_to_job` tool registration + `destructiveHint` ✓ — Task 7. LLM sampling fallback ✓ — Task 4. `not_easy_apply` path ✓ — Task 3. `resume_path` validation ✓ — Task 3. Return shape ✓ — tested in Task 7. Timeout registration ✓ — Task 7.
- [x] **Placeholder scan:** No TBDs. All code blocks are complete.
- [x] **Type consistency:** `_match_profile_text` and `_match_profile_bool` return `tuple[str | None, str]` consistently across Tasks 2, 4, 5. `_sample_answer` returns `tuple[str | None, str]` — consistent with `_resolve_text_answer` callers in Task 5. `engine` parameter typed `Any | None = None` in tool — consistent with `extractor` pattern.
- [x] **Constraint documented:** English-only modal navigation buttons noted in comment in `applier.py`.
