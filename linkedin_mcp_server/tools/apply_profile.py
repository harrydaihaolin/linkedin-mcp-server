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
