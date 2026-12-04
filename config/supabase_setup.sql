-- Cole TUDO isto no "SQL Editor" do Supabase e clique em RUN (uma vez só).

create table if not exists jarvis_turnos (
  uid     text primary key,
  ts      text not null,
  quem    text not null,
  texto   text not null,
  sessao  text,
  criado  timestamptz default now()
);
create index if not exists ix_jarvis_turnos_ts on jarvis_turnos (ts desc);

create table if not exists jarvis_kv (
  chave      text primary key,
  valor      text,
  atualizado text
);

-- Ninguém de fora consegue ler: só quem tem a chave SECRETA (que fica só no seu PC).
alter table jarvis_turnos enable row level security;
alter table jarvis_kv     enable row level security;
