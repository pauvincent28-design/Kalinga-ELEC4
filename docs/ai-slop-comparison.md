# AI slop vs engineered comparison (your group completes this)

The course requires an honest before-and-after comparison. Only your group can produce the "before".

1. Generate a first version of the dashboard or claim form with one short prompt and keep it **as is** in `ai-slop/` (a folder or a branch). Do not deploy it.
2. Take screenshots of both versions at the same sizes (desktop and phone) and save them in `static/compare/` as
   `before-desktop.png`, `after-desktop.png`, `before-phone.png`, `after-phone.png`. The `/compare` page shows them.
3. Run your unit tests against both versions and record which ones the first draft fails.
4. Fill the left column of the table on the `/compare` page and in the README with what you actually observed.

| Area | First AI draft (write what you saw) | Engineered version |
| --- | --- | --- |
| Code structure | | Models, routes, services and a pipeline package are separate modules |
| Readability | | Small functions with docstrings, one class per pipeline stage |
| Validation | | Server-side checks in the models for every form and API call |
| Error handling | | Custom exceptions, friendly messages, JSON error format for /api |
| Security | | Hashed passwords, CSRF tokens, role checks, parameterized SQL, audit log |
| Accessibility | | Visible labels, error summaries, skip link, focus outlines, icon plus text badges |
| Responsiveness | | Mobile menu, scrolling tables, print styles |
| Performance | | Counts worked out in SQL, cached external API answers |
| Tests | | 120 unittest tests, external APIs mocked |
| Documentation | | README, architecture page, pipeline diagram, endpoint table |
