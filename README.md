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
2. In the applicant account, create a project and upload fictional evidence. Check the 24 registration fields and source pages. Selecting the not-yet-incorporated option clears eight company fields. A submission requires the other 16 fields, at least one attachment, and an explicit confirmation. Only this account can optionally enable simulated consent. Save a draft and verify that the center cannot see it.
3. Confirm the application and submit. In a separate center session, open that submission in the pending queue. Inspect the evidence, market assumptions and risks, then download a separate annotated report.
4. Assign technical and investment reviewers, configure milestones, and request additional material when needed. Follow the [acceptance walkthrough](docs/review-flow.md) to check consent, reviewer access and publication separately.

## What the screening desk measures

Eight groups cover the team, technical claims, test conditions, scaling, IP, customers, market scope and economics. A local rules engine assigns an evidence level from 0 to 4 per group, with respective maximum weights of 16, 18, 14, 10, 8, 14, 12 and 8 points. A missing group is marked unknown and earns no points. If all eight are missing there is no score. Coverage and critical counterevidence constrain the recommendation independently of points. Self-reported facts still require verification. The result measures support in the application and cannot establish identity, creditworthiness or the probability of success.

The center's optional what-if panel uses fictional inputs and session-scoped parameters. Its multipliers are illustrative, without empirical or official standing. They never change the baseline report, verified records, funding or access. Personal verification has a separate request and consent workflow. Aftercare and fundraising views use illustrative financial data.

Stage reports use the applicable five- or six-dimension review rubric. The eight-part screening remains separate. In both views select a dimension to inspect its supporting materials. PDF export uses the same chart geometry and retains a searchable appendix. Detail charts locate mentions, including missing evidence, without adding new scoring coefficients.

For a single education check, staff request consent for the current submission. The applicant may approve or decline. Staff open the official CHSI form after approval. Enter certificate numbers and verification codes only on that site. Opening it never records a pass. A manual result may remain unresolved and can be revisited while consent is active. Older in-person consent does not grant this scope. Credit and criminal-record examples in the simulation are fictional.

TAM, SAM and SOM use compatible scopes, prices, demand and available capacity where possible. The worksheet identifies assumptions and conflicts. Every estimate needs review. The editable project field preserves existing text. A screening report can include the first 160 pages of the latest ten BP attachments.

## Architecture and external services

- `portal/` holds the browser UI, local document extraction, application services and a SQLite database adapter. Runtime data and keys stay outside the published tree. The local file limit is 25 MiB. Use small files on phones.
- `portal/knowledge/` is a collection of bilingual public reference notes with original links. Open this directory in a Markdown reader or Obsidian. Public references and social graph leads require independent review.
- The optional literature lookup uses fixed topic terms with Europe PMC, Crossref and OpenAIRE. Set `MOYAN_LITERATURE=0` for offline use. Provider outages leave the local reference collection available.
- General chat and a bounded screening suggestion can use a server-side model. Public Q&A requires both experience mode and explicit `MOYAN_VISITOR_AI=1`. It only accepts general dialogue, draws from the worker's budget with a 12-call visitor ceiling per rolling day, and cannot use private material. The bilingual question library remains available offline. Set `MOYAN_AI=1`, `GONKA_API_KEY` and `GONKA_MODEL` only on your own worker. General chat forwards the question and recent conversation text. Keep sensitive information out of chat. The automatic suggestion uses topic labels, evidence flags and public notes. Model calls can incur charges. Each worker allows four requests per user per minute and defaults to 24 per rolling day, in memory.
- `app/` is a standalone Next.js gateway. Build with Node 24, `npm ci` and `npm run build`. A working remote preview requires a separately provisioned outbound worker, a matching verification key in `MOYAN_RELAY_PUBLIC` and an exact host match. The hosted preview depends on an online workstation. Use synthetic material and limit each hosted upload to 20 MiB. The client transfers large files in 2 MiB parts and checks the original digest on download. SMS requires an operator-managed provider.
- Public source excludes private projects, supplied case studies, competition files, accounts, model weights, deployment credentials and SMS configuration. The packaged sample cannot retrieve a person's academic or credit record.

## Verification

Run `python -B -m unittest discover -s portal -p "test_*.py"`. For browser tests install the Node dependencies and Chromium with `npx playwright install chromium`. Run `python -B tests/flow.py` for an isolated sample upload, `python -B tests/flow.py --desk` for the four-account handoff, and `node tests/home.cjs` with `MOYAN_URL` pointing to your running site. `BROWSER_EXE` optionally selects a local Chromium binary.

## Licensing

Original application code is available under the MIT license. Third-party components retain their original terms. See the notices in `web/` and `portal/inference/`. The public links in the research index point to independent publishers. No rights to their source documents are granted.
