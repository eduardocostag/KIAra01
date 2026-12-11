"""Leads novos toda semana: the routine block starts a real search in the client's name; when it ends, the client hears."""
import asyncio
import json
import os
from uuid import uuid4

import pytest
from kiara_api.automation import AutomationRepository, Blocked, RunEnv, execute_node
from kiara_api.http.context import RequestContext

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")


def run(coroutine):
    return asyncio.run(coroutine)


async def nothing(*_args):
    return None


def env(hunt=None) -> RunEnv:
    return RunEnv(ask=nothing, leads=nothing, latest_lead=nothing, http_get=nothing, request_approval=nothing, notify=nothing, hunt=hunt)


def test_the_block_hands_its_settings_to_the_server_search():
    seen = []

    async def hunt(config):
        seen.append(config)
        return "Busca da semana começou: dentistas em Campinas."

    node = {"id": "busca", "type": "hunter.search", "config": {"query": "dentistas", "location": "Campinas", "limit": 20}}
    assert run(execute_node(node, "", env(hunt))) == ("Busca da semana começou: dentistas em Campinas.", None)
    assert seen == [{"query": "dentistas", "location": "Campinas", "limit": 20}]
    with pytest.raises(Blocked):
        run(execute_node(node, "", env()))


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_weekly_search_runs_in_the_owners_name_once_and_tells_the_client():
    import psycopg
    from kiara_api.adapters import postgres as adapter
    from kiara_api.adapters.postgres import PostgresRepository
    from kiara_api.hunter import HunterRepository

    org, owner, viewer, flow = uuid4(), uuid4(), uuid4(), uuid4()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Semana')", (org, f"wk-{org}"))
        for user, role in ((owner, "owner"), (viewer, "viewer")):
            db.execute("INSERT INTO users(id,identity_provider,external_subject) VALUES(%s,'test',%s)", (user, str(user)))
            db.execute("INSERT INTO memberships(organization_id,user_id,role,status) VALUES(%s,%s,%s,'active')", (org, user, role))
        db.execute("""INSERT INTO automation_flows(organization_id,id,client_key,name,definition,enabled,created_by)
                      VALUES(%s,%s,'rotina-new-leads','Rotina: Leads novos','{"nodes":[],"edges":[]}',true,%s)""", (org, flow, owner))
    adapter._ENSURED_ORGANIZATIONS.add(org)
    postgres = PostgresRepository(URL)
    repository = AutomationRepository(postgres)
    config = {"query": "dentistas", "location": "Campinas, SP", "limit": 15, "sources": "google_maps,web,tiktok"}

    text = run(repository._weekly_search(str(org), org, flow, uuid4(), config))
    assert text.startswith("Busca da semana começou: dentistas em Campinas, SP")
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        search = db.execute("SELECT id,status,requested_by,sources,result_limit,location FROM hunter_searches WHERE organization_id=%s", (org,)).fetchone()
        origin = db.execute("""SELECT metadata->>'origin' FROM audit_events WHERE organization_id=%s AND action='hunter.search.requested'""", (org,)).fetchone()
        queued = db.execute("SELECT count(*) FROM hunter_work_queue WHERE organization_id=%s", (org,)).fetchone()
        used = db.execute("SELECT used FROM usage_counters WHERE organization_id=%s AND metric='leads'", (org,)).fetchone()
    assert search[1:] == ("running", owner, ["google_maps", "web"], 15, "Campinas, SP")
    assert origin == ("routine",) and queued == (1,) and used == (15,)

    with pytest.raises(RuntimeError, match="busca em andamento"):  # one at a time: the next week tries again
        run(repository._weekly_search(str(org), org, flow, uuid4(), config))
    with pytest.raises(RuntimeError, match="o que buscar"):
        run(repository._weekly_search(str(org), org, flow, uuid4(), {"query": " "}))

    pushes = []

    class Push:
        async def notify(self, *args, **kwargs):
            pushes.append(args)

    hunter = HunterRepository(postgres, push=Push())
    context = RequestContext(user_id=str(owner), organization_id=str(org), membership_id=str(uuid4()), role="owner", correlation_id="t")
    finished = run(hunter.finish(context, str(search[0]), []))
    assert finished["status"] == "completed"
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        notice = db.execute("SELECT title,payload FROM action_requests WHERE organization_id=%s AND kind='notice'", (org,)).fetchone()
        crm = db.execute("SELECT count(*) FROM pipeline_entries WHERE organization_id=%s", (org,)).fetchone()
    assert notice[0] == "Leads novos da semana" and "Nenhum lead novo esta semana para dentistas" in notice[1]["text"]
    assert crm == (0,) and pushes == []  # nothing new: no phone notification

    # Only an owner, admin or operator can be the routine's hand: a viewer's routine does not search.
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("UPDATE memberships SET status='revoked' WHERE organization_id=%s AND user_id=%s", (org, owner))
        db.execute("UPDATE automation_flows SET created_by=%s WHERE organization_id=%s", (viewer, org))
    with pytest.raises(RuntimeError, match="não tem mais acesso"):
        run(repository._weekly_search(str(org), org, flow, uuid4(), {**config, "query": "pilates"}))
    assert json.dumps(config)  # the block config stays plain JSON
