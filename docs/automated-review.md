# Document-driven review

The project owner uploads originals, reviews suggested values and confirms submission. The server requires the intake fields, except for the eight company fields when the team explicitly declares that it has not incorporated. The client keeps manual edits. A document containing multiple competing applicants is never used as a single registration. The owner can supply supplementary materials.

## Operating the workspace

- Projects shows all five service stages. Review queue focuses on submitted work awaiting a decision. Stage reports opens the working paper for a selected record.
- The first paint uses the existing authorized list entry. One same-session response provides the current project, file metadata, permits and publication state. Actions use the new revision. Page extraction and research are independent of navigation.
- Upload logs and other private evidence using the internal file type. It is the default for the center and is hidden from applicants and experts. Delivery of technical or market reports is explicit.
- Each assigned expert sees a scoped draft and can modify their own marks. A saved opinion, an independent ballot and an intake grade are separate events. Applicant changes create a new review revision. Released reports and approvals remain human actions.
- A technical, industry and investment specialist use separate authenticated accounts. The two assignment slots can be rotated to collect the third independent opinion. A later vote supersedes the same specialty's previous vote for that revision. A reassigned reviewer loses interactive access.
- Open the project checks tab to request a specific check. Consent is per person and per purpose. No report is fetched merely by granting consent. Simulations never sign a ballot or create verification records.

## Interpretation

Rules V3.1 determine intake eligibility and the two scoring tracks. The rule engine uses conservative lower bounds when it has matching evidence. Missing dimensions are unscored. Per-dimension rounding follows the single-review workbook and is applied consistently to both tracks. The official panel result requires all three reviewers and eligibility. The existing eight-dimension research model is supplemental. The remaining stages show evidence coverage, not invented official weights or approval percentages.

The optional local archive is not included in the distribution. For staff only, an exact original application document, a matching organization and a confirmed submission are required before checking the local competition archive. Sources are looked up again on each request. A registered representative, controller, project member, inventor and current patent holder can be different people. Employment or ownership alone does not establish a license.

## Verification

Use the project's existing Python runtime and browser test dependencies. Run the following from the repository root with outbound AI and literature search disabled during tests.

- python -B -m unittest discover -s portal
- node tests/intake-extract.cjs
- python -B tests/flow.py
- python -B tests/flow.py --desk
- python -B tests/flow.py --transfer

The optional original-document integration scenario is strictly local. The ordinary tests use disposable databases and synthetic data.
