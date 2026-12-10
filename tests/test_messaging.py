from nand.agent import _is_send_action
from nand.browser_tools import _pick_person
from nand.whatsapp_tools import _CHAT_ROW

PEOPLE = [
    {"i": 0, "name": "Jenna Park", "email": "jpark@example.edu"},
    {"i": 1, "name": "Jennifer Lee", "email": "jlee@example.edu"},
    {"i": 2, "name": "Jen Ortiz", "email": "jortiz@example.edu"},
]


def test_first_name_match_beats_prefix():
    person, others = _pick_person(PEOPLE, "jen")
    assert person["name"] == "Jen Ortiz"
    assert {o["name"] for o in others} == {"Jenna Park", "Jennifer Lee"}


def test_full_name_and_address_match_exactly():
    assert _pick_person(PEOPLE, "jennifer lee")[0]["i"] == 1
    assert _pick_person(PEOPLE, "jpark@example.edu")[0]["i"] == 0


def test_unknown_person():
    assert _pick_person(PEOPLE, "zed") == (None, [])


def test_chat_rows_show_a_time_or_date():
    assert _CHAT_ROW.search("Sam Rivera 7:39 PM I'm on my way")
    assert _CHAT_ROW.search("Study group Yesterday see you")
    assert not _CHAT_ROW.search("Sam Rivera")


def test_sends_are_recognised():
    assert _is_send_action("whatsapp_send", {})
    assert _is_send_action("whatsapp_message", {"contact": "alex", "text": "hi", "send": True})
    assert _is_send_action("outlook_new_email", {"to": "sam", "subject": "s", "body": "b", "send": True})
    assert _is_send_action("browser_click", {"role": "button", "name": "Send"})


def test_drafts_are_not_sends():
    assert not _is_send_action("whatsapp_message", {"contact": "alex", "text": "hi", "send": False})
    assert not _is_send_action("outlook_new_email", {"to": "sam", "subject": "s", "body": "b", "send": False})
    assert not _is_send_action("browser_click", {"role": "button", "name": "New mail"})
