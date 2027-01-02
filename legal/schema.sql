CREATE TABLE IF NOT EXISTS operations (
 name text PRIMARY KEY, payload jsonb NOT NULL, updated timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS acts (
 reg text PRIMARY KEY, title text NOT NULL, number text, source_id bigint, status int,
 origin text NOT NULL, edition text, current_sha text, searchable boolean NOT NULL DEFAULT false,
 active boolean NOT NULL DEFAULT true, meta jsonb NOT NULL DEFAULT '{}', checked timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS acts_number ON acts(lower(number));
CREATE TABLE IF NOT EXISTS versions (
 reg text REFERENCES acts, sha text, edition text NOT NULL, observed timestamptz DEFAULT now(),
 source text NOT NULL, metadata jsonb NOT NULL, PRIMARY KEY(reg,sha));
CREATE TABLE IF NOT EXISTS sections (
 reg text, sha text, seq int, article text, anchor text, content text NOT NULL, tokens tsvector NOT NULL,
 PRIMARY KEY(reg,sha,seq), FOREIGN KEY(reg,sha) REFERENCES versions);
CREATE INDEX IF NOT EXISTS sections_article ON sections(reg,sha,article);
CREATE INDEX IF NOT EXISTS sections_terms ON sections USING gin(tokens);
CREATE TABLE IF NOT EXISTS queue (
 reg text PRIMARY KEY, priority int DEFAULT 5, attempts int DEFAULT 0, retry timestamptz DEFAULT now(), problem text);
CREATE TABLE IF NOT EXISTS changes (
 id bigserial PRIMARY KEY, kind text NOT NULL, ref text NOT NULL, detail jsonb NOT NULL, recorded timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS proceedings (
 key text PRIMARY KEY, title text, number text, data jsonb NOT NULL, updated timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS votes (
 key text PRIMARY KEY, question text NOT NULL, url text NOT NULL, detail jsonb NOT NULL, updated timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS reviews (
 id uuid PRIMARY KEY, reg text NOT NULL, sha text NOT NULL, seq int NOT NULL,
 note text NOT NULL, state text DEFAULT 'open', decision text, opened timestamptz DEFAULT now(),
 closed timestamptz, FOREIGN KEY(reg,sha,seq) REFERENCES sections);
CREATE TABLE IF NOT EXISTS approvals (
 id uuid PRIMARY KEY, reg text, sha text, seq int, explanation text NOT NULL, editor text NOT NULL,
 reviewer text, status text DEFAULT 'draft', added timestamptz DEFAULT now(), changed timestamptz DEFAULT now(),
 FOREIGN KEY(reg,sha,seq) REFERENCES sections);
CREATE TABLE IF NOT EXISTS audit (
 id bigserial PRIMARY KEY, actor text NOT NULL, action text NOT NULL, object_id text NOT NULL,
 data jsonb NOT NULL DEFAULT '{}', happened timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS holds(
 reg text, sha text, reason text NOT NULL, added timestamptz DEFAULT now(),PRIMARY KEY(reg,sha));
CREATE TABLE IF NOT EXISTS subscriptions(
 id uuid PRIMARY KEY, token_hash text NOT NULL, topic text, pos bigint, added timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS snapshots(
 key text PRIMARY KEY, data jsonb NOT NULL, captured timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS schema_versions(version int PRIMARY KEY, installed timestamptz DEFAULT now());
INSERT INTO schema_versions(version) VALUES(1) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS catalogue(reg text PRIMARY KEY, title text, seen timestamptz DEFAULT now());
CREATE OR REPLACE FUNCTION folded(text) RETURNS text LANGUAGE sql IMMUTABLE AS $$
 SELECT lower(translate($1,'АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ','абвгґдеєжзиіїйклмнопрстуфхцчшщьюя'))
$$;
-- Calculate Ukrainian lower-case values once per write, including on C locales.
ALTER TABLE acts
 ADD COLUMN IF NOT EXISTS title_fold text GENERATED ALWAYS AS (folded(title)) STORED,
 ADD COLUMN IF NOT EXISTS number_fold text GENERATED ALWAYS AS (folded(number)) STORED;
CREATE INDEX IF NOT EXISTS queue_pending ON queue(priority,retry);
CREATE INDEX IF NOT EXISTS change_refs ON changes(ref,id);
CREATE TABLE IF NOT EXISTS vote_queue(key text PRIMARY KEY, retry timestamptz DEFAULT now());

-- RC2. The archive is distinct from HTML ballots to keep the checks independent.
CREATE TABLE IF NOT EXISTS receipts (
 id bigserial PRIMARY KEY, source text NOT NULL, url text NOT NULL, digest text NOT NULL,
 origin text NOT NULL, captured timestamptz NOT NULL DEFAULT clock_timestamp(),
 data bytea NOT NULL, UNIQUE(source,digest));
CREATE TABLE IF NOT EXISTS source_state(
 source text PRIMARY KEY, receipt bigint REFERENCES receipts, checked timestamptz,
 status text NOT NULL, problem text, next_try timestamptz);
CREATE TABLE IF NOT EXISTS floor_votes(
 event integer PRIMARY KEY, question bigint NOT NULL, voted date NOT NULL,
 yes int, against int, abstain int, novote int, absent int, accepted boolean,
 roster text NOT NULL, receipt bigint references receipts);
CREATE INDEX IF NOT EXISTS floor_time ON floor_votes(voted desc,event desc);
CREATE TABLE IF NOT EXISTS agenda_items(
 event integer PRIMARY KEY, bill text, title text, time_at text, receipt bigint references receipts);
CREATE INDEX IF NOT EXISTS agenda_number ON agenda_items(bill);
CREATE TABLE IF NOT EXISTS mandategroups(
 person text, faction text, since timestamp, until_date timestamp, receipt bigint references receipts);
CREATE INDEX IF NOT EXISTS mandate_name ON mandategroups(person);
CREATE TABLE IF NOT EXISTS sponsors(
 bill_id bigint, person_id text, full_name text, institution text, term text, receipt bigint references receipts);
CREATE INDEX IF NOT EXISTS sponsor_id ON sponsors(bill_id);
CREATE TABLE IF NOT EXISTS bill_cases(
 number text PRIMARY KEY, reg text UNIQUE, bill_id bigint, card jsonb NOT NULL,
 act jsonb NOT NULL, receipt bigint REFERENCES receipts);
CREATE TABLE IF NOT EXISTS amendments(
 number text REFERENCES bill_cases, doc text, amendment int, page integer, proposal text,
 recommendation text, receipt bigint REFERENCES receipts, PRIMARY KEY(number,doc,amendment));
CREATE TABLE IF NOT EXISTS motion_links(
 number text, vote text REFERENCES votes, scope text NOT NULL, amendment integer, PRIMARY KEY(number,vote));
CREATE TABLE IF NOT EXISTS dossiers(
 id uuid PRIMARY KEY, secret text NOT NULL, release text REFERENCES snapshots,
 kind text NOT NULL, state text NOT NULL, revision int NOT NULL, history jsonb NOT NULL,
 created timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS verified_edges(
 id uuid PRIMARY KEY, kind text NOT NULL, subject text NOT NULL, target text NOT NULL,
 receipt bigint NOT NULL REFERENCES receipts, locator text NOT NULL, valid_from date NOT NULL,
 valid_to date, status text NOT NULL DEFAULT 'draft', created timestamptz DEFAULT now(), decided timestamptz,
 CHECK(valid_to IS NULL OR valid_to>valid_from));
CREATE INDEX IF NOT EXISTS edge_subject ON verified_edges(subject,status);
CREATE TABLE IF NOT EXISTS change_log(
 sequence bigserial PRIMARY KEY, object_type text, ref text, seen timestamptz DEFAULT now(), value jsonb);
CREATE INDEX IF NOT EXISTS change_object ON change_log(object_type,ref,sequence DESC);
CREATE OR REPLACE FUNCTION log_observation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='INSERT' OR (to_jsonb(OLD)-'updated'-'checked'-'last_attempt') IS DISTINCT FROM
 (to_jsonb(NEW)-'updated'-'checked'-'last_attempt') THEN
 INSERT INTO change_log(object_type,ref,value) VALUES(TG_TABLE_NAME, to_jsonb(NEW)->>TG_ARGV[0], to_jsonb(NEW));
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER record_history AFTER INSERT OR UPDATE OF data ON proceedings
 FOR EACH ROW EXECUTE FUNCTION log_observation('key');
CREATE OR REPLACE TRIGGER vote_history AFTER INSERT OR UPDATE OF detail ON votes
 FOR EACH ROW EXECUTE FUNCTION log_observation('key');
CREATE OR REPLACE TRIGGER case_history AFTER INSERT OR UPDATE ON bill_cases
 FOR EACH ROW EXECUTE FUNCTION log_observation('number');
INSERT INTO schema_versions(version) VALUES(2) ON CONFLICT DO NOTHING;
ALTER TABLE agenda_items ADD COLUMN IF NOT EXISTS question bigint;
ALTER TABLE agenda_items ADD COLUMN IF NOT EXISTS sitting date;
CREATE TABLE IF NOT EXISTS deputies(id integer PRIMARY KEY, name text NOT NULL);
CREATE TABLE IF NOT EXISTS fractions(id integer PRIMARY KEY, name text NOT NULL);
CREATE TABLE IF NOT EXISTS citations(reg text,kind text,stamp text,code text,info text,receipt bigint REFERENCES receipts);
CREATE INDEX IF NOT EXISTS citations_reg ON citations(reg,kind);
CREATE TABLE IF NOT EXISTS bill_index(id bigint PRIMARY KEY, number text, registered date, title text, stage text, body jsonb, receipt bigint references receipts);
CREATE INDEX IF NOT EXISTS bill_number ON bill_index(number);
CREATE TABLE IF NOT EXISTS batch_state (
 bundle text PRIMARY KEY, manifest jsonb, published timestamptz default now());
CREATE TABLE IF NOT EXISTS feed_optins(
 id uuid PRIMARY KEY, secret text, ref text NOT NULL, since bigint NOT NULL, added timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS release_artifacts(
 id uuid PRIMARY KEY,office text NOT NULL,request_id text NOT NULL, digest text NOT NULL,packet jsonb NOT NULL,
 received timestamptz default now(), UNIQUE(office,request_id));
CREATE TABLE IF NOT EXISTS mandates(id int PRIMARY KEY, code text, person_id bigint, name text, elected text, since_date text, end_date text);
CREATE INDEX IF NOT EXISTS bill_act_number ON bill_index ((body->>'actNumber'));
CREATE INDEX IF NOT EXISTS sponsor_person ON sponsors(person_id);
CREATE INDEX IF NOT EXISTS mandates_code ON mandates(code);
CREATE INDEX IF NOT EXISTS mandates_person_id ON mandates(person_id);
CREATE TABLE IF NOT EXISTS archive_issues(section text, ref text, reason text);
CREATE TABLE IF NOT EXISTS old_act_ids(bill_id bigint, act_number text, act_date date, receipt bigint references receipts);
CREATE INDEX IF NOT EXISTS old_act_lookup ON old_act_ids(act_number,act_date);
CREATE TABLE IF NOT EXISTS member_initiatives(person integer, bill bigint, ordinal integer, PRIMARY KEY(person,bill,ordinal));
CREATE INDEX IF NOT EXISTS member_initiatives_bill ON member_initiatives(bill);
CREATE TABLE IF NOT EXISTS context_index(receipt bigint PRIMARY KEY REFERENCES receipts, title text NOT NULL);
CREATE TABLE IF NOT EXISTS withheld_counts(event int PRIMARY KEY, summary jsonb NOT NULL, receipt bigint REFERENCES receipts);
INSERT INTO schema_versions(version) VALUES(3) ON CONFLICT DO NOTHING;

-- RC3. No provisioned accounts or shared role credentials.
CREATE TABLE IF NOT EXISTS staff_accounts (
 login text PRIMARY KEY, duty text NOT NULL CHECK(duty IN ('editor','reviewer')),
 salt bytea NOT NULL, verifier bytea NOT NULL, factor text NOT NULL,
 enabled boolean NOT NULL DEFAULT true, last_step bigint NOT NULL DEFAULT -1,
 failures integer NOT NULL DEFAULT 0, locked_until timestamptz);
CREATE TABLE IF NOT EXISTS staff_sessions (
 digest text PRIMARY KEY, login text REFERENCES staff_accounts NOT NULL, expires timestamptz NOT NULL);
CREATE INDEX IF NOT EXISTS staff_expiry ON staff_sessions(expires);
ALTER TABLE verified_edges ADD COLUMN IF NOT EXISTS proposer text;
CREATE TABLE IF NOT EXISTS citizen_sessions(
 digest text PRIMARY KEY, expires timestamptz NOT NULL);
ALTER TABLE dossiers ADD COLUMN IF NOT EXISTS session_hash text REFERENCES citizen_sessions ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS citizen_expiry ON citizen_sessions(expires);
CREATE INDEX IF NOT EXISTS dossier_session ON dossiers(session_hash);
CREATE INDEX IF NOT EXISTS dossier_created ON dossiers(created);
INSERT INTO schema_versions(version) VALUES(4) ON CONFLICT DO NOTHING;

-- RC4: differences between successive accepted parliamentary imports.
CREATE TABLE IF NOT EXISTS ballot_revisions (
 id bigserial PRIMARY KEY, event integer NOT NULL,
 prior_receipt bigint NOT NULL REFERENCES receipts,
 next_receipt bigint NOT NULL REFERENCES receipts,
 observed timestamptz NOT NULL DEFAULT clock_timestamp(),
 change text NOT NULL CHECK(change IN ('amended','withheld','restored','removed')),
 detail jsonb NOT NULL);
CREATE INDEX IF NOT EXISTS revisions_by_vote ON ballot_revisions(event,id DESC);
INSERT INTO schema_versions(version) VALUES(5) ON CONFLICT DO NOTHING;
