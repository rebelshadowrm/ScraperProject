---
name: organizer-refresh
description: Operate independent sport-configured organizer source plans, bounded refresh and exact per-field delivery receipts without changing event or Excel state.
---

Read [contract and operations](references/operations.md) before changing organizer
acquisition or delivery. Preserve `fieldSources` authority on the server. Keep
shared website schema, owner editing and staging under the integration owner's
sequencing. A local source preview is not verified synchronization.

Before planning further organizer workflows, read Diamond Connected's maintained
`docs/organizer-observations.md` field-control/source-provenance backlog and its
existing management/enrichment contracts. Do not invent a second ownership model.

Use the existing sport profile IDs and approved official-domain inventory. Do not
guess identity from a name or a platform domain. Review recipes before setting
`recipe_status=verified`; public contact permission is separate from fetch access.
Do not change provider permission settings to make this workflow pass.

Run `python -m unittest discover -s test_suite -p test_organizer_refresh.py -v`,
`test_organizer_about_recipes.py` and `test_independent_delivery.py`. The Unicode
v1 envelope fixture must also pass
the receiver tests; v2 changes additionally require `test_organizer_profile_proposals.py`
and `test_organizer_profile_v2.py`. The v2 Unicode/catalog fixtures must agree with
the companion website's organizer contract tests. Keep pilot evidence and local
state under ignored `Tests/`, `Delivery/` or `docs/internal/`. No recurring live
activation, shared migration or deployment is implied by a successful test.
