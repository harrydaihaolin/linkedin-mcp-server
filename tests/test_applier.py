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
        value, source = engine._match_profile_bool("Are you authorized to work in the US?")
        assert value == "No"
        assert source == "profile"

    def test_match_bool_no_match_returns_none(self):
        engine = self._make_engine()
        value, source = engine._match_profile_bool("Describe yourself")
        assert value is None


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
