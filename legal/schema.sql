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
CREATE INDEX IF NOT EXISTS queue_pending ON queue(priority,retry);
CREATE INDEX IF NOT EXISTS change_refs ON changes(ref,id);
CREATE TABLE IF NOT EXISTS vote_queue(key text PRIMARY KEY, retry timestamptz DEFAULT now());

