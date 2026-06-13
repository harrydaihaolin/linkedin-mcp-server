# Design: `apply_to_job` MCP Tool

**Date:** 2026-06-13
**Status:** Approved

## Overview

Add an `apply_to_job` tool to the existing LinkedIn MCP server that uses the authenticated Patchright browser session to fill out and submit LinkedIn Easy Apply forms. Unanswerable form questions are resolved via MCP sampling (`ctx.sample()`), passing the question to the LLM mid-call. A `dry_run` mode previews the form without submitting.

Inspired by [GodsScion/Auto_job_applier_linkedIn](https://github.com/GodsScion/Auto_job_applier_linkedIn) — the logic is ported natively into the MCP server's browser session rather than wrapped as a subprocess.

## Architecture

Three new files, one modification:

| File | Purpose |
|------|---------|
| `linkedin_mcp_server/tools/apply_profile.py` | Pydantic `ApplyProfile` model |
| `linkedin_mcp_server/scraping/applier.py` | `ApplyEngine` — owns the Easy Apply modal loop |
| `linkedin_mcp_server/tools/job.py` | Register `apply_to_job` tool (modification) |
| `tests/test_applier.py` | Unit tests for `ApplyEngine` with mocked page + ctx |

The layering follows the existing pattern: tool → scraping engine → Patchright `Page`. The `ApplyEngine` is analogous to `LinkedInExtractor` but for write actions.

## Components

### `ApplyProfile` (`tools/apply_profile.py`)

Pydantic model. Only `resume_path` is required; all other fields are optional and fall back to LLM sampling when absent.

```python
class ApplyProfile(BaseModel):
    # Resume
    resume_path: str                          # required — path to PDF

    # Personal
    first_name: str | None = None
    last_name: str | None = None
    phone_number: str | None = None
    street: str | None = None
    city: str | None = None
    state: str | None = None
    zipcode: str | None = None
    country: str | None = None

    # Professional
    linkedin_headline: str | None = None
    linkedin_summary: str | None = None
    cover_letter: str | None = None

    # Job answers
    years_of_experience: dict[str, int] = {}  # {"Python": 5, "Java": 3}
    desired_salary: int | None = None
    current_ctc: int | None = None
    notice_period_days: int | None = None

    # Eligibility
    requires_visa_sponsorship: bool | None = None
    authorized_to_work: bool | None = None
    us_citizen_or_gc: bool | None = None

    # EEO (always optional)
    gender: str | None = None
    ethnicity: str | None = None
    disability_status: str | None = None
    veteran_status: str | None = None
```

### `ApplyEngine` (`scraping/applier.py`)

```python
class ApplyEngine:
    def __init__(self, page: Page, ctx: Context, profile: ApplyProfile): ...
    async def apply(self, job_id: str, *, dry_run: bool = False) -> dict[str, Any]: ...
```

#### Modal flow

```
navigate to /jobs/view/{job_id}/
  → find & click Easy Apply button
      if not found → return {status: "not_easy_apply"}
    → modal opens [role="dialog"]
      → for each step:
          detect all form fields
          for each field:
            keyword-match label → profile value
            if no match → ctx.sample() for LLM answer
            fill field by type
          click Next / Review
      → on Review screen:
          dry_run=True  → collect summary, click Discard, return {status: "dry_run"}
          dry_run=False → click Submit, return {status: "applied"}
```

#### Field type handlers

All selectors follow CLAUDE.md scraping rules: `aria-label`, `label[for]`, structural counts, attribute presence. No class names.

| Field type | Detection selector | Fill method |
|-----------|-------------------|-------------|
| File upload | `input[type="file"]` | `input.set_input_files(resume_path)` |
| Text / number / email / tel | `input[type="text\|number\|email\|tel"]` | keyword match on `label` → profile value |
| Select / listbox | `select`, `[role="listbox"]` | option text fuzzy-match |
| Radio | `input[type="radio"]` + associated `label` | yes/no/value match |
| Textarea | `textarea` | cover letter / summary / LLM sampling |
| Checkbox | `input[type="checkbox"]` | check if unchecked |

#### LLM sampling fallback

When no profile field matches a form label:

```python
answer = await ctx.sample(
    f'LinkedIn job application question.\n'
    f'Job: {job_title} at {company}\n'
    f'Question: "{label}"\n'
    f'Answer briefly and professionally:'
)
```

The answer is filled into the field, and the exchange is recorded in `questions_answered` with `"source": "llm_sampling"`.

### `apply_to_job` tool (`tools/job.py`)

```python
@mcp.tool(
    timeout=tool_timeout,
    title="Apply to Job",
    annotations={"destructiveHint": True},
    tags={"job", "apply"},
    exclude_args=["extractor"],
)
async def apply_to_job(
    job_id: str,
    profile: ApplyProfile,
    ctx: Context,
    dry_run: bool = False,
    extractor: Any | None = None,
) -> dict[str, Any]:
    """
    Apply to a LinkedIn Easy Apply job.

    Args:
        job_id: LinkedIn job ID (from search_jobs)
        profile: Applicant profile and pre-filled answers
        dry_run: If True, walks through the form and returns a preview
                 without submitting.
    """
```

`destructiveHint: True` signals to MCP clients that this tool has irreversible side effects (submitting an application).

## Return Shape

```python
{
    "status": "applied" | "dry_run" | "not_easy_apply",
    "job_id": "4252026496",
    "url": "https://www.linkedin.com/jobs/view/4252026496/",
    "steps_completed": 3,
    "questions_answered": [
        {"field": "Phone number", "answer": "555-1234", "source": "profile"},
        {"field": "Years of experience with Python", "answer": "5", "source": "profile"},
        {"field": "Cover letter", "answer": "...", "source": "llm_sampling"},
    ]
}
```

## Error Handling

| Condition | Behaviour |
|-----------|-----------|
| No Easy Apply button | Return `{status: "not_easy_apply"}` |
| `AuthenticationError` | Same re-login flow as existing tools |
| Modal closes unexpectedly | Raise `LinkedInScraperException` |
| File not found at `resume_path` | Raise `ValueError` before navigating |
| `ctx.sample()` returns empty | Use empty string, log warning, continue |

## Testing

`tests/test_applier.py` unit tests mock the Patchright `Page` and `fastmcp.Context`. Cover:

- Each field type handler in isolation (file upload, text, select, radio, textarea, checkbox)
- Profile keyword matching (exact match, partial match, no match → sampling)
- `dry_run=True` exits without submitting
- `not_easy_apply` path when button is absent
- Multi-step modal (Next → Next → Review → Submit)

## Intended Usage Pattern

```
search_jobs(keywords="software engineer", easy_apply=True, location="Remote")
  → job_ids: ["4252026496", ...]

get_job_details(job_id="4252026496")
  → review fit

apply_to_job(
    job_id="4252026496",
    profile={resume_path: "~/resume.pdf", phone_number: "555-1234", ...},
    dry_run=True   # preview first
)
  → review questions_answered

apply_to_job(..., dry_run=False)  # submit for real
```

## Constraints

- Requires a LinkedIn account with Easy Apply enabled
- Only works with jobs that have the Easy Apply button (not external apply)
- Long-form text answers (cover letter, summaries) are limited by LLM sampling token budget
- `ctx.sample()` requires the MCP client to support the `sampling` capability
