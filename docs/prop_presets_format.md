# Prop-firm presets file format

`quantaudit/data/prop_presets.json` is the shared, versioned rule store read by both the Python engine (`quantaudit.propfirm.PROP_FIRM_PRESETS`) and the web app. Its JSON Schema is at `docs/prop_presets.schema.json`.

## Top-level structure

| Field | Type | Purpose |
|---|---|---|
| `schema_version` | semver string | Format version (currently `"1.0.0"`). |
| `updated_date` | `YYYY-MM-DD` | Last date the file was updated. |
| `default_presets` | string[] | Preset keys simulated by default in `run_full_audit`. Currently the original 8 presets. |
| `presets` | map<key, Preset> | Every supported preset, keyed by its stable `key`. |

## Preset fields

- **Identity**: `key` (lowercase snake_case, matching its map key), `firm` (display name), `program` (plan name), `market` (`"futures"`, `"cfd"` or `"crypto"`), `label` (full display name), `account_size` (numeric USD balance).
- **Crypto markets**: Use `crypto` for cryptocurrency and crypto perpetual contracts, including firms that primarily offer crypto perpetuals alongside other assets. Use `futures` for conventional futures and `cfd` for contracts for difference. All markets group closed trades by the calendar date recorded in the uploaded log, including weekends, without time-zone conversion. Only days with closed trades are simulated. Each crypto preset must disclose differences from the firm's daily reset time in `not_modelled`. Market classification does not itself change simulation rules.
- **Multiple account sizes per firm**: Each size of a program is its own entry under `presets` with a distinct key using the pattern `<firm_slug>_<program_slug>_<size_slug>` (for example `the5ers_high_stakes_50k` and `the5ers_high_stakes_100k`). Share the same `firm` and `program` values across sizes so consumers can group sizes under one firm and program.
- **Evaluation rules**: `profit_target`, `max_daily_loss` (nullable), `daily_loss_fails` (`true` = hard breach, `false` = pauses the day), `max_overall_loss`, `drawdown_mode` (`"static"` or `"trailing"`), `trailing_basis` (`"eod"`, `"eod_realtime"`, or `"intraday"`), `trailing_lock_level` (nullable), optional `breach_check` (`"intraday"` default or `"eod"`), `min_trading_days`, `consistency` (nullable `{type, cap, strict?}`), `max_days` (simulation horizon), `time_limit_days` (firm deadline in calendar days, or `null`).
- **Multi-phase evaluations**: Set `phase_label` for Phase 1 and list subsequent phases in `additional_phases`. Each later phase inherits Phase 1's rules and overrides only the fields it specifies (e.g. `profit_target`, `min_trading_days`). Each phase resets to `account_size` and uses its own `max_days` horizon. A later phase may include optional `source_url` and `checked_date`.
- **Funded & first-payout rules**: `payout_available` (`true` or `false`), `payout_unavailable_reason` (`null` when available, plain explanation when `false`), and `funded` (rule object or `null`). When `payout_available` is `false`, `simulate_prop_firm_days` skips the funded simulation and returns `first_payout_prob_pct: null` inside `payout`. The validator rejects unknown fields in funded, funded.withdrawal and funded.consistency, including in archived history, and rejects payout fields placed at preset or phase level. Stored presets use the canonical names listed in docs/prop_presets.schema.json. `funded.start_balance` is a non-negative number or `"account_size"`; zero is valid for funded accounts that count from zero profit.
- **Optional challenge fee**: `challenge_fee` is either `null` or `{amount, currency, billing, source_url, checked_date}` where `billing` is `"one-off"` or `"monthly"`. Populate only when the firm's own page states a clear list price; otherwise set `null`.
- **Additional fee fields**: Optional `reset_fee` and `activation_fee` are each `null` or `{amount, currency, source_url?, checked_date?, notes?}`. Amounts are non-negative; zero records a confirmed absence of that fee, while an absent or null field means unrecorded. All fees use the currency of `challenge_fee` and retain their original currency without conversion. `reset_fee` applies only when restarting after an unsuccessful evaluation; restarting after an unsuccessful funded phase costs the full challenge fee.
- **Activation timing**: Optional `activation_timing` is `"all_evaluation_phases"` (default) or `"first_evaluation_phase"`. The latter charges activation after the first evaluation phase and limits monthly challenge billing to that phase, as for BluSky Launch.
- **Free retries**: Optional `free_retry` is `null` or `{count, type, source_url?, checked_date?, notes?}`. `type` is `"included"`, with a positive integer `count` of free retries per purchase after failed evaluations, or `"conditional"`, with a count or `null`. Free retries apply only to unsuccessful evaluations. `quantaudit.propfirm.get_prop_preset_fees(key)` returns a copy of all fee-related fields. Fee estimates report amounts before refunds.

- **Transparency & provenance**: `source_url` (primary official URL), `source_urls` (all official URLs), `checked_date` (`YYYY-MM-DD`), `history` (dated legacy rule sets confirmed on official pages), `unverified` (legacy list kept for compatibility), `not_modelled` (user-facing array of `{status, scope, text, source_url, source_urls}` with `status` in `not_modelled | unconfirmed | approximated` and `scope` in `evaluation | funded | legacy | all`), and `notes`. Each history entry contains exactly one of `rules` (a full archived rule set) or `changes` (historical overrides; unspecified rules are inherited from the current preset). Both forms may include `source_url`.

## Using the intake template and importer

Researchers adding new firms or additional account sizes should start from `docs/prop_intake_template.json`:

1. Copy `docs/prop_intake_template.json` to a working file and replace the placeholder entries in `"presets"` with verified firm data. Each entry must come from the firm's own website or help centre (never from aggregators or competitors, and never invented).
2. Keep `challenge_fee` as `null` if the firm's own page does not clearly state a list price.
3. If first-payout rules cannot be confirmed cleanly, set `"payout_available": false`, explain why in `"payout_unavailable_reason"`, and set `"funded": null`.
4. Validate without modifying the shared file:
   ```bash
   python3 -m quantaudit.import_presets path/to/intake.json --dry-run
   ```
5. Merge validated entries into `quantaudit/data/prop_presets.json`:
   ```bash
   python3 -m quantaudit.import_presets path/to/intake.json
   ```
   Pass `--update-existing` only when intentionally replacing an existing preset key.

## Packaging note

To include `quantaudit/data/prop_presets.json` in built wheels and sdists, `pyproject.toml` must declare:

```toml
[tool.setuptools.package-data]
quantaudit = ["data/*.json"]
```

## Monthly Tracker Fields and CI Validation

To support automated monthly rule checks without silently altering or retiring presets, each preset accepts these optional fields (defined in `docs/prop_presets.schema.json`):

- `status`: `"active"` (default), `"under_review"`, or `"retired"`. Retired presets stay in `prop_presets.json` for historical/time-machine lookups, but are excluded from `DEFAULT_PROP_PRESETS` and `active_prop_presets()`.
- `last_reviewed`: ISO date (`YYYY-MM-DD`) or `null`.
- `status_reason`: plain-language note explaining why a preset is `under_review` or `retired`, or `null`.
- `change_log`: list of `{date, field, old, new, source}` records appended automatically when `import_presets.py --update-existing` replaces changed core rules.
- `sources_meta`: list of `{url, last_checked, link_status}` entries (`link_status` in `ok | unreachable | redirected | blocked`).
- Screening records are internal and are not stored in `prop_presets.json` or published under `docs/`. An intake file may include a `screening` object on a preset, or a top-level `screening` map keyed by preset. The importer removes it before validation and writes it to `validation/firm_screening.json` (override with `--screening`). A public store that still contains `screening` fails validation. `status_reason` and `change_log` stay neutral and sourced.

### History Archival and Review Guard

- When updating an existing preset with `--update-existing`, any change to core simulation rules automatically archives the previous rule set into `history` with `valid_from` and `valid_to` dates and appends per-field entries to `change_log`.
- The importer **never** retires or marks down (`under_review`) an existing preset on its own. Changing an existing preset's `status` to `"retired"` or `"under_review"` fails unless `--reviewed` is explicitly passed.

### CI Validation Command

Run this command in CI to gate any update to `quantaudit/data/prop_presets.json`:

```bash
python3 -m quantaudit.import_presets --validate
```

It exits `0` when the store is valid and non-zero with error details on stderr if any preset violates schema rules, payout consistency, or user-facing text hygiene.
