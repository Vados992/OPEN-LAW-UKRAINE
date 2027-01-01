> Historical RC2 baseline. Follow [RC3](RC3.md) for all installation, authentication, browser storage, backup and deployment procedures.

# Open Law Ukraine 4.0 RC2

Design by Vadym Tsinderhoz · Engineering handover · 31 December 2026

This build implements a local transparency service using the original [80-page specification](../pilot/Open_Law_Ukraine_3.0_EN.pdf). It runs with PostgreSQL 16, Python 3.12 and a bundled Ukrainian web client. The pilot can still run independently. Its Python import now also works as a package. Its checksum list reflects that change. The release includes the data required to replay the reference cases without making public network requests. Container images, the Python runtime and the optional model are separate downloads.

## Start and verify

1. Extract the entire distribution to a local folder. Keep the seed directory intact. On Windows 11 run Start-Windows.cmd. Read the Windows, WSL and Docker prompts. On Linux or in WSL run ./start.sh --offline for a first test. The offline flag disables scheduled source requests after containers are available. It cannot supply missing Docker images. For normal refreshes restart with ./start.sh. Refer to [operations](OPERATIONS.md) for role keys, private questions and recovery.
2. Allow space for PostgreSQL, its write-ahead logs, raw responses, models and subsequent versions. Plan at least 10 GB of free storage for a local evaluation, more for prolonged collection. The packaged text archive expands substantially. A slower machine can take several minutes. The command window waits up to 20 minutes for data after Docker starts. Check worker logs if it times out. Preserve the existing volume.
3. Check /health. The indexed flag can turn true during the six-document bootstrap. The ready flag waits for all three parliamentary bundles, the reference case, vote 25565, sections and the text manifest. It says nothing about network freshness, availability of Ollama or whether a particular law applies. /v1/coverage lists per-source receipts, retrieval failures, rejected rows and dated coverage. /api/status lists the crawler queues. A web response alone cannot certify a completed import.
4. Open /#parliament. Compare /#case?n=8313 with /#roll?id=25565. Select the yes filter, open a mandate and return to the motion. Compare /#case?n=14000 with /#case?n=14208. Examine both committee reports and the draft request, then remove the trial record. The assistant can also route a numbered question directly to the parliamentary database.
5. The included CI workflow verifies Python tests, JavaScript syntax, startup and the Windows command file in check mode. A workflow file is supplied for the receiving team. No remote CI execution or Windows installation is asserted.

## What was loaded

| Item | Packaged result | Interpretation |
|---|---:|---|
| Bill cards | 16,099 | IX convocation, including proposals at different stages |
| Initiator records | 77,365 | Rows in the legacy source, including repeated people across initiatives |
| Group intervals | 1,096 | Name-based candidates require confirmation |
| Vote events in the TSV | 22,845 | Archive through 23 December 2026 |
| Events with reconciled category counts | 22,841 | 9,431,950 roster entries, including absences |
| Separately parsed HTML protocols | 11 | Two displays by one institution can share upstream data |
| Amendment rows | 185 | Bill 8313 only. Three separate PDF tables of 181, 2 and 2 entries |
| Publication and edition entries | 721,202 | Metadata, not full-text editions |
| Full texts | 2,969 | 2,967 matched primary entries plus two additional snapshot records |
| Assistant status and date filter | 2,494 | Archived evidence is still subject to the freshness hold |

The primary ZIP also had 104 entries outside the supplied text manifest. They were not promoted into the legal index. An entry without a matching identity cannot be counted as a law. Updated inventories can change all these figures. A decrease beyond the configured threshold interrupts normalization. Each group commits separately. The service retains the preceding group on transaction failure. Receipts store compressed source bytes privately. The source hash identifies the uncompressed HTTP body, which may itself be a ZIP. A successful download is not a trusted signature.

## Source and relationship register

The [register](../seed/sources.json) contains S01–S30 from the design and five further references for the two financial cases. The [manifest](../seed/reference/manifest.json) maps the underlying archives and supplementary sources to actual URLs and digests. Source IDs describe different functions. A reference in this table does not imply a continuous API connection.

| References | Code and current behavior |
|---|---|
| S01, S04–S06, S19 | worker and indexer load the primary legal archive. Recent changes, general catalogue, individual cards and TXT files use separate queues. The Constitution is indexed by its official registration key. |
| S02, S03, S15, S16 | context_sources checks four specific institutional pages and attaches them only to the relevant cases. A daily refresh validates page identity. The interface displays context separately. The assistant never treats commentary as statutory text. |
| S07–S08 | register imports edition dates and publication metadata. An as_of date and a timezone-aware known_at timestamp bound version selection. The calendar is the current evidence register. It is not a reconstruction of past database knowledge. |
| S09–S10, S17 | Three daily import groups include 12 data files overall. The bill branch uses registration cards, initiators, enacted-act mapping and faction intervals. The floor branch uses the result matrix, agenda, questions, member registry, deputy directory and fraction directory. |
| S11–S12, S14, S31–S35 | Archived HTML case records and sequences for 8313, 14000 and 14208. Current state also draws on the daily card archive. File URLs and signature archive links are preserved where present. Only stored files have local receipts. |
| S13, S18 | Alternative results page and presidential catalogue remain discovery links. The attempted requests returned 503 and 403 respectively. No access restriction was bypassed. A return with a signature in a bill timeline is not validation of a signer or a presidential archive import. |
| S20–S25 | Accessibility, privacy, access and software assurance references. They guide review and are not ingested into the law corpus. |
| S26–S30 | Pilot monitor uses two committee reports, the whole-budget protocol, recent registrations and the committee decision index. Reconciliation checks the archived report amounts. The reporting periods are configured, with no automatic inference of later periods or individual beneficiaries. |

The file IDs 1952682, 1991380 and 1994120 identify the three comparison tables. The key is document plus amendment number. Extracts are opening lines and possible recommendations. They do not prove an individual committee vote. The parser in legal/tables.py can reprocess supported layouts with Poppler pdftotext on an operator machine. The standard image loads the prepared rows and does not include that optional binary. Recheck a changed layout manually. The stored PDF 2098806 alone is insufficient to authenticate an electronic signature.

## Reconciliation rules

The card number plus convocation identifies a proposal. A separate registration key identifies an enacted act. Act number and date link back to initiator records. A mandate is shown only when the legacy person ID and the bill-specific name reconcile uniquely. A party at election, an initiating person, an institutional initiator and a parliamentary group at a vote are distinct fields. A person-name match in a faction history is a candidate. The historical vote displays the HTML protocol group when mandate and position agree. The TSV group remains available for comparison. An unresolved ID has no profile link.

For motion 25565 the derived totals are 273 yes, 0 no, 2 abstentions, 47 present without voting and 81 absent. The listed population is 403 and the population excluding absences is 322. All 403 positions matched by mandate and choice. Nine group assignments differed between sources. For the 2026 budget vote 33425, 394 of 395 positions matched by mandate and choice. One ambiguous directory identifier, 467, prevents complete resolution. The counts still reconcile. Events 52, 1589, 1590 and 1591 failed a tally check. The source totals are shown separately in coverage. Event 35992 has no matched agenda entry. No law is inferred from that gap.

M1 exposes institutional overlap at the whole-budget level. M2 compares the same component in two first-half periods. M3 flags words in recently registered proposals without predicting a vote. M4 distinguishes the plan, cash expenditure and the reimbursement component. M5 creates drafts with local tracking and manually reported statuses. No personal receipt of money, improper interest, salary increase, legal violation or delivery of an appeal is inferred from these data.

## Reproduction and privacy

Open [the API description](openapi.json) or /docs. GET /v1/export/bills/8313 returns public case JSON with references. GET /v1/export/votes/25565 returns a deterministic ZIP of the unfiltered population with CSV, group totals, coverage, dictionary, empty corrections stream and checksums. The safe=true option neutralizes leading formula characters in a spreadsheet copy. The machine CSV should be imported as text. Recount each choice, including absence. Compare the source total separately from derived group totals. Archive corrections are not yet a full supersession ledger. The release tag covers the three published bundles. The HTTP ETag for a vote ZIP covers the actual bytes. Offsets and release guards do not implement every opaque cursor specified on page 42.

The case API issues a one-time random bearer key, stores its digest server-side and requires the key for subsequent access. The browser stores this key locally. Do not use shared browser profiles or enter personal details. Clearing browser data can remove access without deleting the database record. Remove a case in the interface first. Browser watchlists are local. The separate opt-in API supports an inbox with acknowledgement and revocation. No mail, messenger or government filing is performed. Status at /v1/corrections/{tracking} returns only state and timestamps. Keep tracking IDs private.

An editor can propose an evidence link with an exact source receipt, locator, subject, target and half-open validity interval. A different role publishes or rejects it. A published edge can be withdrawn. A future commencement can be recorded for an individual provision. Interval labels do not resolve competing exceptions or court holdings automatically. The issuer sandbox requires an explicit OLU_SANDBOX_TOKEN, the office_demo name, a matching receipt, idempotency key and valid chain of revisions. It only creates pending review records. It does not publish on behalf of an institution.

## Test procedure

Run against disposable PostgreSQL 16 with a DATABASE_URL authorized to create isolated test schemas. For optional browser checks start a populated offline instance first. The browser test creates and removes a local draft.

```sh
python -m pip install -r requirements.txt pytest
python -m pytest -q tests
(cd pilot && python -m unittest discover -s tests)
node --check web/app.js
node --check web/parliament.js
python -m pip install playwright
python -m playwright install chromium
python ops/check_browser.py
```

The local model check is an isolated technical test with public excerpts. On this run qwen2.5:3b returned one accepted paraphrase out of three. Tests for the Constitution and public information returned abstentions. The leave example passed structural checks. This small result cannot establish legal accuracy. The user-facing path withholds automated interpretation of archived, stale or high-risk material even if the model is installed. It can still show evidence. Questions that explicitly name a proposal and ask about voting or initiators use database records.

## Acceptance boundaries against pages 69 and 70

| Criteria | Tested or implemented | Work still required |
|---|---|---|
| F01–F06 | Seven mandates and a deliberately altered name, group reconciliation, conflicting sources, invalid position, signature events and committee evidence | Historical affiliation validation outside matched HTML, additional committee protocols and qualified signature verification |
| F07–F10 | Date intervals, selected exception markers, suppression of withdrawn claims and replay without new alerts | Complete provision dependency graphs, multilingual claim recall, reviewed legal semantics and full historical correction diffs |
| O01–O04 | Transactional inventory replacement, rollback, retry clocks, holds, role checks and rejected transitions | Coordinated network budgets across all collectors, concurrent failure exercises and an independent publication authority |
| O05–O06 | Private case keys, role separation, minimum public status, no question history in the service | Individual staff identity, MFA, database policies, restricted retention and independent privacy review |
| O07–O10 | Local PostgreSQL startup, browser journey, offline archive mode, model fallback and backup rehearsal | Sustained 30/90 requests-per-second test, recovery-log replay, independent accessibility and legal acceptance |

The national submission gateway, legally mandatory registration, public release approvals, comprehensive court and executive collections, every historical text, automated matching of actual payments to individual beneficiaries, translation review and verified external notification delivery remain outside the verified pilot. Public hosting requires a separate deployment and operational review. The development stack binds the web port to loopback.

## Run record

The initial RC2 runs passed 40 pytest cases and 19 pilot unittests. Starlette issued one deprecation warning about the test client transport. Source compilation, frontend syntax, Docker Compose configuration and checksums passed. A Linux process launched the offline worker and the HTTP service together against an empty PostgreSQL 16 database. The second verification ran the mobile browser script at 390 pixels including the question-to-roll-call link. A local pg_dump stream restored into an empty database in the same cluster. The restored service reported ready and returned 2,969 texts, 16,099 cards, 22,841 events and 403 matching positions for 25565. No independent off-site recovery or point-in-time recovery was exercised. The executable service was tested directly on Linux. No Docker daemon or Windows host was used for the end-to-end run.

## GitHub distribution and launch checks

The two largest files are stored as 21 numbered binary fragments with a single manifest at seed/parts.json. The reader verifies each fragment and the reassembled file. The primary corpus is staged in a temporary directory for the import, with a second check against seed/Corpus.sha256. The bill archive passes through the same receipt validation as the original distribution. Use Python 3.12 with requirements installed and run `python -m legal.bundles` to validate this checkout independently of PostgreSQL. The image build also runs this check.

The Windows launcher waits for the worker lock as well as data readiness, then performs the local HTTP checks in legal.preflight. The health field worker means that the scheduler owns the PostgreSQL advisory lock. It does not measure source freshness. Run `docker compose exec -T web python -m legal.preflight` from the project directory for a manual check. Missing or damaged parts are tested by tests/test_startup.py. For an RC1 installation keep its private .env and database volume together. Start-Offline.cmd and ./start.sh --offline disable scheduled external collection and inference after setup. Docker images and packages still require network access during initial installation.
