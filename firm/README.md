# Northpass Finance demo (placeholder name)

A working model of the firm: a client asks for their monthly sponsor and lender pack, an agent collects
the data through the client's own systems in a browser, builds the pack with a receipt behind every
number, an independent reviewer agent tries to break it, hard gates enforce the firm's rules, and a CPA
approves it in a review console before the client gets it.

Everything client-side is fake: two made-up companies on two made-up accounting systems with a mailbox.
See ARCHITECTURE.md for how it fits together.

## Run

    ./run_demo.sh            # starts the mock client systems and the firm's screens on :8060

Open http://127.0.0.1:8060/demo/ridgeline and send the desk something like
"Can you get us the November sponsor and lender pack this week?"

The agents need `ANTHROPIC_API_KEY` set in the environment. Without it the screens load but no job runs.

## Tests

    python -m tests.test_tools        # tools and calculators, no model, checked against the answer key
    python -m evals.run --seeds 11    # the real agent on fresh companies, graded (spends money)

## Layout

    clients/   onboarding profiles (systems, read-only logins, contacts, standing deliverables)
    agents/    instructions for the desk, the lead agent and the reviewer
    harness/   agent loop and the model adapter (the only provider-specific file)
    tools/     browser, files, finance calculators, email drafts, client memory, tool registry
    ops/       jobs, gates, receipts, pack writer, desk, job runner
    web/       demo view, client desk, ops floor, CPA review console
    world/     fake companies and their systems, with planted problems and an answer key
    evals/     end-to-end grading against the answer key
