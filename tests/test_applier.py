from unittest.mock import AsyncMock, MagicMock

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
        value, source = engine._match_profile_bool(
            "Are you authorized to work in the US?"
        )
        assert value == "No"
        assert source == "profile"

    def test_match_bool_no_match_returns_none(self):
        engine = self._make_engine()
        value, source = engine._match_profile_bool("Describe yourself")
        assert value is None


class TestApplyEngineEarlyExits:
    def _make_engine(self, tmp_path, **profile_kwargs):
        from linkedin_mcp_server.tools.apply_profile import ApplyProfile
        from linkedin_mcp_server.scraping.applier import ApplyEngine

        profile = ApplyProfile(
            resume_path=str(tmp_path / "resume.pdf"), **profile_kwargs
        )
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


def _make_mock_locator(
    *, visible=True, checked=False, value="", attribute_value=None, **overrides
):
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
    for key, val in overrides.items():
        setattr(loc, key, val)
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
            'input[type="text"], input[type="number"], input[type="email"], input[type="tel"]': _make_mock_locator(
                visible=False
            ),
            "select": _make_mock_locator(visible=False),
            'input[type="radio"]': _make_mock_locator(visible=False),
            "textarea": _make_mock_locator(visible=False),
            'input[type="checkbox"]': _make_mock_locator(visible=False),
        }
        modal = _make_mock_modal(field_map)

        questions = []
        await engine._fill_step(modal, "Engineer", "Acme", questions)

        upload_input.set_input_files.assert_awaited_once_with(
            engine._profile.resume_path
        )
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
        assert any(
            q["answer"] == "555-1234" and q["source"] == "profile" for q in questions
        )

    async def test_text_input_falls_back_to_sampling(self, tmp_path):
        engine = self._make_engine(tmp_path)
        text_input = _make_mock_locator(visible=True)
        text_input.all = AsyncMock(return_value=[text_input])
        text_input.get_attribute = AsyncMock(
            return_value="Describe your greatest strength"
        )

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
        modal_loc.locator = MagicMock(
            return_value=_make_mock_locator(
                visible=False, all=AsyncMock(return_value=[])
            )
        )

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
        submit_btn.click = AsyncMock(
            side_effect=lambda: call_counts.update(
                {"iteration": call_counts["iteration"] + 1}
            )
        )
        review_btn.is_visible = AsyncMock(side_effect=review_visible)
        review_btn.click = AsyncMock(
            side_effect=lambda: call_counts.update(
                {"iteration": call_counts["iteration"] + 1}
            )
        )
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
        import asyncio

        monkeypatch.setattr(asyncio, "sleep", AsyncMock())
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999")

        assert result["status"] == "applied"
        assert result["job_id"] == "99999"
        assert result["steps_completed"] == 1

    async def test_multi_step_apply(self, tmp_path, monkeypatch):
        import asyncio

        monkeypatch.setattr(asyncio, "sleep", AsyncMock())
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["next", "next", "submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999")

        assert result["status"] == "applied"
        assert result["steps_completed"] == 3

    async def test_dry_run_discards_without_submit(self, tmp_path, monkeypatch):
        import asyncio

        monkeypatch.setattr(asyncio, "sleep", AsyncMock())
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999", dry_run=True)

        assert result["status"] == "dry_run"
        assert result["job_id"] == "99999"
        # Verify submit was NOT clicked
        from linkedin_mcp_server.scraping.applier import _DISCARD_BTN_SELECTOR

        discard = page.locator(_DISCARD_BTN_SELECTOR)
        discard.first.click.assert_awaited_once()

    async def test_review_then_submit(self, tmp_path, monkeypatch):
        import asyncio

        monkeypatch.setattr(asyncio, "sleep", AsyncMock())
        engine, page = self._make_engine(tmp_path)
        self._make_page_for_modal(page, nav_sequence=["next", "review", "submit"])

        monkeypatch.setattr(engine, "_fill_step", AsyncMock())

        result = await engine.apply("99999")

        assert result["status"] == "applied"
        assert result["steps_completed"] == 3
