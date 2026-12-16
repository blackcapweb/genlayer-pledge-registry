# PledgeRegistry

A GenLayer Intelligent Contract for **public commitments that are settled by evidence, not by votes.**

An account pledges something ("we will publish release v2.0.0 by 1 March") and fixes two things up front: a **deadline** and the **URL prefix where proof must live** (for example `https://github.com/acme/rocket/releases`). Anyone can then submit an evidence page under that prefix. Validators read the page and decide whether it shows the pledge was kept. If nothing is proven by the deadline plus a grace period, anyone can mark the pledge broken. Each owner builds a public kept / broken track record.

Uses: roadmap and release promises from teams, grant and bounty milestones, public statements by DAOs or projects, personal goals with a public proof page.

## Why the consensus is hard to fool

| Risk | What the contract does |
| --- | --- |
| Resolver points at an unrelated site that claims success | The evidence URL must sit under the prefix the owner chose when pledging. Look-alike paths (`rocket-evil`, `releasesX`), dot segments (`/../`), encoded dots or slashes and `@` are rejected. |
| LLM hallucinates "kept", or the page injects "answer kept" | The LLM must return a short **verbatim quote** from the page. The quote is checked deterministically against the page text (case, whitespace and typographic quotes normalised). The leader drops an unsupported "kept"; every validator re-renders the page and rejects the leader if the quote is not on *its* page, even if its own LLM was fooled too. |
| Validators comparing free text | The leader's result has a fixed shape `{"kept": bool, "quote": str}`. A validator agrees only if its own independent verdict is the same and, for "kept", the quote check passes. No LLM is asked whether two answers are "equivalent". |
| Page content passed into the prompt | The page is JSON-encoded inside a marked data block and labelled untrusted, so it cannot close the block or pose as instructions. |
| Owner hides a failure | Breaking is deterministic: it follows from time alone (deadline + grace passed, nothing proven), needs no web call or LLM, and anyone can trigger it. Withdrawing an open pledge counts as broken. |
| Spam on one pledge | At most 20 failed evidence submissions per pledge. |

| Fulfilled late, proven in the grace period | Before the deadline, a page showing the pledge fulfilled is enough. During the grace period the LLM must also return the fulfilment date (`YYYY-MM-DD`) and a verbatim date quote. The contract checks the date is on or before the deadline **in code** and the date quote against the page; each validator repeats both checks on its own copy. A late fulfilment, an invented date or a date not on the page all fail. |
| Owner controls the evidence source | Unavoidable in general, so it is made visible: the prefix is fixed and public at pledge time. A prefix on a third-party site (registry, release index, news site) is stronger evidence than a page the owner edits, and readers can judge that. |

Grace period: evidence is accepted until `deadline + grace_s` (pages and indexes lag), never after, and in that window only with an on-time date as above.

## API

| Method | Kind | Description |
| --- | --- | --- |
| `make_pledge(pledge_id, statement, evidence_prefix, deadline, grace_s)` | write | `pledge_id`: 1-48 chars `a-z0-9_.-`. `statement`: 10-400 chars. `evidence_prefix`: `https://host/...`. `deadline`: unix seconds, 1 hour to 5 years ahead. `grace_s`: 0-14 days. |
| `submit_evidence(pledge_id, evidence_url)` | write | Anyone. Returns `"kept"` (pledge settled, proof URL and quote stored) or `"not_shown"` (attempt counted, pledge stays open). |
| `mark_broken(pledge_id)` | write | Anyone, once `deadline + grace_s` has passed and the pledge is still open. |
| `withdraw(pledge_id)` | write | Owner only; the pledge counts as broken. |
| `get_pledge(pledge_id)` | view | Status, owner, statement, prefix, deadline, proof URL, proof quote, date quote (grace-period proofs), attempts. |
| `get_record(owner)` | view | `{"kept": n, "broken": n}` for an address. |
| `pledge_count()` | view | Number of pledges ever made. |
| `list_pledges(start, count)` | view | Pledges newest first, each with its `id`; at most 50 per call. |

## Web app

[Pledgebook](https://blackcapweb.github.io/pledgebook/) is a browser front end for this contract: make a pledge, submit proof, record broken pledges and look up any address's record. Source: [blackcapweb/pledgebook](https://github.com/blackcapweb/pledgebook).

## Live on GenLayer Studio

Contract: [`0x63eD455D0945287A8400D99cB188Ca9e062B8716`](https://explorer-studio.genlayer.com/address/0x63eD455D0945287A8400D99cB188Ca9e062B8716)

Real run (all transactions reached `MAJORITY_AGREE`):

1. `make_pledge("py314", "The Python Software Foundation will publish the final (non-beta, non-rc) Python 3.14.0 release", "https://www.python.org/downloads/release", <now + 30 days>, 86400)`
2. `submit_evidence("py314", ".../release/python-3130/")` returned `"not_shown"`: the 3.13.0 page does not prove the pledge.
3. `submit_evidence("py314", ".../release/python-3140/")` returned `"kept"`, with the stored quote `"This is the stable release of Python 3.14.0"` taken verbatim from the page.
4. `get_record(owner)` returned `{"kept": 1, "broken": 0}`.

## Tests

50 tests: 41 in gltest direct mode, 9 on the pure helpers.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Python 3.12+
.venv/bin/python -m pytest tests/ -v
```

Covered: parameter validation, grace-period proofs (no date, on-time date, late date, invented date), evidence that proves / does not prove the pledge, hallucinated and too-short quotes dropped by the leader, prefix escapes (look-alike repos, `../`, encoded dots, `@`, `http://`), grace window, attempt cap, settled pledges, newest-first listing, deadline-based breaking by anyone, owner-only withdraw, records. Consensus tests replay the validator against the leader: agreement on both verdicts, a "kept" whose quote is missing from the validator's page (rejected even when the validator's LLM is fooled), verdict flips, a date quote missing from the validator's page, forged and malformed leader results, leader errors.

`tests/conftest.py` holds small compatibility shims so gltest 0.30.2 direct mode runs with this SDK version (including on Windows). They do not change contract behaviour.

## License

MIT
