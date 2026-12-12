import asyncio
from uuid import uuid4

from kiara_api import ads_browser as ab

CAMPAIGN = {"name": "Kiara · Natal", "daily_cents": 2550, "start": "15/12/2026", "end": "28/12/2026",
            "final_url": "https://sorriso.com.br", "location": "Rua A, Campinas",
            "google": {"keywords": ["dentista campinas", "clareamento"], "headlines": ["Dentista em Campinas", "Agende hoje", "Sorria"],
                       "descriptions": ["Avaliação gratuita.", "Perto de você."]}}


def service():
    svc = ab.AdsBrowserService(None)

    async def handover(organization_id, run_id, note):
        return {"action": "review", "say": note}

    async def mark(organization_id, run_id, key):
        svc.marked = key

    svc._handover, svc._mark = handover, mark
    return svc


def test_tasks_follow_the_approved_campaign():
    tasks = ab.build_tasks(CAMPAIGN)
    keys = [task["key"] for task in tasks]
    assert keys[0] == "objective" and keys[-1] == "review"
    assert {"headline_1", "headline_3", "description_2", "budget"} <= set(keys)
    assert next(task for task in tasks if task["key"] == "budget")["value"] == "25,50"
    assert next(task for task in tasks if task["key"] == "keywords")["value"] == "dentista campinas\nclareamento"
    assert all(task["agent"] in ab.AGENTS for task in tasks)


def test_page_key_hides_ids_and_accents():
    assert ab.page_key("https://ads.google.com/aw/campaigns/new/123456?ocid=9", "Seleção de Campanha") == "/aw/campaigns/new/#|selecao de campanha"


def test_recipes_never_keep_client_values():
    task = {"key": "location", "value": "Rua A, Campinas"}
    assert ab.recipe_label(task, {"label": "Campinas, SP, Brasil"}) == ""
    assert ab.recipe_label({"key": "headline_1", "value": "Agende hoje"}, {"label": "Título"}) == "titulo"


def test_never_clicks_publish_or_billing():
    assert ab.forbidden({"label": "Publicar campanha"})
    assert ab.forbidden({"label": "Informações de pagamento"})
    assert not ab.forbidden({"label": "Próxima"})
    assert ab.FORBIDDEN_PATHS.search("https://ads.google.com/aw/billing/summary")


def test_model_points_but_campaign_decides_the_words():
    svc, tasks = service(), ab.build_tasks(CAMPAIGN)
    elements = [{"i": 0, "label": "Título", "tag": "input", "role": "", "value": ""},
                {"i": 1, "label": "Publicar campanha", "tag": "button", "role": "", "value": ""}]
    run = uuid4()
    typed = asyncio.run(svc._checked("org", run, {"action": "type", "task": "headline_2", "i": 0, "text": "Inventado pelo modelo"},
                                     tasks, elements, "p"))
    assert typed["text"] == "Agende hoje" and typed["agent"] == "titulos" and typed["source"] == "claude"
    publish = asyncio.run(svc._checked("org", run, {"action": "click", "task": "nav", "i": 1}, tasks, elements, "p"))
    assert publish["action"] == "review"
    asyncio.run(svc._checked("org", run, {"action": "skip", "task": "networks"}, tasks, elements, "p"))
    assert svc.marked == "networks"
    assert asyncio.run(svc._checked("org", run, None, tasks, elements, "p"))["action"] == "wait"


def test_learned_recipe_finds_the_next_empty_box():
    recipe = {"label": "titulo", "role": "", "tag": "input"}
    elements = [{"i": 3, "label": "Título", "tag": "input", "role": "", "value": "Dentista em Campinas"},
                {"i": 4, "label": "Título", "tag": "input", "role": "", "value": ""}]
    assert ab.match_recipe(recipe, elements, typing=True)["i"] == 4
    assert ab.match_recipe(recipe, elements, typing=False)["i"] == 3
