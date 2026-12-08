from kiara_api.hunter_research import (
    extract_contacts,
    lead_identities,
    merge_public_contacts,
    normalize_result,
)


def test_whatsapp_written_as_text_on_a_site_becomes_the_whatsapp_link():
    contacts = extract_contacts("Telefone: (51) 3276-4240 | WhatsApp: (51) 99153-0226")
    assert contacts["whatsapp_url"] == "https://wa.me/5551991530226"
    assert contacts["phone"] == "+5551991530226"


def test_whatsapp_label_on_a_landline_is_not_turned_into_a_link():
    contacts = extract_contacts("WhatsApp e telefone: (51) 3276-4240")
    assert contacts["whatsapp_url"] is None


def test_a_mobile_found_later_replaces_the_maps_landline_and_keeps_it_as_second_number():
    data = {"phone": "+555132764240"}
    merge_public_contacts(data, {"phone": "+5551991530226"})
    assert data == {"phone": "+5551991530226", "landline_phone": "+555132764240"}
    keys = lead_identities({"public_data": data})
    assert {"phone:51991530226", "phone:5132764240"} <= keys


def test_a_landline_never_replaces_a_mobile():
    data = {"phone": "+5551991530226"}
    merge_public_contacts(data, {"phone": "+555132764240"})
    assert data == {"phone": "+5551991530226"}


def test_mobile_in_an_instagram_bio_is_read_without_a_label():
    row = normalize_result({"source": "instagram", "url": "https://www.instagram.com/pizzaria/",
                            "summary": "Pizzaria artesanal. Pedidos 51 99153-0226", "public_data": {}})
    assert row["public_data"]["phone"] == "51991530226"


def test_unlabeled_numbers_on_web_pages_still_need_a_label():
    row = normalize_result({"source": "web", "url": "https://exemplo.com.br/", "summary": "Protocolo 51 99153-0226",
                            "public_data": {}})
    assert not row["public_data"]["phone"]
