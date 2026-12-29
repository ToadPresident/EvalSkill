# Contributing to EvalSkill

Contributions are welcome under the [MIT License](LICENSE)—especially new eval-framework adapters (e.g., OpenCompass, HELM, Harbor, custom JSONL formats), real-world anonymized diagnostic examples, and statistical edge-case tests.

## Development setup

```sh
python3 -m pip install -e ".[dev]"
```

## Architecture rule: edit `evalskill/`, then sync `skills/`

Each skill under `skills/` (`benchmark-doctor`, `eval-budget-planner`, `m2m-validity-audit`) is intentionally **self-contained** so users can install a single skill via `npx skills add` without installing the full Python package.

The canonical Python sources live under `evalskill/`. After modifying any shared core module, adapter, or quick runner, sync the skills and verify byte identity:

```sh
python3 scripts/sync_skills.py
python3 scripts/sync_skills.py --check
```

## Required checks before opening a PR

```sh
# 1. Unit, schema, adapter, CLI, and replay-tamper tests
python3 -m pytest tests/

# 2. Skill synchronization check
python3 scripts/sync_skills.py --check

# 3. End-to-end packaging check across 6 coding-agent targets (requires Node.js & Git)
python3 scripts/check_installation.py
```

## Measurement invariants to preserve

- Never silently convert missing, timed-out, or errored evaluations to `0`.
- Keep exact deterministic replay (`--verify`) passing without external network calls or active HTML/JS.
- Label any synthetic fixtures explicitly as `synthetic`; never check private transcripts, credentials, or raw unpermitted datasets into the repository.
