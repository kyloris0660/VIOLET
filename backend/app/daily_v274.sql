-- Approved V27.4 additive migration. Execute once in a verified controller
-- transaction. c217727 ignores these tables and inactive publication rows.
-- Preserve attempts, result receipts and expenses on any application rollback.
SET LOCAL lock_timeout = '1200ms';
SET LOCAL statement_timeout = '12s';
CREATE TABLE public.violet_daily_gap (
  version text PRIMARY KEY, scope text NOT NULL, root_id integer NOT NULL, path_hash text NOT NULL,
  fid text NOT NULL, size_bytes bigint NOT NULL CHECK(size_bytes>0), mtime_ns bigint NOT NULL CHECK(mtime_ns>0),
  spec jsonb NOT NULL, reason text NOT NULL, prior integer NOT NULL CHECK(prior>=0),
  state text NOT NULL CHECK(state IN ('queued','reserved','staged','waiting','blocked','published','stale')),
  first_seen timestamptz NOT NULL DEFAULT clock_timestamp(), seen bigint NOT NULL CHECK(seen>0),
  available timestamptz NOT NULL DEFAULT clock_timestamp(), status text,
  UNIQUE(scope,root_id,path_hash,fid,size_bytes,mtime_ns)
);
CREATE INDEX violet_gap_ready ON public.violet_daily_gap(scope,state,available);
CREATE TABLE public.violet_daily_attempt (
  lease text PRIMARY KEY, version text NOT NULL REFERENCES public.violet_daily_gap(version),
  scope text NOT NULL, release text NOT NULL, generation bigint NOT NULL,
  ordinal integer NOT NULL CHECK(ordinal BETWEEN 1 AND 3),
  started timestamptz NOT NULL DEFAULT clock_timestamp(), finished timestamptz,
  bytes bigint NOT NULL CHECK(bytes>0 AND bytes<=32000000000),
  status text NOT NULL CHECK(status IN ('reserved','unknown','failed','cancelled','staged','published')),
  receipt jsonb NOT NULL DEFAULT '{}', reason text,
  UNIQUE(version,ordinal)
);
CREATE UNIQUE INDEX violet_attempt_live ON public.violet_daily_attempt(scope)
  WHERE status='reserved';
CREATE INDEX violet_attempt_usage ON public.violet_daily_attempt(started);
CREATE TABLE public.violet_daily_response (
  input_key text PRIMARY KEY, request_id text NOT NULL REFERENCES public.violet_daily_expense(request_id),
  state text NOT NULL CHECK(state IN ('reserved','pending','applied','rejected','unknown')),
  result jsonb NOT NULL DEFAULT '{}', terms jsonb NOT NULL, updated timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX violet_response_pending ON public.violet_daily_response(state,updated);
