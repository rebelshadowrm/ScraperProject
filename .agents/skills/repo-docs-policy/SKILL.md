---
name: repo-docs-policy
description: Audit repository Markdown publication boundaries, keep internal creation notes ignored under docs, and preserve public contributor instructions and reproducible agent testing skills.
---

Apply this policy to the repository requested by the user; do not rewrite unrelated
repositories or their history. Inventory tracked and untracked Markdown, ignore
rules and links before moving files. Preserve local edits and private evidence.

Keep creation plans, internal architecture investigations, operational reports and
handoffs under ignored `docs/internal/`. Move local files there before removing
their public paths. Ignore rules alone do not untrack an existing file. Do not
erase Git history without separate authorization.

Keep README, AGENTS, licenses/security/contribution policies, issue/PR templates,
reproducible test instructions and `.agents/skills/**` public where useful. Public
skills must work in a fresh checkout: extract maintained procedures/contracts
into references rather than requiring ignored historical notes. Update code
messages and relative links after moves. Keep secrets and generated artifacts
out of public fixtures.

In ScraperProject run `python scripts/check_public_docs.py` and its temporary-Git
repository tests. Inspect the diff for moved/deleted paths and ensure retained
public tests/skills are not ignored. Record any remaining publication exception
and its contributor-facing purpose. For other repositories adapt the allowlist
to their existing instructions before changing it.
