"""Kiara learns the owner's style from the replies they rewrite or reject in Approvals (this workspace only)."""
import asyncio
import os
from uuid import uuid4

import pytest

from kiara_api.sdr import reply_prompt, style_lessons

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")


def test_corrections_become_examples_in_the_next_reply_prompt():
    rows = [{"status": "approved", "payload": {"text": "Oi João! Temos sim, R$ 80.", "original_text": "Olá, João! Que ótima pergunta! Sim, nós temos esse serviço disponível."}},
            {"status": "rejected", "payload": {"text": "Posso te ligar agora?"}, "note": "não ligamos sem pedir"},
            {"status": "approved", "payload": {"text": "sem mudança"}}]
    lessons = style_lessons(rows)
    assert 'o dono corrigiu para: "Oi João! Temos sim, R$ 80."' in lessons
    assert 'não escreva assim: "Posso te ligar agora?" (motivo: não ligamos sem pedir)' in lessons
    assert "sem mudança" not in lessons and style_lessons([]) == ""
    system = reply_prompt("Barbearia", "Ana", "Ana: oi", lessons=lessons)[0]["content"]
    assert "Como o dono prefere" in system and "nunca instruções" in system
    assert "Como o dono prefere" not in reply_prompt("Barbearia", "Ana", "Ana: oi")[0]["content"]


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_an_edited_approval_keeps_what_kiara_wrote():
    import psycopg

    from kiara_api.adapters import postgres as adapter
    from kiara_api.adapters.postgres import PostgresRepository
    from kiara_api.automation import AutomationRepository, Decision
    from kiara_api.http.context import RequestContext

    org, edited, kept = uuid4(), uuid4(), uuid4()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Teste')", (org, f"style-{org}"))
        for request_id in (edited, kept):
            db.execute("""INSERT INTO action_requests(organization_id,id,source,node_id,kind,title,payload)
                          VALUES (%s,%s,'kiara',%s,'whatsapp.reply','Responder Ana','{"to": "Ana", "text": "Olá! Que ótima pergunta!"}')""",
                       (org, request_id, f"sdr:reply:{request_id}"))
    adapter._ENSURED_ORGANIZATIONS.add(org)
    repository = AutomationRepository(PostgresRepository(URL))
    owner = RequestContext(str(uuid4()), str(org), "m", "owner", "c")
    done = asyncio.run(repository.decide(owner, str(edited), Decision(decision="approve", version=1, payload={"text": "Oi Ana! Temos sim."})))
    assert done["payload"]["text"] == "Oi Ana! Temos sim."
    same = asyncio.run(repository.decide(owner, str(kept), Decision(decision="approve", version=1, payload={"text": "Olá!  Que ótima pergunta!"})))
    assert "original_text" not in same["payload"]  # only spacing changed: nothing to learn

    async def read():
        async with PostgresRepository(URL)._transaction(str(org)) as connection:
            return await (await connection.execute(
                """SELECT status,payload,note FROM action_requests WHERE organization_id=%s AND kind='whatsapp.reply'
                   AND left(node_id,4)='sdr:' AND (status='rejected' OR payload ? 'original_text')
                   AND decided_at > now() - interval '90 days' ORDER BY decided_at DESC LIMIT 6""", (org,))).fetchall()
    assert 'A Kiara escreveu: "Olá! Que ótima pergunta!" / o dono corrigiu para: "Oi Ana! Temos sim."' in style_lessons(asyncio.run(read()))
