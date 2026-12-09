"""Organizing conversations (resolved / snoozed) against the real database, as the restricted app role."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.http.errors import ApiError
from kiara_api.unified_inbox import TriageChange, UnifiedInboxRepository, ingest_message

from test_attendance_db import OWNER_URL, URL, workspace

pytestmark = pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")


def run(coroutine):
    return asyncio.run(coroutine)


def test_resolve_snooze_and_reopen_are_kept_and_shown_with_the_thread():
    postgres, org = PostgresRepository(URL), workspace()
    inbox = UnifiedInboxRepository(postgres)

    async def scenario():
        async with postgres._transaction(org) as connection:
            stored = await ingest_message(connection, org, channel="whatsapp", identity="5511977776666", external_id="t1",
                                          text="quanto custa?", occurred_at=datetime.now(UTC), direction="inbound", name="Paulo")
        thread = stored["thread_id"]
        resolved = await inbox.triage(org, thread, TriageChange(action="resolve"))
        assert set(resolved["triage"]) == {"handled_at"}
        assert (await postgres.get_thread(org, thread))["triage"]["handled_at"] == resolved["triage"]["handled_at"]
        listed = [item for item in await postgres.list_threads(org) if item["id"] == thread][0]
        assert "handled_at" in listed["triage"]

        until = datetime.now(UTC) + timedelta(days=1)
        snoozed = await inbox.triage(org, thread, TriageChange(action="snooze", until=until))
        assert datetime.fromisoformat(snoozed["triage"]["snoozed_until"]) == until and "handled_at" not in snoozed["triage"]
        with pytest.raises(ApiError):
            await inbox.triage(org, thread, TriageChange(action="snooze", until=datetime.now(UTC) - timedelta(minutes=1)))
        with pytest.raises(ApiError):
            await inbox.triage(org, thread, TriageChange(action="snooze", until=datetime.now(UTC) + timedelta(days=91)))
        await inbox.triage(org, thread, TriageChange(action="reopen"))
        assert (await postgres.get_thread(org, thread))["triage"] == {}
        with pytest.raises(ApiError):
            await inbox.triage(org, "00000000-0000-4000-8000-000000000000", TriageChange(action="resolve"))

    run(scenario())
