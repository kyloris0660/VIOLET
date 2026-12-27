-- Explicit controller transaction only. Roll back the whole transaction on any error.
SET LOCAL lock_timeout = '1200ms';
SET LOCAL statement_timeout = '12s';
CREATE TABLE public.violet_source_survey (
    media_id integer PRIMARY KEY, scope text NOT NULL, basis text NOT NULL, stamp text NOT NULL,
    state text NOT NULL, checked timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE public.violet_source_edge (
    version text PRIMARY KEY, scope text NOT NULL, provider text NOT NULL CHECK(provider='pixiv'),
    media_id integer NOT NULL, content_hash text NOT NULL, work text NOT NULL CHECK(work ~ '^[1-9][0-9]{5,11}$'),
    claim integer NOT NULL CHECK(claim BETWEEN -1 AND 99999), page integer CHECK(page BETWEEN 0 AND 99999),
    basis text NOT NULL, proof jsonb NOT NULL, state text NOT NULL, denied boolean NOT NULL DEFAULT false,
    revision text, facts jsonb NOT NULL DEFAULT '{}', trail jsonb NOT NULL DEFAULT '[]',
    first_seen timestamptz NOT NULL DEFAULT clock_timestamp(), updated timestamptz NOT NULL DEFAULT clock_timestamp(),
    available timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (revision IS NULL OR (page IS NOT NULL AND (page=claim OR (claim=-1 AND page=0)))),
    UNIQUE (scope,provider,media_id,content_hash,work,claim)
);
CREATE INDEX violet_source_due ON public.violet_source_edge(scope,state,available);
CREATE INDEX violet_source_picture ON public.violet_source_edge(media_id,work);
CREATE INDEX violet_source_work ON public.violet_source_edge(work,page);
CREATE TABLE public.violet_source_support (
    version text NOT NULL REFERENCES public.violet_source_edge(version),
    revision text NOT NULL, media_id integer NOT NULL, node text NOT NULL,
    kind text NOT NULL, term text NOT NULL, label text NOT NULL, evidence jsonb NOT NULL,
    PRIMARY KEY(version,revision,node,kind,term)
);
CREATE INDEX violet_source_terms ON public.violet_source_support(term,media_id);
CREATE INDEX violet_source_owner ON public.violet_source_support(media_id,version);
CREATE INDEX violet_source_node ON public.violet_source_support(node,version);
