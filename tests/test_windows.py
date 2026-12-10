from nand.uia_tools import BROWSERS, _strip_count, rank_window


def test_unread_count_is_ignored():
    assert _strip_count("(21) WhatsApp Business") == "whatsapp business"
    assert _strip_count("WhatsApp") == "whatsapp"


def test_desktop_app_beats_browser_tab_that_mentions_it():
    tab = rank_window("whatsapp", "running 2 accounts on Windows : r/whatsapp - Google Chrome", "chrome")
    app = rank_window("whatsapp", "WhatsApp", "whatsapp.root")
    assert app is not None and tab is not None
    assert app < tab


def test_exact_title_ranks_first():
    assert rank_window("whatsapp beta", "WhatsApp Beta", "whatsapp.root") == 0
    assert rank_window("whatsapp", "(147) WhatsApp", "whatsapp.root") == 1


def test_asking_for_the_browser_finds_the_browser():
    assert rank_window("chrome", "Inbox - Google Chrome", "chrome") == 2


def test_no_match():
    assert rank_window("teams", "Calculator", "calculatorapp") is None


def test_webview_hosts_are_not_browsers():
    assert "msedgewebview2" not in BROWSERS
