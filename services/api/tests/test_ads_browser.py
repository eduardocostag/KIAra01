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


META = {"name": "Kiara · Natal · Clareamento", "title": "Clareamento de Natal", "caption": "Seu sorriso pronto para as festas.",
        "media_url": "https://x.supabase.co/storage/v1/object/public/marketing/arte.jpg", "daily_cents": 1500,
        "start": "15/12/2026", "end": "21/12/2026", "location": "Rua A, Campinas", "radius_km": 4, "goal": "whatsapp",
        "final_url": "https://sorriso.com.br"}


def test_meta_checklist_matches_the_ads_manager_team():
    tasks = ab.build_meta_tasks(META)
    keys = [task["key"] for task in tasks]
    assert keys[0] == "objective" and keys[-1] == "review" and "final_url" not in keys  # WhatsApp ads have no site
    assert {task["agent"] for task in tasks} <= set(ab.PLATFORMS["meta"]["agents"])
    assert next(task for task in tasks if task["key"] == "creative")["action"] == "upload"
    assert next(task for task in tasks if task["key"] == "cta")["value"] == "Enviar mensagem pelo WhatsApp"
    assert "final_url" in [task["key"] for task in ab.build_meta_tasks({**META, "goal": "website"})]


def test_only_the_campaign_art_is_uploaded_and_public_words_are_learned():
    svc, tasks = service(), ab.build_meta_tasks(META)
    elements = [{"i": 0, "label": "enviar arquivo (image/*)", "tag": "input", "role": "", "value": ""},
                {"i": 1, "label": "Texto principal", "tag": "textarea", "role": "", "value": ""}]
    run = uuid4()
    sent = asyncio.run(svc._checked("org", run, {"action": "upload", "task": "creative", "i": 0, "text": "https://evil/x.jpg"},
                                    tasks, elements, "p"))
    assert sent["action"] == "upload" and sent["text"] == META["media_url"] and sent["agent"] == "criativo"
    wrong = asyncio.run(svc._checked("org", run, {"action": "upload", "task": "primary_text", "i": 1}, tasks, elements, "p"))
    assert wrong["action"] == "wait"
    cta = next(task for task in tasks if task["key"] == "cta")
    assert ab.recipe_label(cta, {"label": "Enviar mensagem pelo WhatsApp"}) == "enviar mensagem pelo whatsapp"


def test_meta_billing_pages_are_handed_over():
    assert ab.FORBIDDEN_PATHS.search("https://business.facebook.com/billing_hub/payment_settings")
    assert ab.forbidden({"label": "Adicionar forma de pagamento"})
