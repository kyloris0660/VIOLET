-- Daily library v1. Explicit controller migration only. Never run on application startup.
SET LOCAL lock_timeout = '1200ms';
SET LOCAL statement_timeout = '12s';
CREATE TABLE public.violet_daily_control (
  id integer PRIMARY KEY CHECK (id = 1),
  scope text NOT NULL, root_id integer NOT NULL, release text NOT NULL,
  enabled boolean NOT NULL DEFAULT false, paused boolean NOT NULL DEFAULT true,
  generation bigint NOT NULL DEFAULT 1, options jsonb NOT NULL DEFAULT '{}',
  progress jsonb NOT NULL DEFAULT '{}', updated timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.violet_daily_item (
  version text PRIMARY KEY, scope text NOT NULL, root_id integer NOT NULL,
  path_hash text NOT NULL, relative_path text NOT NULL, size_bytes bigint NOT NULL CHECK (size_bytes > 0),
  mtime_ns bigint NOT NULL, live boolean NOT NULL DEFAULT true, batch text NOT NULL,
  first_seen timestamptz NOT NULL DEFAULT now(), updated timestamptz NOT NULL DEFAULT now(),
  available timestamptz NOT NULL DEFAULT now(), attempts integer NOT NULL DEFAULT 0,
  state text NOT NULL DEFAULT 'queued', reason text, run_id integer, source_item_id integer,
  media_id integer, content_hash text, work text, page integer, record_id integer,
  revision text, facts jsonb NOT NULL DEFAULT '{}', stages jsonb NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX violet_daily_live ON public.violet_daily_item(root_id,path_hash) WHERE live;
CREATE INDEX violet_daily_pending ON public.violet_daily_item(scope,state,available) WHERE live;
CREATE INDEX violet_daily_media ON public.violet_daily_item(media_id) WHERE live;
CREATE INDEX violet_daily_item_work ON public.violet_daily_item(work,page) WHERE live;
CREATE TABLE public.violet_daily_work (
  provider text NOT NULL, work text NOT NULL, state text NOT NULL, revision text,
  attempts integer NOT NULL DEFAULT 0, next_try timestamptz, updated timestamptz NOT NULL DEFAULT now(),
  metadata jsonb NOT NULL DEFAULT '{}', audit jsonb NOT NULL DEFAULT '{}', PRIMARY KEY(provider,work)
);
CREATE TABLE public.violet_daily_term (
  cache_key text PRIMARY KEY, kind text NOT NULL, original text NOT NULL, context_key text NOT NULL,
  status text NOT NULL, result jsonb NOT NULL DEFAULT '{}', provenance jsonb NOT NULL DEFAULT '{}',
  attempts integer NOT NULL DEFAULT 0, available timestamptz NOT NULL DEFAULT now(),
  updated timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX violet_daily_missing ON public.violet_daily_term(status,available);
CREATE TABLE public.violet_daily_support (
  version text NOT NULL REFERENCES public.violet_daily_item(version),
  revision text NOT NULL, media_id integer NOT NULL, node text NOT NULL,
  kind text NOT NULL, term text NOT NULL, label text NOT NULL, evidence jsonb NOT NULL,
  PRIMARY KEY(version,revision,node,kind,term)
);
CREATE INDEX violet_daily_lookup ON public.violet_daily_support(term,media_id);
CREATE INDEX violet_daily_owner ON public.violet_daily_support(media_id,version);
CREATE INDEX violet_daily_component ON public.violet_daily_support(node,version);
CREATE TABLE public.violet_daily_expense (
  request_id text PRIMARY KEY, task text NOT NULL, model text NOT NULL,
  created timestamptz NOT NULL DEFAULT clock_timestamp(), settled timestamptz,
  state text NOT NULL CHECK(state IN ('reserved','unknown','settled','reconciled')),
  ceiling bigint NOT NULL CHECK(ceiling > 0), charged bigint CHECK(charged >= 0),
  usage jsonb NOT NULL DEFAULT '{}', details jsonb NOT NULL,
  CHECK((state IN ('settled','reconciled')) = (charged IS NOT NULL AND settled IS NOT NULL))
);
CREATE UNIQUE INDEX violet_daily_inflight ON public.violet_daily_expense(task) WHERE state IN ('reserved','unknown');
