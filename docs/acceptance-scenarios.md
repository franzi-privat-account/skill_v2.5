# Portal acceptance scenarios

Status: draft 1, 26 Nov 2026. Source: the HTML prototype (`avb-goae-portal.html`), the real sample AVB
(`Beispiel/Pfefferminzia_AVB.docx`) and the decisions D1 to D4.

How to use this file

- Every scenario has a unique ID like `AC-REV-03`. The ID appears in the name or docstring of each test that covers it.
- "Client" is the insurer's user (ERGO in the prototype). "Consultant" is the Capgemini user. "System" is a background job.
- A scenario marked **[prototype gap]** describes behaviour the prototype fakes or gets wrong. **[real AVB]** marks a
  rule that comes from the sample AVB and not from the prototype.
- Decisions that shape this catalogue: sign-in with email and password (D2), `.docx` only for every upload (D3, confirmed), SQLite now and
  PostgreSQL later (D4), everything missing in the prototype is out of scope but the old Streamlit code stays in the repository (D1).

Review unit (important): the prototype treats one numbered clause as one reviewable item. In the sample AVB clause 2.1
spans 78 text blocks and the same GoÄ sentence occurs three times (clause 2.1 once, clause 4.1 twice). The reviewable
unit is therefore a **finding**: one proposed change anchored at one place inside a clause. A clause can hold several findings.

---

## AUTH: sign-in with email and password

**AC-AUTH-01 Sign in.** Given an active user, when the email and password are correct, then a session is created and `GET /me` returns the user's name, role and organisation.

**AC-AUTH-02 No account enumeration.** Given an unknown email or a wrong password, when the user signs in, then the response and its timing class are identical for both cases and say only that the credentials were not accepted.

**AC-AUTH-03 Password storage.** Given any stored user, then only a salted, slow hash is stored, never the password, and a password is never written to a log or returned by any endpoint.

**AC-AUTH-04 Throttling.** Given five failed sign-ins for one email within ten minutes, when a sixth attempt arrives, then it is rejected without checking the password until the window has passed.

**AC-AUTH-05 Sign out.** Given a signed-in user, when the user signs out, then the session is invalid immediately and protected endpoints answer 401.

**AC-AUTH-06 Deactivated user.** Given a deactivated user, then sign-in fails and every existing session of that user stops working.

**AC-AUTH-07 Create and invite users.** [prototype gap] Given a consultant administrator, when a user is created for an organisation, then the user receives a one-time link to set a password, and the link expires and works once.

## ACCESS: who may see and do what

**AC-ACCESS-01 Organisation isolation.** Given a case of organisation A, when a user of organisation B lists, reads, changes or downloads it, then the answer is "not found" and nothing is leaked.

**AC-ACCESS-02 Consultant visibility.** Given draft and submitted cases, then consultants see submitted cases and never drafts.

**AC-ACCESS-03 Role actions.** Given a client user, when the user calls a consultant-only action (start analysis, release, answer a question, admin), then the answer is 403. The same holds for a consultant calling a client-only action.

**AC-ACCESS-04 Unauthenticated.** Given no session, then every endpoint except sign-in and the health check answers 401.

## CASE: lifecycle

**AC-CASE-01 Allowed transitions only.** Given the seven statuses (draft, submitted, analysing, analysed, released, in review, closed), then only the transitions in the lifecycle table are possible, only for the listed roles. Every other combination of status, action and role is rejected.

**AC-CASE-02 Reading never changes state.** [prototype gap] Given a released case, when the client opens the review, then nothing changes. A separate, idempotent "start review" action moves the case to "in review".

**AC-CASE-03 Status as the user sees it.** Given the statuses submitted, analysing and analysed, then the client sees one status "with consultant" while the consultant sees all three.

**AC-CASE-04 Needs my action.** Given a list of cases, then the client's "needs action" filter shows drafts, released and in-review cases, and the consultant's shows submitted, analysed and cases with an unanswered question.

**AC-CASE-05 Timeline and audit.** Given any transition, then the time and the acting user are stored, and the case timeline shows submitted, analysed, released, review started and closed with their dates.

## DRAFT: creating and submitting

**AC-DRAFT-01 New draft.** Given a client, when "new case" is used, then a draft with a sequential case number and a default title is created and is visible only to that client's organisation.

**AC-DRAFT-02 Only .docx.** Given a file, when it is uploaded, then it is accepted only if it is a readable Word document (`.docx`, checked by content and not just by name) of at most 25 MB. A `.doc`, `.pdf`, any other type, a larger file or a corrupt file is rejected with a message that says what to do ("save as .docx").

**AC-DRAFT-03 Several files.** Given several files at once, then each is checked on its own, and valid files are kept when others are rejected.

**AC-DRAFT-04 Autosave.** Given a draft, when title, files or requirements change, then each change is saved by itself and a reload shows the same state.

**AC-DRAFT-05 Empty drafts.** Given a draft without files and requirements, when the user leaves it, then it is removed. A draft with content is kept in the list.

**AC-DRAFT-06 Delete a draft.** Given a draft, when the user deletes it, then the case and its stored files are removed. Submitted cases cannot be deleted.

**AC-DRAFT-07 Submit rules.** Given a draft, when it is submitted, then it needs a non-empty title and at least one readable file. After submission files and requirements can no longer be changed.

**AC-DRAFT-08 Submit notifies.** Given a submission, then a notification for the consultants is queued (see NOTIF).

## REQ: requirements ("Vorgaben")

**AC-REQ-01 Roles.** Given a requirement, then it has exactly one role: style, glossary (old to new), sample clauses, protected clauses or background knowledge.

**AC-REQ-02 Kinds and limits.** Given a requirement, then it is typed text or a `.docx` file up to 5 MB. Any other file type (`.xlsx`, `.csv`, `.txt`, `.pdf`) is rejected for now; glossaries are written as text or as a Word table.

**AC-REQ-03 Safe reading of files.** Given a Word file, then only visible body text and tables are read. Comments, tracked deletions, hidden text and macros are ignored.

**AC-REQ-04 Glossary rules.** Given a glossary as text ("old → new" per line) or as a table with chosen columns, then the number of recognised rules is shown, and lines that are not rules are ignored.

**AC-REQ-05 Glossary-only findings.** Given a glossary term in a clause the GoÄ does not touch, then a finding is created, marked "requirement only", with no GoÄ source.

**AC-REQ-06 Protected clauses.** Given a protected clause the GoÄ does affect, then the proposal still follows the GoÄ and is flagged as a conflict with the requirement. A protected clause the GoÄ does not affect stays unchanged and is noted.

**AC-REQ-07 Instructions inside requirements.** Given a requirement text that tells the model to ignore rules, then the user sees a warning and the text is never passed to the model as an instruction.

**AC-REQ-08 Central requirements.** Given central requirements set by a consultant, then they apply to every analysis in addition to the case's own requirements. The list used is stored with the case, and later changes do not alter finished analyses.

**AC-REQ-09 Deactivate.** Given a requirement, when it is switched off, then it has no effect on the next analysis and stays in the list.

**AC-REQ-10 GoÄ first.** Given a requirement that contradicts the GoÄ, then the GoÄ wins and the finding shows the contradiction.

## STRUCT: reading the structure of an AVB

**AC-STRUCT-01 One text model.** [real AVB] Given a `.docx`, then the structure is built on exactly the text that the analysis receives, so every quoted excerpt can be located.

**AC-STRUCT-02 Sections and clauses.** [real AVB] Given typed numbering with a tab ("2.", "2.1", "2.1.1"), then sections, clauses and sub-clauses are found. A section heading may also be a number alone followed by its title in the next text block, which is what a table row produces.

**AC-STRUCT-03 Sequence rule.** [real AVB] Given a numbered list inside a clause, then it is not mistaken for a new section: a section number must be higher than the previous one, and a clause number must belong to the current section.

**AC-STRUCT-04 Titles.** [real AVB] Given a clause whose first line is a sentence, then a short title is derived from it. A short first line is used as it is.

**AC-STRUCT-05 Context.** Given a clause, then its section, its previous and next clause in the same section, and its full text can be shown.

**AC-STRUCT-06 Locating an excerpt.** [real AVB] Given an excerpt, then every occurrence is found with its clause and position, including the same wording occurring several times in one clause.

**AC-STRUCT-07 Unstructured documents.** Given a document without detectable numbering, then the whole text is one clause and the analysis still works. A warning tells the consultant that no structure was found.

**AC-STRUCT-08 Tolerance.** Given unusual numbering, then the reader never fails; what it cannot place becomes body text and a warning is recorded.

## ANA: analysis

**AC-ANA-01 Who starts.** Given a submitted case, when a consultant starts the analysis, then it runs. A client cannot start it.

**AC-ANA-02 Key required.** Given no working API key is configured, then the start is refused with a message for the consultant, and the case stays submitted.

**AC-ANA-03 Per-document stages.** Given a running analysis, then each document shows one stage: waiting, profiling, proposing, checking, done or failed. The portal does not show clause counts it cannot know.

**AC-ANA-04 One failure does not stop the rest.** [prototype gap] Given five documents of which one fails, then the other four finish, the case reaches "analysed", and the failed document can be retried alone.

**AC-ANA-05 Cancel.** Given a running analysis, when the consultant cancels, then the case returns to "submitted", files stay, and no partial results are visible to the client.

**AC-ANA-06 Survives a restart.** Given the server restarts during an analysis, then on start the unfinished documents are marked failed and can be retried. Finished documents keep their results.

**AC-ANA-07 Deterministic checks.** Given the model's proposals, then proposals whose quoted text is not found, that are empty, or that equal the original never reach the client. The consultant can see how many were dropped and why.

**AC-ANA-08 Reason and source come from data.** Given a finding, then its GoÄ source quote and reference are taken from the GoÄ database and the reference file, and the reason from the model. The client sees a hint that the source should be checked.

**AC-ANA-09 Cost and model.** Given a finished document, then model, tokens, duration and cost are stored.

**AC-ANA-10 No documents in logs by default.** Given the analysis log, then it follows the retention rule decided for D6.

## REL: release

**AC-REL-01 Release.** Given an analysed case, when the consultant releases it, then the case becomes "released" and the client is notified. Only consultants can release, only from "analysed".

**AC-REL-02 Preview.** Given an analysed case, then the consultant can preview exactly what the client will see, read-only.

**AC-REL-03 Documents without findings.** Given a document with no finding, then the client sees "no change needed". A failed document is listed as not analysed and is not part of the result.

## REV: review

**AC-REV-01 Overview.** Given a case in review, then the client sees the number of findings and the number decided, per document and in total.

**AC-REV-02 Filters and search.** Given findings, then they can be filtered by status and document, searched by text and clause number, and sorted with open ones first.

**AC-REV-03 Decisions.** Given an open finding, then the client can accept, reject, defer ("later") or rewrite it. A rewrite needs non-empty text.

**AC-REV-04 Undo.** Given a decided finding, then the decision can be reset to open.

**AC-REV-05 When decisions are allowed.** Given a case that is not "in review", or a closed document, then decisions are rejected by the server, not just hidden in the page.

**AC-REV-06 Counting.** Given decisions, then accepted, rewritten and rejected count as decided. Open and deferred count as open.

**AC-REV-07 Context.** Given a finding, then the client sees the text before and after the clause, can open the whole section, and sees the reason, the GoÄ source and the requirements that were applied.

**AC-REV-08 Several findings in one clause.** [real AVB] Given a clause with two findings, then both are listed separately and decided separately.

## PROP: applying a decision elsewhere

**AC-PROP-01 Offer.** Given a decision of accept or reject, then other open findings with identical text, in other documents or in the same document, are offered as targets. Deferring offers nothing.

**AC-PROP-02 Similar text.** Given findings with the same clause title but different wording, then they are offered separately, and each keeps its own proposal.

**AC-PROP-03 Rewrite.** Given a rewrite, then it can be applied only to findings whose original text is identical. Similar ones cannot be selected.

**AC-PROP-04 Server checks targets.** Given a request to apply a decision to a list of targets, then the server accepts a target only if it is open or was set earlier from the same source, and its document is not closed.

**AC-PROP-05 One step, one undo.** Given a decision applied to several targets, then it is saved in one step and one undo restores every target to what it was.

**AC-PROP-06 Twin hint.** Given an open finding identical to one already decided elsewhere, then the client is offered that decision directly.

**AC-PROP-07 Same wording in one document.** [real AVB] Given the GoÄ sentence occurring three times in one document, then the client can decide all three together or one by one, and the output respects each decision.

## Q: questions to the consultant

**AC-Q-01 Ask.** Given a finding in review, then the client can ask a question with non-empty text. The finding stays open.

**AC-Q-02 Consultant sees it.** Given an unanswered question, then the case shows a "needs action" marker for consultants and lists the question with the proposal.

**AC-Q-03 Answer.** Given a question, then only a consultant can answer, and the client sees the answer at the finding and in the case list.

**AC-Q-04 Follow-up.** Given an answered question, then the client can ask again, and the thread keeps its order.

**AC-Q-05 Notifications.** Given a question or an answer, then the other party is notified.

**AC-Q-06 In the Word file.** Given questions with answers, then they appear in the comment of the finding in the changes document.

## CLOSE: finishing

**AC-CLOSE-01 Close a document.** Given a document with open findings, when the client closes it, then the client must confirm, and the open findings stay unchanged in the result.

**AC-CLOSE-02 Close all ready.** Given several documents where every finding is decided, then they can be closed together.

**AC-CLOSE-03 Reopen.** Given a closed document, then it can be reopened until the case is closed. After that it cannot.

**AC-CLOSE-04 Close the case.** Given a case in review, then it can be closed only when every analysed document is closed. Failed documents do not block it.

**AC-CLOSE-05 Closed means closed.** Given a closed document or case, then decisions, questions and requirement changes are rejected by the server.

**AC-CLOSE-06 Inform.** Given a closed case, then the consultant is notified.

## OUT: files

**AC-OUT-01 Clean file.** Given a closed document, then the new AVB contains accepted and rewritten findings, leaves rejected and open ones unchanged, keeps the original layout, and is named `<name>_ENTWURF.docx`.

**AC-OUT-02 Changes file.** Given a closed document, then the changes document shows accepted and rewritten findings as tracked changes with a comment each: reason, GoÄ reference, applied requirements, question and answer.

**AC-OUT-03 Only closed documents.** Given a document that is not closed, then it cannot be downloaded. The ZIP contains exactly the closed documents.

**AC-OUT-04 No change documents.** Given a document without accepted findings, then the new AVB equals the original and no changes file is produced.

**AC-OUT-05 Opens in Word.** Given any output, then Word opens it without a repair prompt (checked structurally in tests: valid XML, valid relationships).

**AC-OUT-06 Per occurrence.** [real AVB] Given the same sentence three times with two accepted and one rejected, then exactly two are changed. This needs the export to work on one occurrence, not on every occurrence of an excerpt.

## ADMIN: consultant settings

**AC-ADMIN-01 Central requirements.** Given a consultant, then central requirements can be added, edited, switched off and removed, and saved automatically. Clients only see how many are active.

**AC-ADMIN-02 API key.** Given the key form, then a new key is checked with a real API call before it is stored, is shown only masked (last four characters), and can be changed or removed. It is never returned unmasked and never logged.

**AC-ADMIN-03 GoÄ versions.** Given a GoÄ text file, then it is parsed, a quality report is shown, and an administrator can activate it. New analyses use the active versions, running ones are unaffected.

**AC-ADMIN-04 Consultant only.** Given a client, then every admin endpoint answers 403.

## SEC: security

**AC-SEC-01 Escaping.** Given any text from documents, requirements or messages, then it is shown as text and never as markup, including inside the inline change markers.

**AC-SEC-02 CSRF.** Given a cookie session, then every state-changing request needs a valid CSRF token.

**AC-SEC-03 Upload safety.** Given an upload, then size, compression ratio and file count are limited, macros and external links are not carried into outputs, and the original file name is never used as a path.

**AC-SEC-04 Secrets in logs.** Given any log, then API keys, passwords, session tokens and one-time links do not appear.

**AC-SEC-05 Ids, not paths.** Given file access, then it goes only through ids owned by the caller's organisation.

**AC-SEC-06 Rate limits.** Given a burst of requests, then sign-in, upload and question endpoints are limited per user and per address.

**AC-SEC-07 Headers.** Given any page, then it is served with a strict content security policy. Fonts and scripts come from the server itself.

## NOTIF: notifications

**AC-NOTIF-01 Outbox.** Given an event (submit, release, question, answer, close), then one outbox entry per recipient is written in the same step as the event.

**AC-NOTIF-02 Delivery.** Given outbox entries, then a worker sends them, retries failures, and never sends the same entry twice.

**AC-NOTIF-03 No content.** Given a mail, then it carries no document text and no finding text, only the case number and a link.

## OPS: running it

**AC-OPS-01 One container.** Given the container, then it starts the web server, applies database migrations and answers a health check.

**AC-OPS-02 Database by setting.** Given a database URL, then SQLite is used in development and PostgreSQL in production without code changes.

**AC-OPS-03 Data location.** Given the container, then uploaded files and the database live on a mounted volume, so an upgrade keeps them.

## SVC: service layer

**AC-SVC-01 Runs without Streamlit.** Given the service (`goae.service`) with `streamlit` blocked from import, when a test runs analysis, checks and export with a fake analysis, then all three complete without error.

**AC-SVC-02 Analysis with validation.** Given a document, when it is analysed through the service, then it returns the analysis proposals for that document and marks each one as valid or rejected by the deterministic validation. A quote that was made up is rejected.

**AC-SVC-03 Checks.** Given the analysed documents, when the checks run through the service, then each document gets the coverage check (codes that are named but not addressed) and, if client requirements are active, the requirements check (requirements used, conflicts with the new GoÄ).

**AC-SVC-04 Export.** Given the selected proposals, when the export runs through the service, then it creates the Word files (tracked changes, style-true clean, style-true marked) and the change protocol. Each file opens with `python-docx` and contains the new wording or the clause reference.

**AC-SVC-05 UI uses the service.** Given the user interface (`goae.ui`), when its imports are checked (architecture test), then it no longer imports analysis, validation, check or export functions of the AVB pipeline directly from `goae.avb`, only through `goae.service`.

**AC-SVC-06 Golden test set.** Given a golden test set, when the service evaluates it, then each case is reported as passed or failed with reasons (minimum and maximum number of proposals, expected topics, factual contradictions), together with a total (passed, cost, duration). If a reference document is missing, the case is reported as not loadable and the other cases still run.
