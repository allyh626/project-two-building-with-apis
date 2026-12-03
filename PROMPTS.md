# PROMPTS.md — AI Usage Log

This file is the record of AI use on this codebase. At the end of every
agent session, direct the agent to write the session log with this prompt:

> Append a session log to PROMPTS.md at the repo root, under today's date,
> newest entry at the top. Record every prompt I gave you this session, in
> order, including any corrections. End the entry with a short summary:
> the outcome, any places where I deviated from a recommended answer or
> asked follow-up questions, and anything that went sideways.

Two rules:

- Entries are added only by that prompt, never unprompted.
- New entries go at the top. Never rewrite or delete an old entry — the
  log is part of your work, and an honest log of a session that went
  sideways is worth more than a tidy one.

Each entry has this shape:

    ## YYYY-MM-DD — <one-line summary>

    ### Prompts
    1. ...

    ### Summary
    - **Outcome:** what was built and what was kept
    - **Deviations:** recommendations overridden, follow-up questions asked
    - **Sideways:** failures, wrong turns, and how they were caught

## 2026-12-02 — Researched game price APIs, chose CheapShark + ITAD, built and verified an API access check script

Session ran 2026-11-25 to 2026-12-02.

### Prompts
1. `/research` Find free external APIs for a Django application where users search for purchasable items, save them, and add their own notes, priority ratings, and/or price tracking. Explore topics such as recipes, books, movies, television, games, music, and more. Compare promising providers using official documentation, including available data, free limits, signup requirements, etc...
2. exit()
3. yes i was thinking of using cheapshar/istheranydeal as well, what do you mean by not being able to build a big cached copy of its catalog?
4. let's go with cheapshark and isthereanydeal
5. `/grill-me` write a short script that makes a real request to my chosen providers (cheapshark and istheranydeal). this script must verify the APIs can be accessed before building the project. it should accept user input, make a meaningsful request to the APT, use my credentials if available, display the selected results, and handle unsuccessful requests and empty results with useful messages. The script will belong to a future django project using uv.
6. A, set up the uv project now *(Q1: project setup)*
7. i think option a is best *(Q2: HTTP library → `requests`)*
8. A, use .env with python-dotenv *(Q3: credentials)*
9. A, skip ITAD and still run CheapShark. there is an api key for isthereanydeal that i need to set up? *(Q4: missing key)*
10. A, argument with a prompt fallback *(Q5: user input)*
11. yeah i like option b *(Q6: search + price lookup for top match)*
12. *(interrupted the agent mid-question)* continue with what you were doing
13. i think a is the best *(Q7: plain-text output)*
14. A, specific messages with no retries *(Q8: error handling)*
15. a *(Q9: fix country to US)*
16. yes b *(Q10: optional CONTACT_EMAIL in User-Agent)*
17. C, one file with print-free functions *(Q11: code structure)*
18. a *(Q12: verify with five manual runs)*
19. yes write the script please
20. *(answered a question)* Standalone (Recommended) *(keep the project out of the parent CIDM3312 uv workspace)*
21. i added my key to .env, do i still keep .env.example?
22. okay i took the key out of the example you can run check two
23. yes commit it on a branch
24. *(pasted the ITAD API key with no message; redacted here)*
25. *(pasted the ITAD API key again; redacted here)*
26. `/diff`, then: how can i verify an unsuccessful request
27. can you give me the codes to run in powershell first one line at a time so i can run them instead of having to copy from a table
28. okay lastly can you walk me through the code: identidy how the api request get made, retrieved, and displayed back to you in the console.
29. thank you, can you update the PROMPTS.md file?
30. *(interrupted)* can you update the prompts.md file

### Summary
- **Outcome:**
  - `docs/research/free-item-apis.md` compares about 30 free item/price APIs using official sources.
  - CheapShark + IsThereAnyDeal were chosen for PC game search and price tracking.
  - A standalone uv project (`pyproject.toml`, `uv.lock`, with `requests` and `python-dotenv`) was set up, along with `.env.example` and `scripts/check_apis.py`. The script searches both providers, fetches prices for the top match, and reports OK/SKIPPED/FAILED with an exit code.
  - All five planned manual checks passed, including a real ITAD key run. Every error message (403, connection, 429, 500, 404, non-JSON, timeout) was triggered on purpose and confirmed.
  - Committed on branch `api-access-check` (`638a81c`), not pushed. The agent then walked through how the code makes, retrieves and displays requests.
- **Deviations:**
  - All 12 grill-me recommendations were accepted.
  - Follow-up questions: what "no bulk caching" means for CheapShark, how to get an ITAD key, whether to keep `.env.example`, how to verify failed requests, one-line PowerShell commands instead of a table, and a code walkthrough.
- **Sideways:**
  - **Shared venv damaged, then restored.** `uv init` silently joined the parent `C:\Users\ally\CIDM3312` uv workspace. While undoing that, an edit to the parent `pyproject.toml` failed (file not read first), but the commands sent in parallel still ran. `uv sync` then uninstalled 17 packages (Django, DRF, pytest, ruff, …) from the shared `CIDM3312\.venv`.
    - Restored: 5 came back from the lock file. The other 12 (pytest, ruff, django-tailwind-cli, …) had been hand-installed and were never in any `pyproject.toml`, so they were reinstalled at their exact prior versions.
    - The parent `uv.lock` was rewritten. Those 12 packages are still undeclared, so a future parent `uv sync` would remove them again.
  - **Agent claims later corrected:**
    - It said CheapShark "bans" catalog caching. The docs actually warn of rate limiting and a possible permanent block.
    - It said `uv run` loads `.env` automatically. `load_dotenv()` is what loads it.
    - It gave an ITAD registration URL (`isthereanydeal.com/apps`) it had made up.
  - **Docs couldn't be fetched.** ITAD's docs (and several other providers' docs during research) block automated fetching, so the ITAD price parsing was written without the docs. The real-key run (check 2) confirmed it was right.
  - **Blank-title bug.** The first blank-title test failed: PowerShell adds an invisible byte-order mark to piped input, so a "blank" title was sent to CheapShark. Fixed by stripping `\ufeff`.
  - **Failed timeout simulations.** A fake proxy gave a connection error instead of a timeout, and httpbin `/delay/15` returned 400 because its maximum is 10 seconds. A 2-second timeout override against `/delay/5` worked.
  - **API key exposure.** The real ITAD key was put into `.env.example`, which gets committed. The agent caught it before the commit and the user blanked it. The key was later pasted into chat twice, and regenerating it was recommended.