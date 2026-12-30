# Review walkthrough

Use fictional files and independent browser sessions. Never send identity documents, personal reports, credentials, private investment terms or production customer records.

| Session | Action | Expected result |
| --- | --- | --- |
| Applicant | Create a project and upload a form or BP. Check all 24 fields, source pages and enclosures. A team without a company can explicitly waive eight corporate fields. Incomplete entries remain drafts. | No operator can see the draft. Ambiguous fields remain editable. |
| Applicant | Optionally select simulated consent after attaching a BP. | The action belongs to the owner. It cannot initiate a personal lookup. Submission also works without it. |
| Applicant and center | Confirm submission, then open the same project from the pending queue. | The operator reviews the submitted version. A second upload is unnecessary. |
| Center | Inspect the eight factors, open a quoted page and export a report. | The untouched original and the separate report remain distinguishable. Missing team or market evidence triggers follow-up. |
| Center and applicant | Try a fictional scenario, then withdraw the simulation from the applicant account. | The scenario panel disappears on synchronization. No simulated personal information enters the baseline or the export. |
| Center and applicant | Request one necessary verification with its purpose. Decline or withdraw it as the applicant. | Only the individual can consent. A missing response is never treated as a negative record. |
| Reviewers | Compare assigned projects and file scopes, then reassign one project. | A reviewer cannot open another project by guessing its ID. Technical review does not include the investment workspace. |
| Center | Change validation activities for a project's needs. | Review, testing, piloting and commercialization can use different service milestones. Completion does not imply funding. |
| Investment reviewer | Open aftercare and fundraising for an assigned project. | Figures and contacts are illustrative. They remain separate from original material and public content. |
| Applicant and center | Finish the fifth stage, propose a public profile, then approve it. | Only the approved profile can join the public gallery. Original files, internal comments and personal verification stay private. |

## Interpreting the baseline

A complete dossier may earn a high score even when every claim remains self-reported. Inspect underlying test conditions, commercial commitments, IP and team roles before deciding. At least five dimensions including team, technology and either markets or customers are required for a grade. A critical contradiction in technology, validation or ownership blocks a favorable grade. An A requires 75 points, at least seven dimensions, adequate validation and no adverse signals. The normal B threshold is 45. Insufficient material is a request for evidence, not a rejection.

## Reproducing the automated checks

Use `python -B -m unittest discover -s portal -p "test_*.py"` and `python -B tests/flow.py --desk`. Set `MOYAN_AI=0` and `MOYAN_LITERATURE=0` for an isolated run. Browser checks require the Node dependencies and a Chromium installation. The normal and desk browser flows share a loopback port, so run them sequentially.
