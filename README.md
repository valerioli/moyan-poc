# Moyan

A bilingual portfolio and working review desk for advanced membrane materials. The application follows a proposal from intake through technical review, trials and acceptance. A five-stage overview stays consistent across projects. The service steps within a project can change as evidence arrives.

[Public preview](https://membrane.cvunicorn.com) · [Design and mobile behavior](DESIGN.md)

## Run a private sample

Use Python 3.13. On Windows, open `Start.cmd`. For a manual install, run the following in a virtual environment.

```sh
python -m pip install -r portal/requirements.txt
python -B start.py
```

The public portfolio has separate **Sign up** and **Sign in** actions. Applicants register by SMS and can optionally set a password. Returning applicants use SMS, a mobile number and password, or their existing username and password. Signing in never creates an account. Center staff and reviewers use a username and password. The direct links are `/#register`, `/#login` and `/#staff`.

The app listens on `http://127.0.0.1:18579/#experience`. First launch generates four random sign-ins and fictional projects. Keep `.private/accounts.html` and the entire `.private` directory on your own machine. Use separate browser profiles to work as an applicant, center operator, technical expert and investment reviewer at the same time. Stop with Ctrl+C. Restarting reuses the directory. A second computer with its own installation gets an independent workspace.

## Try the workflow

1. Browse the portfolio and switch between Chinese and English. Authenticated applicants see their own projects.
2. In the applicant account, create a project and upload fictional evidence. Check the 24 registration fields and source pages. Selecting the not-yet-incorporated option clears eight company fields. A submission requires the other 16 fields, at least one attachment, and an explicit confirmation. Only this account can optionally enable simulated consent. Save a draft and verify that the center cannot see it.
3. Confirm the application and submit. In a separate center session, open that submission in the pending queue. Inspect the evidence, market assumptions and risks, then download a separate annotated report.
4. Assign technical and investment reviewers, configure milestones, and request additional material when needed. Follow the [acceptance walkthrough](docs/review-flow.md) to check consent, reviewer access and publication separately.

## What the screening desk measures

The applicant receives a private intake checklist. Eight search topics help locate material in a proposal without assigning a grade. Staff see a V3.1 review with five or six dimensions according to track. A self-report alone is capped at seven out of ten for an individual dimension. Unresolved evidence stays unknown. A panel total requires all three independent reviews and satisfied eligibility checks. Simulation controls are outside the decision workflow.

### Evidence review

After reading the source pages, staff can inspect the proposed public search terms and start a background task. The server checks access again when returning a file, report or notification. Each task is tied to the submission and its attachment fingerprints. Searches, public originals and locally generated mail files stay in the private data directory. Protect it with local access controls and disk encryption. Never add a live data directory to this repository.

- Set `MOYAN_SERVER_PARSE=1` to explicitly require the server path for supported uploads. The browser uses the server's advertised parsers by default. OCR needs the Simplified Chinese and English Tesseract language data. Check image-only pages and handwritten labels manually.
- Set `MOYAN_RESEARCH_PUBLIC=1` to enable staff-confirmed public lookups. A missing result, a rate limit and an unverified claim are distinct outcomes. Archived sources count as leads until a fact is matched to the project.
- `MOYAN_RESEARCH_CATALOG` optionally points to a private directory of original reference documents and metadata. An installation without it cannot reproduce all benchmarks. `MOYAN_PATENT_PDF_INDEX` optionally points to a vetted public document index. A publication does not establish current patent ownership or freedom to operate.
- Commercial searches are off by default. Enabling a connector also requires its credentials and an approved search scope. See `portal/research_sources.py` for the per-provider switches. Hosted cross-checks are off by default. Set `MOYAN_RESEARCH_SYNTHESIS=1` and `MOYAN_SERVER_PARSE=1` on a trusted backend, configure the provider, and set `MOYAN_SYNTHESIS_BP_SHA256` to the comma-separated SHA-256 hashes of explicitly cleared synthetic proposals. Only a single matching BP with no internal attachments or company or people queries is eligible. A staff reviewer must opt in for that job. Cross-checks cite BP pages and public document identifiers. They never alter scores.
- The inbox stores job notifications independently of an open browser. Desktop alerts require browser permission and a running page. Mail previews are generated locally. Outbound SMTP requires explicit enablement, TLS and an allowlisted recipient. Set `MOYAN_RESEARCH_ORIGIN` to the trusted HTTPS origin used in the notification links.
- Staff audit reports are generated on the server. Windows font defaults can be replaced using `MOYAN_PDF_FONT`, `MOYAN_PDF_BOLD` and `MOYAN_PDF_EXTRA`. Use fonts licensed for embedding.

For a single education check, staff request consent for the current submission. The applicant may approve or decline. Staff open the official CHSI form after approval. Enter certificate numbers and verification codes only on that site. Opening it never records a pass. A manual result may remain unresolved and can be revisited while consent is active. Older in-person consent does not grant this scope. Credit and criminal-record examples in the simulation are fictional.

TAM, SAM and SOM use compatible scopes, prices, demand and available capacity where possible. The worksheet identifies assumptions and conflicts. Every estimate needs review. The editable project field preserves existing text. A screening report can include the first 160 pages of the latest ten BP attachments.

## Architecture and external services

- `portal/` holds the browser UI, local document extraction, application services and a SQLite database adapter. Runtime data and keys stay outside the published tree. The local file limit is 25 MiB. Use small files on phones.
- `portal/knowledge/` is a collection of bilingual public reference notes with original links. Open this directory in a Markdown reader or Obsidian. Public references and social graph leads require independent review.
- The optional literature lookup uses fixed topic terms with Europe PMC, Crossref and OpenAIRE. Set `MOYAN_LITERATURE=0` for offline use. Provider outages leave the local reference collection available.
- General chat and automatic screening use the worker settings `MOYAN_AI=1`, `GONKA_API_KEY` and `GONKA_MODEL`. Public chat also requires experience mode and `MOYAN_VISITOR_AI=1`. Only the question and recent dialogue are shared from the user. Keep sensitive information out of chat. The bilingual question library remains available offline. Screening uses topic labels, evidence flags and public notes.
- By default each worker allows four requests per user per minute and 24 per rolling day, including up to 12 visitor requests. Set `MOYAN_CHAT_UNLIMITED=1` on the worker to remove all three limits for interactive chat. This includes public visitors when enabled. Provider charges and service limits still apply. Automatic screening retains its own limits. Reading a pending answer never starts another generation.
- `app/` is a standalone Next.js gateway. Build with Node 24, `npm ci` and `npm run build`. A working remote preview requires a separately provisioned outbound worker, a matching verification key in `MOYAN_RELAY_PUBLIC` and an exact host match. The hosted preview depends on an online workstation. Use synthetic material and limit each hosted upload to 20 MiB. The client transfers large files in 2 MiB parts and checks the original digest on download. SMS requires an operator-managed provider.
- Public source excludes private projects, supplied case studies, competition files, accounts, model weights, deployment credentials and SMS configuration. The packaged sample cannot retrieve a person's academic or credit record.

## Verification

Run `python -B -m unittest discover -s portal -p "test_*.py"`. For browser tests install the Node dependencies and Chromium with `npx playwright install chromium`. Run `python -B tests/flow.py` for an isolated sample upload, `python -B tests/flow.py --desk` for the four-account handoff, and `node tests/home.cjs` with `MOYAN_URL` pointing to your running site. `BROWSER_EXE` optionally selects a local Chromium binary.

## Licensing

Original application code is available under the MIT license. Third-party components retain their original terms. See the notices in `web/` and `portal/inference/`. The public links in the research index point to independent publishers. No rights to their source documents are granted.
