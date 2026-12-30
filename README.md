# Moyan

A bilingual portfolio and working review desk for advanced membrane materials. The application follows a proposal from intake through technical review, trials and acceptance. A five-stage overview stays consistent across projects. The service steps within a project can change as evidence arrives.

[Public preview](https://membrane.cvunicorn.com) · [Design and mobile behavior](DESIGN.md)

## Run a private sample

Use Python 3.13. On Windows, open `Start.cmd`. For a manual install, run the following in a virtual environment.

```sh
python -m pip install -r portal/requirements.txt
python -B start.py
```

The app listens on `http://127.0.0.1:18579/#experience`. First launch generates four random sign-ins and fictional projects. Keep `.private/accounts.html` and the entire `.private` directory on your own machine. Use separate browser profiles to work as an applicant, center operator, technical expert and investment reviewer at the same time. Stop with Ctrl+C. Restarting reuses the directory. A second computer with its own installation gets an independent workspace.

## Try the workflow

1. Browse the portfolio and switch between Chinese and English. Authenticated applicants see their own projects.
2. Create an application and upload a small synthetic PDF or image. Check the extracted project and team fields. Open a source page to compare the transcription.
3. Expand the market estimates, their assumptions, page notes and associated research. Export the review as a separate PDF. The original remains intact.
4. Assign a reviewer from the center account. Configure milestones, request supplemental information and track responses from the applicant account. Internal notes and publication are separate decisions.

## What the screening desk measures

Eight groups cover the team, technical claims, test conditions, scaling, IP, customers, market scope and economics. Each detected claim contributes 50 points or 100 for a nearby quantitative clue. The displayed average excludes missing groups. Coverage is displayed separately. Specificity is a reading aid. It does not establish accuracy, identity, creditworthiness or probability of success. Decisions stay with the reviewers.

TAM, SAM and SOM use compatible scopes, prices, demand and available capacity where possible. The worksheet identifies assumptions and conflicts. Every estimate needs review. The editable project field preserves existing text. A screening report can include the first 160 pages of the latest ten BP attachments.

## Architecture and external services

- `portal/` holds the browser UI, local document extraction, application services and a SQLite database adapter. Runtime data and keys stay outside the published tree. The local file limit is 25 MiB. Use small files on phones.
- `portal/knowledge/` is a collection of bilingual public reference notes with original links. Open this directory in a Markdown reader or Obsidian. Public references and social graph leads require independent review.
- The optional literature lookup uses fixed topic terms with Europe PMC and Crossref. Set `MOYAN_LITERATURE=0` for offline use. Provider outages leave the local reference collection available.
- General chat and a bounded screening suggestion can use a server-side model. Set `MOYAN_AI=1`, `GONKA_API_KEY` and `GONKA_MODEL` only on your own worker. General chat forwards the question and recent conversation text. Keep sensitive information out of chat. The automatic suggestion uses topic labels, evidence flags and public notes. Model calls can incur charges. Each worker allows four requests per user per minute and defaults to 24 per rolling day, in memory.
- `app/` is a standalone Next.js gateway. Build with Node 24, `npm ci` and `npm run build`. A working remote preview requires a separately provisioned outbound worker, a matching verification key in `MOYAN_RELAY_PUBLIC` and an exact host match. The hosted preview depends on an online workstation. Use synthetic material and stay below 3 MB per upload. SMS requires an operator-managed provider.
- Public source excludes private projects, supplied case studies, competition files, accounts, model weights, deployment credentials and SMS configuration. The packaged sample cannot retrieve a person's academic or credit record.

## Verification

Run `python -B -m unittest discover -s portal -p "test_*.py"`. For browser tests install the Node dependencies and Chromium with `npx playwright install chromium`. Run `python -B tests/flow.py` for an isolated sample upload and `node tests/home.cjs` with `MOYAN_URL` pointing to your running site. `BROWSER_EXE` optionally selects a local Chromium binary.

## Licensing

Original application code is available under the MIT license. Third-party components retain their original terms. See the notices in `web/` and `portal/inference/`. The public links in the research index point to independent publishers. No rights to their source documents are granted.
