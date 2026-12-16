"""Direct-mode tests (gltest). Run: pytest tests/ -v"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

CONTRACT = str(Path(__file__).resolve().parent.parent / "contracts" / "pledge_registry.py")
PREFIX = "https://github.com/acme/rocket/releases"
EVIDENCE = PREFIX + "/tag/v2.0.0"
STATEMENT = "Acme will publish release v2.0.0 of the rocket repository"
T0 = "2026-12-01T00:00:00Z"
DEADLINE = int(datetime(2026, 12, 20, tzinfo=timezone.utc).timestamp())
GRACE = 2 * 86400
BEFORE = "2026-12-10T00:00:00Z"
IN_GRACE = "2026-12-21T00:00:00Z"
AFTER = "2026-12-23T00:00:00Z"

PAGE_OK = "Releases - acme/rocket  v2.0.0  Latest  Released this Dec 9 - 42 commits to main since this release. Rocket v2.0.0 is out with the new engine."
PAGE_OTHER = "Releases - acme/rocket  v1.9.3  Latest  Released Nov 2. Bug fixes."
QUOTE = "Rocket v2.0.0 is out with the new engine."


def web(vm, body):
    vm.mock_web(r"github\.com/acme/rocket", {"method": "GET", "status": 200, "body": body})


def llm(vm, kept, quote="", date="", date_quote=""):
    vm.mock_llm(r"public pledge", '{"kept": %s, "quote": "%s", "date": "%s", "date_quote": "%s"}'
                % ("true" if kept else "false", quote, date, date_quote))


def setup_mocks(vm, body, kept, quote="", date="", date_quote=""):
    vm.clear_mocks()
    web(vm, body)
    llm(vm, kept, quote, date, date_quote)


@pytest.fixture
def reg(direct_vm, direct_deploy):
    direct_vm.warp(T0)
    c = direct_deploy(CONTRACT)
    c.make_pledge("rocket-v2", STATEMENT, PREFIX, DEADLINE, GRACE)
    return c


# ---------------------------------------------------------------- creating

def test_make_pledge_and_read(reg):
    p = reg.get_pledge("rocket-v2")
    assert p["status"] == "open" and p["statement"] == STATEMENT
    assert p["deadline"] == DEADLINE and p["grace_s"] == GRACE and p["attempts"] == 0


@pytest.mark.parametrize(
    "args, msg",
    [
        (("Bad Id", STATEMENT, PREFIX, DEADLINE, 0), "pledge_id"),
        (("x", "too short", PREFIX, DEADLINE, 0), "statement"),
        (("x", STATEMENT, "http://github.com/acme", DEADLINE, 0), "evidence_prefix"),
        (("x", STATEMENT, "https://localhost/x", DEADLINE, 0), "evidence_prefix"),
        (("x", STATEMENT, PREFIX, int(datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()), 0), "deadline"),
        (("x", STATEMENT, PREFIX, DEADLINE, 30 * 86400), "grace_s"),
    ],
)
def test_make_pledge_rejects_bad_params(direct_vm, direct_deploy, args, msg):
    direct_vm.warp(T0)
    c = direct_deploy(CONTRACT)
    with direct_vm.expect_revert(msg):
        c.make_pledge(*args)


def test_duplicate_pledge(direct_vm, reg):
    with direct_vm.expect_revert("already exists"):
        reg.make_pledge("rocket-v2", STATEMENT, PREFIX, DEADLINE, GRACE)


# ---------------------------------------------------------------- evidence

def test_evidence_proves_pledge(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "kept"
    p = reg.get_pledge("rocket-v2")
    assert p["status"] == "kept" and p["proof_url"] == EVIDENCE and p["proof_quote"] == QUOTE
    assert reg.get_record(reg.get_pledge("rocket-v2")["owner"]) == {"kept": 1, "broken": 0}


def test_evidence_not_shown_counts_attempt(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OTHER, False)
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "not_shown"
    p = reg.get_pledge("rocket-v2")
    assert p["status"] == "open" and p["attempts"] == 1


def test_hallucinated_quote_is_dropped_by_leader(direct_vm, reg):
    # The LLM says "kept" but its quote is not on the page.
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OTHER, True, "Rocket v2.0.0 is out with the new engine.")
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "not_shown"
    assert reg.get_pledge("rocket-v2")["status"] == "open"


def test_too_short_quote_is_dropped(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, "v2.0.0")
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "not_shown"


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/rocket-evil/releases",
        "https://github.com/acme/rocket/releasesX",
        "https://evil.example/acme/rocket/releases",
        "https://github.com/acme/rocket/releases/../../../evil@x",
        "https://github.com/acme/rocket/releases/../../evil/fake/releases",
        "http://github.com/acme/rocket/releases/tag/v2.0.0",
    ],
)
def test_evidence_must_be_under_prefix(direct_vm, reg, url):
    direct_vm.warp(BEFORE)
    with direct_vm.expect_revert("evidence_prefix"):
        reg.submit_evidence("rocket-v2", url)


PAGE_DATED = PAGE_OK + " Published 2026-12-18 by acme-bot."
PAGE_LATE = PAGE_OK + " Published 2026-12-21 by acme-bot."


def test_grace_needs_on_time_date(direct_vm, reg):
    # In the grace period a page that just shows the release is not enough.
    direct_vm.warp(IN_GRACE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "not_shown"


def test_grace_accepts_on_time_dated_proof(direct_vm, reg):
    direct_vm.warp(IN_GRACE)
    setup_mocks(direct_vm, PAGE_DATED, True, QUOTE, "2026-12-18", "Published 2026-12-18")
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "kept"
    assert reg.get_pledge("rocket-v2")["proof_date_quote"] == "Published 2026-12-18"


def test_grace_rejects_late_fulfilment(direct_vm, reg):
    # Fulfilled on the 21st, deadline the 20th: the LLM claiming it is on time
    # does not help, the date is checked in code.
    direct_vm.warp(IN_GRACE)
    setup_mocks(direct_vm, PAGE_LATE, True, QUOTE, "2026-12-21", "Published 2026-12-21")
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "not_shown"


def test_grace_rejects_invented_date(direct_vm, reg):
    # On-time date that is not on the page.
    direct_vm.warp(IN_GRACE)
    setup_mocks(direct_vm, PAGE_LATE, True, QUOTE, "2026-12-18", "Published 2026-12-18")
    assert reg.submit_evidence("rocket-v2", EVIDENCE) == "not_shown"


def test_validator_rejects_date_quote_missing_from_its_page(direct_vm, reg):
    direct_vm.warp(IN_GRACE)
    setup_mocks(direct_vm, PAGE_DATED, True, QUOTE, "2026-12-18", "Published 2026-12-18")
    reg.submit_evidence("rocket-v2", EVIDENCE)
    assert direct_vm.run_validator() is True
    # Validator's copy has no date; its own LLM is fooled into the same answer.
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE, "2026-12-18", "Published 2026-12-18")
    assert direct_vm.run_validator() is False


def test_validator_rejects_missing_date_quote_in_grace(direct_vm, reg):
    direct_vm.warp(IN_GRACE)
    setup_mocks(direct_vm, PAGE_DATED, True, QUOTE, "2026-12-18", "Published 2026-12-18")
    reg.submit_evidence("rocket-v2", EVIDENCE)
    assert direct_vm.run_validator(leader_result={"kept": True, "quote": QUOTE, "date_quote": ""}) is False


def test_evidence_window_closes(direct_vm, reg):
    direct_vm.warp(AFTER)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    with direct_vm.expect_revert("window closed"):
        reg.submit_evidence("rocket-v2", EVIDENCE)


def test_no_evidence_after_settled(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    with direct_vm.expect_revert("already settled"):
        reg.submit_evidence("rocket-v2", EVIDENCE)


def test_attempt_cap(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OTHER, False)
    for _ in range(20):
        reg.submit_evidence("rocket-v2", EVIDENCE)
    with direct_vm.expect_revert("too many"):
        reg.submit_evidence("rocket-v2", EVIDENCE)


# --------------------------------------------------------------- consensus

def test_validator_agrees_on_kept(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    assert direct_vm.run_validator() is True


def test_validator_agrees_on_not_shown(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OTHER, False)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    assert direct_vm.run_validator() is True


def test_validator_rejects_quote_missing_from_its_page(direct_vm, reg):
    # Leader claims kept with a quote; the validator's page does not contain it,
    # even though the validator's own LLM is (wrongly) fooled into "kept".
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    setup_mocks(direct_vm, PAGE_OTHER, True, QUOTE)
    assert direct_vm.run_validator() is False


def test_validator_rejects_forged_results(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OTHER, False)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    assert direct_vm.run_validator(leader_result={"kept": True, "quote": QUOTE, "date_quote": ""}) is False
    assert direct_vm.run_validator(leader_result={"kept": False, "quote": "", "date_quote": "", "x": 1}) is False
    assert direct_vm.run_validator(leader_result={"kept": False, "quote": "", "date_quote": "x"}) is False
    assert direct_vm.run_validator(leader_result={"kept": False, "quote": ""}) is False
    assert direct_vm.run_validator(leader_result="kept") is False


def test_validator_rejects_verdict_flip(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    setup_mocks(direct_vm, PAGE_OK, False)
    assert direct_vm.run_validator() is False


def test_validator_rejects_leader_error(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    assert direct_vm.run_validator(leader_error=Exception("boom")) is False


# ----------------------------------------------------------------- failing

def test_mark_broken_after_grace(direct_vm, reg, direct_bob):
    direct_vm.warp(AFTER)
    direct_vm.sender = direct_bob          # anyone may settle a broken pledge
    reg.mark_broken("rocket-v2")
    assert reg.get_pledge("rocket-v2")["status"] == "broken"
    assert reg.get_record(reg.get_pledge("rocket-v2")["owner"]) == {"kept": 0, "broken": 1}


def test_mark_broken_too_early(direct_vm, reg):
    direct_vm.warp(IN_GRACE)
    with direct_vm.expect_revert("has not passed"):
        reg.mark_broken("rocket-v2")


def test_cannot_break_kept_pledge(direct_vm, reg):
    direct_vm.warp(BEFORE)
    setup_mocks(direct_vm, PAGE_OK, True, QUOTE)
    reg.submit_evidence("rocket-v2", EVIDENCE)
    direct_vm.warp(AFTER)
    with direct_vm.expect_revert("already settled"):
        reg.mark_broken("rocket-v2")


def test_withdraw_counts_as_broken(direct_vm, reg):
    reg.withdraw("rocket-v2")
    assert reg.get_pledge("rocket-v2")["status"] == "broken"
    assert reg.get_record(reg.get_pledge("rocket-v2")["owner"])["broken"] == 1


def test_only_owner_withdraws(direct_vm, reg, direct_bob):
    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("only the pledge owner"):
        reg.withdraw("rocket-v2")


def test_unknown_pledge(direct_vm, reg):
    with direct_vm.expect_revert("unknown pledge"):
        reg.get_pledge("nope")


def test_record_lookup_is_case_insensitive(direct_vm, reg):
    reg.withdraw("rocket-v2")
    owner = reg.get_pledge("rocket-v2")["owner"]
    assert reg.get_record(owner.lower()) == reg.get_record(owner.upper().replace("0X", "0x"))
    assert reg.get_record("0x0000000000000000000000000000000000000001") == {"kept": 0, "broken": 0}


def test_list_pledges_newest_first(direct_vm, reg):
    reg.make_pledge("second", STATEMENT, PREFIX, DEADLINE, GRACE)
    reg.make_pledge("third", STATEMENT, PREFIX, DEADLINE, GRACE)
    assert reg.pledge_count() == 3
    rows = reg.list_pledges(0, 2)
    assert [r["id"] for r in rows] == ["third", "second"]
    assert [r["id"] for r in reg.list_pledges(2, 10)] == ["rocket-v2"]
    assert reg.list_pledges(5, 10) == []
    assert len(reg.list_pledges(0, 1000)) == 3
