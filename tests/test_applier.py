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
