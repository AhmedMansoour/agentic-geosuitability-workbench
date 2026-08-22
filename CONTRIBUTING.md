# Contributing

Contributions should preserve the scientific guardrails in `knowledge/core/review_manifest.json` and the agent contracts under `agents/*/SKILL.md`.

For a new analytical method or connector:
1. identify the analytical function it serves;
2. define inputs, outputs, assumptions, and execution parameters;
3. preserve deterministic lineage;
4. add scope-appropriate checks;
5. document downstream dependencies for targeted revision;
6. add tests and at least one failure case.

Do not add a recommendation rule that turns review frequency directly into importance, weights, thresholds, mandatory status, or method superiority.
