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
| Spam on one pledge | Failed submissions are counted for display only. They never block later proof: anyone can keep submitting eligible pages until the evidence window closes, so flooding a pledge with bad pages cannot lock it into "broken". Each submission is a paid transaction for the caller. |
| Fulfilled late, proven in the grace period | Before the deadline, a page showing the pledge fulfilled is enough. During the grace period the **date never comes from the LLM**. The LLM must return one verbatim excerpt that shows the fulfilment *and* its full date (for example `Release date: Oct. 7, 2025 This is the stable release of Python 3.14.0`). The contract parses dates in code (ISO, including dates inside timestamps such as `2026-06-12T09:00Z`, `Oct. 7, 2025`, `7 October 2025`, numeric `d/m/y`), requires at least one full date in the excerpt, and checks **every** date in the excerpt and in the 100 characters on either side (widened to whole words) against the deadline; an ambiguous `03/07/2026` must be on time in both readings. A date without a year is read in the year that puts it closest to the deadline (next to a 28 December deadline, `Jan 3` is the following January), and a month alone (`July 2026`) counts from its first day; both can only make evidence late, never on time. A timestamp is compared with the deadline to the minute, in UTC. Every date inside the excerpt is checked against the cutoff directly, and an excerpt whose start or end cuts through a word, a number or a date (`…2026-06-12` taken from `2026-06-12T09:00Z`, or `…signed Jun 3` taken from `Jun 3, 2026`) is rejected. The stored fulfilment date is the latest date in the excerpt, and each validator re-derives it from its own copy of the page and must get the same date. So a page that dates fulfilment after the deadline cannot pass by citing an earlier date next to it, and a date the LLM invents is ignored. |
| Leader cites an unrelated sentence | Code can check that an excerpt is on the page and carries an on-time date, but not that it is *about* the pledge. So every validator also audits the **leader's exact excerpt** with its own LLM: does this excerpt by itself show the pledge fulfilled, and (in grace) is the parsed date the date of that fulfilment? The answer is a strict `{"supports": true}`; anything else refuses. A validator that found genuine proof elsewhere on the page still rejects a leader whose excerpt is unrelated (`Office closed 2026-12-17`), so an unrelated excerpt and its date can never become the stored proof. The leader runs the same audit on its own excerpt before proposing it. |
| Owner controls the evidence source | Unavoidable in general, so it is made visible: the prefix is fixed and public at pledge time. A prefix on a third-party site (registry, release index, news site) is stronger evidence than a page the owner edits, and readers can judge that. |

Grace period: evidence is accepted until `deadline + grace_s` (pages and indexes lag), never after, and in that window only with an on-time dated excerpt as above.

## API

| Method | Kind | Description |
| --- | --- | --- |
| `make_pledge(pledge_id, statement, evidence_prefix, deadline, grace_s)` | write | `pledge_id`: 1-48 chars `a-z0-9_.-`. `statement`: 10-400 chars. `evidence_prefix`: `https://host/...`. `deadline`: unix seconds, 1 hour to 5 years ahead. `grace_s`: 0-14 days. |
| `submit_evidence(pledge_id, evidence_url)` | write | Anyone. Returns `"kept"` (pledge settled, proof URL and quote stored) or `"not_shown"` (failed attempt counted for display, pledge stays open). |
| `mark_broken(pledge_id)` | write | Anyone, once `deadline + grace_s` has passed and the pledge is still open. |
| `withdraw(pledge_id)` | write | Owner only; the pledge counts as broken. |
| `get_pledge(pledge_id)` | view | Status, owner, statement, prefix, deadline, proof URL, proof quote, `proof_date` (parsed fulfilment date, grace-period proofs only), failed attempts. |
| `get_record(owner)` | view | `{"kept": n, "broken": n}` for an address. |
| `pledge_count()` | view | Number of pledges ever made. |
| `list_pledges(start, count)` | view | Pledges newest first, each with its `id`; at most 50 per call. |

## Web app

[Pledgebook](https://blackcapweb.github.io/pledgebook/) is a browser front end for this contract: make a pledge, submit proof, record broken pledges and look up any address's record. Source: [blackcapweb/pledgebook](https://github.com/blackcapweb/pledgebook).

## Live on GenLayer Studio

Contract: [`0x35b47Fc6C933880594b5476C016660964A8641CB`](https://explorer-studio.genlayer.com/address/0x35b47Fc6C933880594b5476C016660964A8641CB)

Real run on the current source, including the excerpt audit (every transaction reached `MAJORITY_AGREE`):

1. `py314`, deadline in 30 days, proof prefix `https://www.python.org/downloads/release`. Two submissions of the 3.13.0 page returned `"not_shown"` (attempts 2); the 3.14.0 page then returned `"kept"` with the quote `"This is the stable release of Python 3.14.0"`. Failed attempts did not block the proof.
2. `py313`: the 3.12.0 page returned `"not_shown"`, the 3.13.0 page `"kept"`.
3. `py314-grace`, **grace-period proof**: deadline about one hour after creation, grace one day. After the deadline passed, the 3.14.0 page returned `"kept"` on the first submission with the excerpt `"Release date: Oct. 7, 2025 This is the stable release of Python 3.14.0"` and `proof_date` `2025-10-07`, parsed from the excerpt in code; leader and validators each audited that excerpt and agreed it shows the release and its date ([tx](https://explorer-studio.genlayer.com/tx/0x2e7697f0c8a5febe235467c9c50747346aae171e2dabfeba5a2da24ab7aab675)).
4. `get_record(owner)` returned `{"kept": 3, "broken": 0}`.

## Tests

67 tests: 46 in gltest direct mode, 21 on the pure helpers.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Python 3.12+
.venv/bin/python -m pytest tests/ -v
```

Covered: parameter validation, grace-period proofs (excerpt without a date, on-time dated excerpt, late date whatever the LLM claims, an earlier date cited next to a late fulfilment, LLM-supplied dates ignored, ambiguous numeric and year-less dates, year-less dates around New Year, a month and year alone, a time of day after the deadline (also through its UTC offset), a window edge that would cut a date in half, an excerpt cut just before the `T` of an ISO timestamp, a date straddling the excerpt edge, a late date inside the excerpt next to an on-time one), date parsing formats, evidence that proves / does not prove the pledge, hallucinated and too-short quotes dropped by the leader, prefix escapes (look-alike repos, `../`, encoded dots, `@`, `http://`), grace window, 25 failed submissions followed by accepted proof, settled pledges, newest-first listing, deadline-based breaking by anyone, owner-only withdraw, records. Consensus tests replay the validator against the leader: agreement on both verdicts, a "kept" whose quote is missing from the validator's page (rejected even when the validator's LLM is fooled), verdict flips, a validator whose page shows a later date next to the excerpt, a leader date that does not match the page, forged and malformed leader results, leader errors, and the excerpt audit (an unrelated on-page excerpt with an eligible date is refused even when the validator found real proof elsewhere; the same leader passes only if the audit LLM is fooled, which shows the audit is what stops it; the audit applies before the deadline too; a leader drops an excerpt its own audit refuses).

`tests/conftest.py` holds small compatibility shims so gltest 0.30.2 direct mode runs with this SDK version (including on Windows). They do not change contract behaviour.

## License

MIT
