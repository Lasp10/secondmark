# Firm architecture and demo plan

Placeholder firm name: Northpass Finance. Rename before anything goes public.

## What the firm is

A finance firm for private-equity-backed companies. Clients ask for work by email or Slack.
Our agents do the work inside our own systems. A licensed CPA reviews every deliverable.
The client gets finished, signed work. They never operate our agents.

## The one rule for the codebase

**The AI decides the path. Code holds the math and the gates.**

| The AI decides (never hardcoded) | Code fixes (on purpose) |
|---|---|
| Which steps to run, in what order | Arithmetic: sums, LTM, ratios, bank rec |
| Where each file lives and how to get it | Read-only access to client systems |
| How to navigate any accounting system on screen | No email leaves without a human |
| How the client's accounts map to P&L lines | Every number must trace to source rows |
| Which covenant definitions apply (read from the credit agreement) | Nothing ships without CPA sign-off |
| Who to chase for missing files, and what to say | Spend and step limits per job |
| What looks wrong and why | |

Test of the rule: the same code, with no edits, must handle two different companies on two
different accounting systems, with different charts of accounts and different covenants.

## Layers

```
Client (email, Slack, portal)
   |
   v
1. Desk            takes requests, answers status, never produces numbers
   |
   v
2. Lead agent      plans the job itself and calls tools until the deliverable is built
   |   tools: browser, files, finance calculators, sandbox, drafts, client memory
   v
3. Reviewer agent  fresh context, tries to break the work, re-derives key numbers another way
   |
   v
4. Gates           hard checks in code: ties, receipts, policy. Fail = back to the lead agent
   |
   v
5. CPA console     human sees flags, receipts, the click replay. Approves or returns
   |
   v
6. Delivery        signed pack lands in the client's folder; desk tells the client
```

## Codebase

```
firm/
  ARCHITECTURE.md
  clients/
    ridgeline/profile.yaml    what a client hands us on day one: system URLs, read-only logins,
                              contacts, deliverable spec. The only client-specific input.
  harness/
    loop.py                   agent loop: model, tool calls, results, repeat; budgets and stop rules
    models.py                 model adapter. Claude today. One file to swap providers
    trace.py                  append-only log of every model call, tool call, screenshot, file hash
    policy.py                 guardrails enforced in code: read-only, allowed hosts, no sends, spend cap
  tools/
    browser.py                open, look (page snapshot + screenshot), click, type, select, download.
                              The agent picks every action. No scripted paths, no stored selectors
    files.py                  list and read CSV, XLSX, PDF in the job workspace
    finance.py                calculators the agent calls with inputs it chose: P&L rollup, LTM,
                              covenant ratio, bank rec, duplicate scan
    sandbox.py                run pandas code for one-off questions; logged and shown to the CPA
    drafts.py                 draft emails into an outbox; a human releases them
    memory.py                 per-client notes the agent writes and the CPA approves: account map,
                              contacts, covenant definitions, prior adjustments
  agents/
    desk.md                   instructions for the desk
    lead.md                   instructions for the lead agent
    reviewer.md               instructions for the reviewer agent
  ops/
    jobs.py                   job ticket and states
    gates.py                  the hard checks a pack must pass before a human sees it
    receipts.py               links every figure to the source rows behind it
    pack.py                   writes the Excel pack from the lead agent's structured result
  web/
    desk view                 the client's side: ask, get status, receive the pack
    ops view                  live trace: what the agent is looking at and doing, step by step
    review console            the CPA's screen: flags, receipts, replay, approve or return
  world/                      FAKE clients for demos and tests. The agent never imports this
    generate.py               builds companies from a seed and plants problems at random
    ledgerline/               mock accounting system #1
    booksmith/                mock accounting system #2, different layout and flow
    mail/                     mock mailbox: branch KPI emails with attachments, one arrives late
    docs/                     credit agreements as documents, with covenant definitions in prose
  evals/
    run.py                    runs the agent on fresh worlds; scores whether it caught each planted
                              problem and whether its numbers match the generator's answer key
```

Agents are instructions plus a tool set, all running on one harness. Adding a new kind of work
means writing new instructions and maybe one calculator. It never means writing a new pipeline.

## Browser approach

Primary mode: the agent reads a page snapshot (the page's labeled elements, like a screen reader
sees them) plus a screenshot, then chooses the next action. This is fast, cheap and reliable
on web apps.

Fallback mode: full computer use (screenshot in, mouse and keyboard out) for systems with no
usable page structure, such as remote desktops or old desktop apps.

Both modes log every screenshot. That log is the click replay the CPA and the client can audit.

## Models

Build model-agnostic behind `harness/models.py`. Start on the strongest API model at agentic
browser work, under commercial terms that exclude training on our data. Self-hosted open models
come later as an upsell for a client that demands it. Reasons:

- Sub-$1B sponsors ask "is my data used for training, is it encrypted, who can see it". They
  rarely ask "whose GPUs". A no-training API contract plus our own SOC 2 path answers them.
- Open models trail frontier models on long, multi-step browser work. A missed covenant flag
  costs more than any GPU bill saves.
- Running our own GPUs turns a one-person firm into an infrastructure company.

## What the demo shows (about 3 minutes)

1. A request arrives in the desk view: "Need the November sponsor and lender pack by Friday."
   The desk confirms and opens a job.
2. The ops view goes live. The agent opens the client's accounting system in a browser, signs in
   read-only and finds the reports itself. The viewer watches each screen.
3. The agent reads the mailbox, finds two branch KPI files and notices the third branch is
   missing. It drafts a chase to the right person. The file arrives and the agent continues.
4. It reads the credit agreement, pulls the covenant definitions and builds the pack.
5. The reviewer agent and the gates catch the planted problems:
   - an $85K legal invoice booked twice
   - covenant headroom under 10%
   - two add-backs with no support in the ledger
6. The CPA console shows each flag with its receipts. Click any number to see the ledger lines
   behind it. The CPA approves. The client gets the Excel pack.
7. The closer: the same agent runs on a second company with a different accounting system.
   No code changes.

Live runs take several minutes and cost a few dollars each. For the website, record a real run
and label it as sped up.

## Build order

1. `world/`: two fake companies, two mock accounting systems, the mailbox, credit agreements,
   random planted problems, an answer key.
2. `harness/` and `tools/browser.py`: the agent signs in and exports reports from both systems
   with no scripted steps.
3. `tools/finance.py`, `tools/memory.py`, `agents/lead.md`: full pack from raw data.
4. `agents/reviewer.md`, `ops/gates.py`, `ops/receipts.py`.
5. `evals/run.py`: must catch the planted problems on fresh seeds before we show anyone.
6. `web/`: desk view, ops view, review console.
7. Record the run. Put it on the site.

## Removed from the first draft

- A Playwright script that clicked fixed element IDs. Replaced by the agent-driven browser tool.
- Template replies and keyword routing in the desk. The desk is the model or nothing.
- Covenants handed over as clean JSON. Replaced by a credit agreement the agent must read.
- Account mapping by number ranges. The agent proposes a mapping and the CPA approves it.
