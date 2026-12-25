-- The archive of the portrait shops, in a schema of its own inside a Supabase project
-- that other apps may share.
--
-- Two things come from this file:
-- 1. the schema "botteghe": tables, and the few functions that must do several
--    things in one step. On Cloudflare every request runs by itself, so "read the
--    money left, then spend it" is safe only inside the database, on a locked row;
-- 2. the role "botteghe_app": the only key the Worker and the drawing function hold.
--    It opens this schema and one storage bucket, and nothing else of the project.
--    To shut it at once, whoever has it:  revoke botteghe_app from authenticator;
--
-- Run it once, whole, in the SQL Editor. Then add "botteghe" to the exposed schemas
-- (Data API settings), or the web address of the database will not know it.

begin;

create schema botteghe;

-- The personal shops ---------------------------------------------------------------

create table botteghe.places (
    id             text primary key check (id ~ '^[a-z0-9][a-z0-9-]{0,39}$'),
    owner          text not null,
    keeper         text not null,
    kind           text not null default 'bottega' check (kind in ('bottega', 'atelier')),
    look           jsonb not null,
    custom_css     text not null default '',            -- a restyling made for this place alone
    address        text unique,                         -- its own internet address, if it has one
    password_hash  text not null,
    token          text not null,                       -- what the cookie holds; a new password changes it
    monthly_limit  numeric not null check (monthly_limit between 0.5 and 50),
    welcomed       boolean not null default false,
    learning       boolean not null default false,      -- off until the owner has read what it means
    memory         integer not null default 0,          -- grows every time the memory is wiped
    judged         integer not null default 0,          -- judgements since the last lesson
    ideas          jsonb not null default '[]',
    created        timestamptz not null default now()
);

create table botteghe.portraits (
    place        text not null references botteghe.places on delete cascade,
    id           bigint not null,                       -- the moment it was asked for, in milliseconds
    name         text not null,
    title        text not null default '',
    line         text not null default '',
    state        text not null default 'waiting' check (state in ('waiting', 'ready', 'failed')),
    error        text not null default '',
    file         text not null default '',              -- where the image is, inside the bucket
    verdict      text not null default '' check (verdict in ('', 'kept', 'discarded')),
    -- What the shop learns from. Empty when the memory is off or was wiped.
    source       text not null default '',
    style        text not null default '',
    description  text not null default '',
    reason       text not null default '',              -- why it was discarded
    primary key (place, id)
);

create table botteghe.choices (
    id        bigint generated always as identity primary key,
    place     text not null,
    portrait  bigint not null,
    question  text not null check (question in ('role', 'mood', 'detail', 'style')),
    offered   jsonb not null,                           -- the choices on screen
    chosen    text not null,                            -- empty: "show me yourself"
    how       text not null check (how in ('choice', 'outside', 'own', 'surprise')),
    foreign key (place, portrait) references botteghe.portraits on delete cascade
);
create index on botteghe.choices (place, portrait);

create table botteghe.tastes (
    id     bigint generated always as identity primary key,
    place  text not null references botteghe.places on delete cascade,
    text   text not null,
    state  text not null check (state in ('learned', 'mine', 'refused'))
);
create index on botteghe.tastes (place);

create table botteghe.look_changes (
    id       bigint generated always as identity primary key,
    place    text not null references botteghe.places on delete cascade,
    created  timestamptz not null default now(),
    look     jsonb not null
);
create index on botteghe.look_changes (place);

create table botteghe.wishes (
    id       bigint generated always as identity primary key,
    place    text not null references botteghe.places on delete cascade,
    created  timestamptz not null default now(),
    text     text not null,
    done     boolean not null default false,
    reply    text not null default ''
);
create index on botteghe.wishes (place);

create table botteghe.costs (
    id        bigint generated always as identity primary key,
    place     text not null references botteghe.places on delete cascade,
    month     text not null default to_char(now() at time zone 'Europe/Rome', 'YYYY-MM'),
    what      text not null,
    portrait  bigint,                                   -- to give the money back if nothing was drawn
    amount    numeric not null
);
create index on botteghe.costs (place, month);

create table botteghe.attempts (                        -- wrong passwords, kept for ten minutes
    place    text not null references botteghe.places on delete cascade,
    created  timestamptz not null default now()
);
create index on botteghe.attempts (place);

-- The evenings of the Bottega dei Volti ----------------------------------------------

create table botteghe.sessions (
    code            text primary key check (code ~ '^[0-9a-f]{16}$'),
    name            text not null,
    created         timestamptz not null default now(),
    open            boolean not null default true,
    spending_limit  numeric not null check (spending_limit between 0.5 and 50),
    spent           numeric not null default 0
);

create table botteghe.people (
    id       text primary key,
    name     text not null,
    created  timestamptz not null default now()
);

create table botteghe.devices (                         -- one browser: its code is in a cookie
    code     text primary key,
    current  text references botteghe.people on delete set null
);

create table botteghe.device_people (                   -- everybody who said their name on it
    device  text not null references botteghe.devices on delete cascade,
    person  text not null references botteghe.people on delete cascade,
    added   timestamptz not null default now(),
    primary key (device, person)
);

create table botteghe.guest_portraits (
    session   text not null references botteghe.sessions on delete cascade,
    id        bigint not null,
    person    text not null references botteghe.people on delete cascade,
    name      text not null,
    title     text not null default '',
    line      text not null default '',
    source    text not null,
    state     text not null default 'waiting' check (state in ('waiting', 'ready', 'failed')),
    error     text not null default '',
    file      text not null default '',
    draft     boolean not null default false,
    replaces  bigint,                                   -- the version this one is a new attempt of
    cost      numeric not null,                         -- to give the money back if nothing was drawn
    primary key (session, id)
);
create index on botteghe.guest_portraits (person);

-- Functions -------------------------------------------------------------------------
-- They run with the rights of who calls them. search_path is empty on purpose: every
-- name is written in full, so nobody can slip in a table with the same name.

-- What a place has spent this month (the month of Italy, not of the server).
create function botteghe.spent(place_id text) returns numeric
language sql stable set search_path = '' as $$
    select coalesce(sum(amount), 0) from botteghe.costs
    where place = place_id and month = to_char(now() at time zone 'Europe/Rome', 'YYYY-MM');
$$;

create function botteghe.set_password(place_id text, password text) returns void
language sql set search_path = '' as $$
    -- A new token too: a new password closes every open door.
    update botteghe.places
    set password_hash = extensions.crypt(password, extensions.gen_salt('bf', 10)),
        token = encode(extensions.gen_random_bytes(32), 'hex')
    where id = place_id;
$$;

create function botteghe.create_place(place_id text, owner text, keeper text, kind text, look jsonb,
                                      password text, monthly_limit numeric, address text) returns void
language plpgsql set search_path = '' as $$
begin
    insert into botteghe.places (id, owner, keeper, kind, look, monthly_limit, address, password_hash, token)
    values (place_id, owner, keeper, kind, look, monthly_limit, address, '', '');
    perform botteghe.set_password(place_id, password);
end $$;

-- {"token": ...}, {"refused": "attempts"} or {"refused": "password"}.
create function botteghe.enter_place(place_id text, password text) returns jsonb
language plpgsql set search_path = '' as $$
declare
    door botteghe.places;
begin
    -- The locked row puts the attempts in a queue: a thousand together count a thousand.
    select * into door from botteghe.places where id = place_id for update;
    if not found then
        return jsonb_build_object('refused', 'place');
    end if;
    delete from botteghe.attempts where created < now() - interval '10 minutes';
    if (select count(*) from botteghe.attempts where place = place_id) >= 10 then
        return jsonb_build_object('refused', 'attempts');
    end if;
    if door.password_hash = extensions.crypt(password, door.password_hash) then
        delete from botteghe.attempts where place = place_id;
        return jsonb_build_object('token', door.token);
    end if;
    insert into botteghe.attempts (place) values (place_id);
    return jsonb_build_object('refused', 'password');
end $$;

-- Takes a place on the wall and its cost, before anything is paid for.
-- {"id": ..., "memory": ...} or {"refused": "money" | "queue"}.
create function botteghe.start_portrait(place_id text, name text, source text, style text, trail jsonb,
                                        cost numeric, longest_queue integer) returns jsonb
language plpgsql set search_path = '' as $$
declare
    place botteghe.places;
    key bigint;
begin
    select * into strict place from botteghe.places where id = place_id for update;
    if botteghe.spent(place_id) + cost > place.monthly_limit then
        return jsonb_build_object('refused', 'money');
    end if;
    if (select count(*) from botteghe.portraits p where p.place = place_id and p.state = 'waiting') >= longest_queue then
        return jsonb_build_object('refused', 'queue');
    end if;
    select greatest((extract(epoch from clock_timestamp()) * 1000)::bigint, coalesce(max(p.id), 0) + 1)
        into key from botteghe.portraits p where p.place = place_id;
    insert into botteghe.portraits (place, id, name, source, style)
        values (place_id, key, start_portrait.name, case when place.learning then start_portrait.source else '' end,
                case when place.learning then start_portrait.style else '' end);
    insert into botteghe.costs (place, what, portrait, amount) values (place_id, 'ritratto', key, cost);
    if place.learning then
        insert into botteghe.choices (place, portrait, question, offered, chosen, how)
        select place_id, key, c ->> 'question', c -> 'offered', c ->> 'chosen', c ->> 'how'
        from jsonb_array_elements(trail) c;
    end if;
    -- As text: JavaScript would round such a long number.
    return jsonb_build_object('id', key::text, 'memory', place.memory);
end $$;

-- The end of a portrait, good or bad. False if nobody is waiting for it any more
-- (removed, or given up): then the image must be thrown away.
create function botteghe.finish_portrait(place_id text, portrait_id bigint, new_state text, error text, title text,
                                         line text, description text, file text, memory integer, refund boolean) returns boolean
language plpgsql set search_path = '' as $$
declare
    place botteghe.places;
begin
    select * into place from botteghe.places where id = place_id for update;
    update botteghe.portraits p
    set state = new_state, error = finish_portrait.error, title = finish_portrait.title, line = finish_portrait.line,
        file = finish_portrait.file,
        -- The memory may have been wiped or switched off in the meantime.
        description = case when new_state = 'ready' and place.learning and place.memory = finish_portrait.memory and p.style <> ''
                           then finish_portrait.description else '' end
    where p.place = place_id and p.id = portrait_id and p.state = 'waiting';
    if not found then
        return false;
    end if;
    if refund then
        delete from botteghe.costs c where c.place = place_id and c.portrait = portrait_id;
    end if;
    return true;
end $$;

-- Kept or discarded. Null: no such portrait. True: it is time for a lesson.
create function botteghe.judge_portrait(place_id text, portrait_id bigint, verdict text, reason text,
                                        lesson_every integer) returns boolean
language plpgsql set search_path = '' as $$
declare
    place botteghe.places;
    lesson boolean;
begin
    select * into place from botteghe.places where id = place_id for update;
    update botteghe.portraits p
    set verdict = judge_portrait.verdict,
        reason = case when place.learning and judge_portrait.verdict = 'discarded' then judge_portrait.reason else '' end
    where p.place = place_id and p.id = portrait_id and p.state = 'ready';
    if not found then
        return null;
    end if;
    if not place.learning then
        return false;
    end if;
    lesson := place.judged + 1 >= lesson_every;
    update botteghe.places set judged = case when lesson then 0 else place.judged + 1 end where id = place_id;
    return lesson;
end $$;

-- The learned tastes are written again from the start, unless the memory was wiped,
-- or switched off, while Claude was reading.
create function botteghe.save_lesson(place_id text, seen_memory integer, new_tastes jsonb, new_ideas jsonb) returns void
language plpgsql set search_path = '' as $$
begin
    update botteghe.places set ideas = new_ideas where id = place_id and memory = seen_memory and learning;
    if not found then
        return;
    end if;
    delete from botteghe.tastes where place = place_id and state = 'learned';
    insert into botteghe.tastes (place, text, state)
    select place_id, t, 'learned' from jsonb_array_elements_text(new_tastes) t
    where not exists (select 1 from botteghe.tastes k where k.place = place_id and lower(k.text) = lower(t));
end $$;

-- Wipes the memory. The portraits stay on the wall, without what they taught.
create function botteghe.forget(place_id text) returns void
language plpgsql set search_path = '' as $$
begin
    update botteghe.places set ideas = '[]', judged = 0, memory = memory + 1 where id = place_id;
    delete from botteghe.choices where place = place_id;
    delete from botteghe.tastes where place = place_id;
    delete from botteghe.look_changes where place = place_id;
    update botteghe.portraits set source = '', style = '', description = '', reason = '' where place = place_id;
end $$;

-- Somebody says their name on a device. The same name on the same device is the same person.
create function botteghe.enter_person(device_code text, new_device text, new_person text, said text,
                                      most_people integer) returns jsonb
language plpgsql set search_path = '' as $$
declare
    who text;
begin
    -- Only codes made here: a cookie with something else in it starts afresh.
    perform 1 from botteghe.devices where code = device_code for update;
    if not found then
        device_code := new_device;
        insert into botteghe.devices (code) values (device_code);
    end if;
    select p.id into who from botteghe.device_people d join botteghe.people p on p.id = d.person
        where d.device = device_code and lower(p.name) = lower(said) limit 1;
    if who is null then
        if (select count(*) from botteghe.device_people where device = device_code) >= most_people then
            return jsonb_build_object('refused', 'people');
        end if;
        who := new_person;
        insert into botteghe.people (id, name) values (who, said);
        insert into botteghe.device_people (device, person) values (device_code, who);
    end if;
    update botteghe.devices set current = who where code = device_code;
    return jsonb_build_object('device', device_code, 'id', who, 'name', said);
end $$;

-- The portraits that carried the old name take the new one; the others keep the name
-- of a character, chosen on purpose.
create function botteghe.rename_person(person_id text, new_name text) returns void
language plpgsql set search_path = '' as $$
declare
    old_name text;
begin
    select name into old_name from botteghe.people where id = person_id for update;
    update botteghe.people set name = new_name where id = person_id;
    update botteghe.guest_portraits set name = new_name where person = person_id and name = old_name;
end $$;

-- As start_portrait, on the common limit of an evening. {"id": ...} or
-- {"refused": "closed" | "money" | "queue"}.
create function botteghe.start_guest_portrait(session_code text, person_id text, name text, source text, replaces bigint,
                                              cost numeric, longest_queue integer) returns jsonb
language plpgsql set search_path = '' as $$
declare
    evening botteghe.sessions;
    key bigint;
begin
    select * into strict evening from botteghe.sessions where code = session_code for update;
    if not evening.open then
        return jsonb_build_object('refused', 'closed');
    end if;
    if evening.spent + cost > evening.spending_limit then
        return jsonb_build_object('refused', 'money');
    end if;
    if (select count(*) from botteghe.guest_portraits g where g.session = session_code and g.state = 'waiting') >= longest_queue then
        return jsonb_build_object('refused', 'queue');
    end if;
    select greatest((extract(epoch from clock_timestamp()) * 1000)::bigint, coalesce(max(g.id), 0) + 1)
        into key from botteghe.guest_portraits g where g.session = session_code;
    insert into botteghe.guest_portraits (session, id, person, name, source, replaces, cost)
        values (session_code, key, person_id, start_guest_portrait.name, start_guest_portrait.source,
                start_guest_portrait.replaces, start_guest_portrait.cost);
    update botteghe.sessions set spent = spent + cost where code = session_code;
    return jsonb_build_object('id', key::text);
end $$;

create function botteghe.finish_guest_portrait(session_code text, portrait_id bigint, new_state text, error text, title text,
                                               line text, file text, refund boolean) returns boolean
language plpgsql set search_path = '' as $$
declare
    done botteghe.guest_portraits;
begin
    -- First the evening and then the portrait, like everybody else: two requests that
    -- lock the same rows in a different order would wait for each other for ever.
    perform 1 from botteghe.sessions where code = session_code for update;
    update botteghe.guest_portraits g
    set state = new_state, error = finish_guest_portrait.error, title = finish_guest_portrait.title,
        line = finish_guest_portrait.line, file = finish_guest_portrait.file
    where g.session = session_code and g.id = portrait_id and g.state = 'waiting'
    returning * into done;
    if not found then
        return false;
    end if;
    if refund then
        update botteghe.sessions set spent = greatest(0, spent - done.cost) where code = session_code;
    end if;
    -- The version it takes the place of goes to the drafts only now that the new one is
    -- there: if the new attempt fails, the old one is still in the gallery.
    if new_state = 'ready' and done.replaces is not null then
        update botteghe.guest_portraits g set draft = true
        where g.person = done.person and g.id = done.replaces;
    end if;
    return true;
end $$;

create function botteghe.add_session_cost(session_code text, amount numeric) returns void
language sql set search_path = '' as $$
    update botteghe.sessions set spent = spent + amount where code = session_code;
$$;

-- The key ----------------------------------------------------------------------------

create role botteghe_app nologin noinherit;
grant botteghe_app to authenticator;                    -- the web door of Supabase may become it

grant usage on schema botteghe to botteghe_app;
grant select, insert, update, delete on all tables in schema botteghe to botteghe_app;
revoke all on all functions in schema botteghe from public;
grant execute on all functions in schema botteghe to botteghe_app;
grant usage on schema extensions to botteghe_app;       -- for the passwords (pgcrypto)

-- A second lock: with row level security on, whoever is not named here sees no rows
-- even if a grant is given by mistake one day.
do $$
declare
    t text;
begin
    for t in select tablename from pg_tables where schemaname = 'botteghe' loop
        execute format('alter table botteghe.%I enable row level security', t);
        execute format('create policy "only the shops" on botteghe.%I to botteghe_app using (true) with check (true)', t);
    end loop;
end $$;

-- The images: one private bucket, and a rule that stops this role at its door.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('botteghe', 'botteghe', false, 10485760, array['image/png', 'image/jpeg', 'image/webp']);

grant usage on schema storage to botteghe_app;
grant select, insert, update, delete on storage.objects to botteghe_app;
grant select on storage.buckets to botteghe_app;
create policy "the shops see their bucket" on storage.buckets for select to botteghe_app using (id = 'botteghe');
create policy "the shops use their bucket" on storage.objects for all to botteghe_app
    using (bucket_id = 'botteghe') with check (bucket_id = 'botteghe');

commit;
