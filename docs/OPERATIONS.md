# Open Law Ukraine · Operator handbook

## Data contract and recovery

The first boot initializes the idempotent PostgreSQL schema, loads the six-text snapshot only into an empty installation and imports the parliamentary examples, three IX-convocation bundles, four context pages and the full packaged text manifest. Check /health ready, then inspect /v1/coverage. See RC2.md for data scope. The scheduler uses a session advisory lock. Keep one worker per database and source IP. The web service never accepts arbitrary source URLs. Do not mix a test database with a production database. The test runner creates a random schema and drops only that schema.

| Task | Normal cadence after completion | Source and failure behavior |
|---|---|---|
| bulk | 24 h | [Primary cards](https://data.rada.gov.ua/ogd/zak/perv/cards-json.zip), [text manifest](https://data.rada.gov.ua/ogd/zak/perv/texts-json.zip), [HTML archive](https://data.rada.gov.ua/ogd/zak/perv/text/texts.zip). ZIP limits, unique IDs, matching nreg, filename and byte count. One SQL transaction. Missing or corrupt members abort the batch. Extra members are excluded. |
| catalogue | 180 s per page | [All documents](https://data.rada.gov.ua/laws/main/a) and subsequent pageN links. The list includes acts other than primary laws. Dynamic page boundaries can move. Observe coverage across successive scans. |
| recent / fetch_one | 4 h / 30 s | [Updates](https://data.rada.gov.ua/laws/main/r.txt), card JSON and TXT under [official API](https://data.rada.gov.ua/open/main/api). Primary bulk records take precedence. Pending tasks retry after failures. Broader catalogue coverage can take months. |
| monitor | 1 h | Recent registrations, committee decisions, selected cards, budget roll call and expenditure statements. See pilot/README.md for the reporting periods and archive policy. |
| enrich | 90 s | One parliamentary bill at a time. Identity check against number and registration date. Preserve source fields and file links. |
| vote_list / vote_one | 1 h / 45 s | The visible voting index and one queued roll call. Reject duplicate members and mismatches with faction or total counts. Index coverage is limited to discovered records. |

Intervals are minimums. A slow job can delay subsequent tasks. The data client uses a nine-second gap, a 190 MB daily application budget by Kyiv date and cooldown on 403, 429 or 503. Monitor other consumers of the same network IP separately. Review response codes in worker logs. Do not circumvent portal limits. Check source structure before changing parsers. Once fixed, restart the worker and inspect the next completed batch. To reprocess a validated archive manually run `docker compose exec worker python -m legal.indexer /data/bulk`. Do not modify the files during import.

PostgreSQL stores observed versions, normalized fragments and the source metadata. Anchor links depend on the upstream markup. Raw bulk ZIPs in /data/bulk represent the most recent download. Historical originals require separate protected archival storage. SHA-256 tracks byte changes and does not verify a government signature. A byte-identical reissue under a different edition date gets a distinct version key. Changing only status does not duplicate the text. Official status code 5 is a provisional retrieval filter. Explicitly verify effective dates, repeals, exceptions and transitional provisions. A registration, reading, adoption, signature event, publication and entry into force are different events.

## Assistant controls

Questions use Ukrainian stemming and PostgreSQL full-text ranking with article and title hints. Optional exact act scope uses the Rada nreg key. Compare returned titles, article numbers and dated links. An extract is a search hit. The application cannot guarantee semantic sufficiency. Queries with personal legal stakes recognized by the risk filter or stale material return sources for review. The vocabulary filter has false negatives. Avoid personal information.

Ollama receives the question and one exact excerpt from the highest ranked source. Code attaches the quoted text directly from PostgreSQL. Set OLLAMA_URL only to a trusted model service. The default uses the private Compose network. Only structurally valid replies referencing a supplied quote, with basic checks on overlap, negation and digits, may appear as unreviewed output. These checks do not prove entailment. The fallback shows a quote if inference fails. A published explanation is bound to the exact fragment and is not a judgment on a reader's case. Separate experts should assess multilingual questions, emergency legislation, repeals, changes of scope, adversarial prompts and contradictory evidence before expanding access.

## Staff operations

Use the Swagger UI at /docs on a trusted host. Supply the entire Authorization header value `Bearer <role secret>`. Distribute OLU_EDITOR_TOKEN and OLU_REVIEWER_TOKEN to separate users through a secret manager. Equal or short tokens fail closed. Local tokens identify roles only. Rotate by changing the values and recreating web. Never paste secrets into tickets, URLs or browser storage.

1. GET /api/staff gives unresolved corrections, drafts, holds and recent audit events. GET /api/document supplies the reg, selected edition sha and section seq. Check the original text.
2. POST /api/staff/draft as editor with reg, sha, seq and note. Keep the UUID. POST /api/staff/decision as reviewer with id, action publish or reject, and a reason. The reviewer can withdraw a published draft. Resolve a correction separately using its own UUID and action resolve.
3. For an unsafe version use hold or release with reg, sha and reason. A hold suppresses retrieval for the specified digest. It does not recall copies already downloaded.
4. Use fetch with a valid nreg and a reason to prioritize an additional document. Check queue state and subsequent retrieval. A request does not certify ingestion. Bulk entries are refreshed by their own import.
5. The local feed uses a browser watchlist. The budget monitor prepares requests for human review and never submits them automatically.

## Verification and release

For source execution install Python 3.12 and PostgreSQL 16. Export DATABASE_URL to a dedicated database with schema permissions. Install requirements then use separate processes.

```sh
python -m pip install -r requirements.txt pytest
python -m pytest -q tests
(cd pilot && python -m unittest discover -s tests)
python -m legal.worker
# In another terminal with the same environment
uvicorn legal.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Local acceptance run on 31 December 2026 used 2,967 matched primary texts, 103,746 indexed fragments and 104 unlisted archive members excluded. A repeat import changed zero documents. The first general catalogue page had 1,000 records. A staging run of the voting index encountered HTTP 503. The 395-member budget roll call was validated from the saved parliamentary page. A stored vote is not a live feed. The tests exercise model response validation with fixtures. Actual model quality and completeness across all Ukrainian legislation remain open acceptance items.

## Backups and public service checklist

Stop ingestion during a coordinated backup. Protect the resulting directory, which can include citizen reports. Keep encrypted off-host copies of database, state and secrets separately. Restore only to a fresh isolated database and an empty volume. Rehearse restore and compare counts, holds, editions and a sample of source links before cutover.

```sh
umask 077
mkdir -p ../olu-backup
docker compose stop worker web
docker compose exec -T db pg_dump -Fc -U olu olu > ../olu-backup/olu.dump
docker compose cp worker:/data ../olu-backup/state
docker compose start web worker
docker compose exec -T db pg_restore -l < ../olu-backup/olu.dump | head
```

For a rehearsal, restore with pg_restore --exit-on-error --no-owner into a new empty database, copy state into the isolated installation, and bring it up offline. Never use down -v on an installation containing user data.

Before public access replace local role keys with individual identities and MFA, separate migration and application database permissions, add TLS, size and rate limits, privacy retention rules for reports, monitoring for scheduler age, protected audit replication, independent security and legal review, backup drills and load testing. Review licenses and pin images and packages to tested digests. The bundled Compose configuration is intended for a private pilot.

## Local inference validation

Run `docker compose exec -T web python -m legal.model_check` after the model pull succeeds. A manual GitHub Actions dispatch or a push containing [check-model] in the commit message also tests the actual model against three public examples, without sending user data. The diagnostic invokes the model directly on the fixed public records and prints candidate outputs for expert review. It does not publish explanations, change the register or lift the archive guard in the citizen-facing route. A pass requires at least one quote-validated output. Review every abstention and compare the reasoning to the source before deployment.

Readers can search records discovered in the broader register and request faster ingestion. Only identifiers already in the official catalogue may be prioritized without a staff credential. The priority queue is bounded and source cooldowns still apply.

## Prior RC1 experiments and remaining gaps

The 31 December 2026 follow-up run loaded one additional, non-primary record through the card and text API. Two general catalogue pages contained 2,000 identifiers. On that working installation, 2,492 texts passed the assistant's status and edition filter. Direct requests with known document and article identifiers returned the correct coordinates for 120 sampled records. This tests navigation only. An update file with 575 IDs exposed mixed-case keys, now normalized before queuing. Tasks reserve periodic capacity for catalogue backfill. The voting service also returned HTTP 504. The starter queue contains 50 official **links** from a saved index. RC1 shipped one corresponding roll call. RC2 adds the full TSV population and ten more detailed HTML records.

An actual CPU inference run with qwen2.5:3b included a summary of constitutional article 57 which dropped a material qualification even though its supporting quotation was accurate. This led to the additional limits check and a regression test. The guard checks a finite vocabulary of exact qualifiers. Similar omissions may remain in other subjects. Never use a passing CI run to claim verified legal advice. The assistant may withhold a paraphrase and provide only evidence. Independent Ukrainian legal review is outstanding.
