---
trigger: always_on
---

# pstack model configuration. One line per role. Delete a line to fall back to the skill default.
# `inherit-parent` or `auto` as a value: the role runs on the parent chat model (omit Task `model` and spawn `generalPurpose`). Alias entries in a panel list still count toward its fan-out.
# Código en Sonnet `medium`; verificación (`swarm workers`) en Opus `high`. Se cambia en `agentes/reglas/` de mariomina/.github.
# defaults: 3
# budget: medium (high)
feature, refactoring: sonnet medium
bug-fix: sonnet medium
perf-issue: sonnet medium
hillclimb: sonnet medium
judgment and prose: opus high
arena runners: fable medium, opus medium, inherit-parent
arena cross-judge pool: opus medium, inherit-parent
swarm workers: opus high
interrogate reviewers: fable medium, opus medium, inherit-parent
