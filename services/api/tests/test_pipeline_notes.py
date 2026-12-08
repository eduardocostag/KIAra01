from __future__ import annotations

import pytest
from kiara_api.adapters.pipeline_memory import InMemoryPipelineRepository
from kiara_api.http.routes.pipeline import PipelineUpdate
from pydantic import ValidationError


@pytest.mark.asyncio
async def test_notes_are_saved_on_the_consumer_and_isolated_by_organization() -> None:
    entries = [
        {
            "id": "entry-a",
            "organization_id": "org-a",
            "consumer": {"id": "consumer-a", "display_name": "Cliente A", "instagram_username": None},
            "stage": "new",
            "next_action": None,
            "version": 1,
            "updated_at": "2026-09-23T12:00:00Z",
        },
        {
            "id": "entry-b",
            "organization_id": "org-b",
            "consumer": {"id": "consumer-b", "display_name": "Cliente B", "instagram_username": None},
            "stage": "new",
            "next_action": None,
            "version": 1,
            "updated_at": "2026-09-23T12:00:00Z",
        },
    ]
    repository = InMemoryPipelineRepository(entries)

    outcome, saved = await repository.update_entry("org-a", "entry-a", "notes-save-00001", 1, {"notes": "  Retornar sexta.  "})

    assert outcome == "updated"
    assert saved is not None
    assert saved["consumer"]["notes"] == "Retornar sexta."
    assert saved["version"] == 2
    assert (await repository.list_entries("org-b"))[0]["consumer"].get("notes") is None


@pytest.mark.asyncio
async def test_notes_can_be_cleared_without_changing_other_consumer_fields() -> None:
    entries = [{
        "id": "entry-a",
        "organization_id": "org-a",
        "consumer": {"id": "consumer-a", "display_name": "Cliente A", "instagram_username": "cliente.a", "notes": "Antiga"},
        "stage": "qualified",
        "next_action": "Ligar",
        "version": 3,
        "updated_at": "2026-09-23T12:00:00Z",
    }]
    repository = InMemoryPipelineRepository(entries)

    _, saved = await repository.update_entry("org-a", "entry-a", "notes-clear-0001", 3, {"notes": None})

    assert saved is not None
    assert saved["consumer"]["notes"] is None
    assert saved["consumer"]["instagram_username"] == "cliente.a"
    assert saved["stage"] == "qualified"
    assert saved["next_action"] == "Ligar"


def test_notes_have_a_server_side_length_limit() -> None:
    with pytest.raises(ValidationError):
        PipelineUpdate(notes="x" * 5001)


@pytest.mark.asyncio
async def test_notes_merge_over_the_latest_pipeline_version_without_conflict() -> None:
    entries = [{
        "id": "entry-a",
        "organization_id": "org-a",
        "consumer": {"id": "consumer-a", "display_name": "Cliente A", "instagram_username": None},
        "stage": "contacted",
        "next_action": "Retornar amanhã",
        "version": 8,
        "updated_at": "2026-09-23T12:00:00Z",
    }]
    repository = InMemoryPipelineRepository(entries)

    outcome, saved = await repository.update_entry("org-a", "entry-a", "stale-note-save-01", 3, {"notes": "Cliente pediu proposta."})

    assert outcome == "updated"
    assert saved is not None
    assert saved["consumer"]["notes"] == "Cliente pediu proposta."
    assert saved["stage"] == "contacted"
    assert saved["next_action"] == "Retornar amanhã"
    assert saved["version"] == 9


@pytest.mark.asyncio
async def test_a_phone_without_whatsapp_is_remembered_without_a_version_check() -> None:
    entries = [{"id": "entry-a", "organization_id": "org-a",
                "consumer": {"id": "consumer-a", "display_name": "Pizzaria", "instagram_username": None, "phone": "+5551991530226"},
                "stage": "new", "next_action": None, "version": 3, "updated_at": "2026-12-08T12:00:00Z"}]
    repository = InMemoryPipelineRepository(entries)
    outcome, saved = await repository.update_entry("org-a", "entry-a", "no-whatsapp-00001", 0, {"no_whatsapp": True})
    assert outcome == "updated" and saved["consumer"]["no_whatsapp"] is True and saved["consumer"]["phone"] == "+5551991530226"
    outcome, saved = await repository.update_entry("org-a", "entry-a", "no-whatsapp-00002", 0, {"no_whatsapp": False})
    assert "no_whatsapp" not in saved["consumer"]
    assert PipelineUpdate(no_whatsapp=True).model_dump(exclude_unset=True) == {"no_whatsapp": True}
