# Hermes Zepp Health

Autonomous Zepp Health synchronization for [Hermes Agent](https://github.com/NousResearch/hermes-agent). The plugin logs in with a Zepp-native email and password, keeps its session renewed, stores a private local SQLite dataset, and gives Hermes read-only wellness, recovery and training tools.

No Apple device, HealthKit bridge, manual ZIP export, or cloud database is required. Amazfit devices must continue syncing with the Zepp app so their data reaches the Zepp cloud.

> [!WARNING]
> This project uses private, undocumented Zepp endpoints. They are unsupported, may change without notice, and may be governed by your Zepp terms. Wearable data is not medical data; this plugin does not diagnose or treat conditions.

## Install

Bind an email and Zepp-owned password first. Accounts originally created with Google or another third party must use Zepp's email-binding and password-reset flow before this connector can authenticate.

```bash
hermes plugins install santos-sanz/hermes-zepp-health --enable
chmod 600 ~/.hermes/.env
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health install-systemd
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health auth test
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health backfill
```

The Hermes installer prompts for `ZEPP_EMAIL` and `ZEPP_PASSWORD`. Keep both exclusively in `~/.hermes/.env`; never pass the password on the command line.

`auth test` performs Zepp's encrypted credential exchange and stores the resulting session locally. An HTTP 400 indicates that Zepp could not process the authentication request or that the account does not have a Zepp-native password; HTTP 401/403 indicates that the email or password was rejected.

Default storage:

- Dataset: `~/.local/share/hermes-zepp-health/health.sqlite3`
- Session: `~/.local/share/hermes-zepp-health/session.json`
- Schedule: `~/.config/hermes-zepp-health/config.json`
- Credentials: `~/.hermes/.env`

Directories are mode `0700`; the database, session, schedule, and credential files are mode `0600`.

## Schedule

The default is once a day at noon in Madrid:

```json
{
  "timezone": "Europe/Madrid",
  "daily_times": ["12:00"]
}
```

```bash
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health schedule get
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health schedule set --at 12:00
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health schedule set --at 08:00 --at 20:00
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health schedule set --at 09:00 --timezone America/New_York
~/.hermes/plugins/hermes-zepp-health/hermes-zepp-health schedule reset
```

Changes are validated, written atomically, and applied to a `systemd --user` timer. The timer uses one `OnCalendar` entry per time, `Persistent=true`, and one-minute accuracy. A missed run executes after the machine starts again. Changing the schedule does not open or alter the database.

## Hermes tools

- `zepp_health_status`: freshness, stream coverage, failures, and next run.
- `zepp_health_sync`: immediate three-day incremental refresh.
- `zepp_health_schedule`: `get`, `set`, or `reset` the daily times.
- `zepp_health_context`: latest 7 days against a 28-day personal baseline.
- `zepp_health_query`: one metric over a requested period.
- `zepp_health_workouts`: workout history and aggregates.

Every stream is reported as `supported`, `empty`, `unauthorized`, or `unavailable`. Missing measurements are never synthesized.

## CLI

```text
auth test
backfill [--from-date YYYY-MM-DD] [--to-date YYYY-MM-DD] [--chunk-days 30]
sync [--days 3]
schedule get|set|reset
status
context [--days 7] [--baseline-days 28]
query METRIC [--start ISO] [--end ISO]
workouts [--start ISO] [--end ISO]
doctor
```

The first backfill defaults to ten years and processes at most 30 days per request. Incremental synchronization rereads three days so late Zepp corrections are upserted idempotently. Retryable failures use bounded exponential backoff; failed runs do not delete or replace the last valid dataset.

The connector attempts activity, heart rate, sleep, workouts, HRV, readiness, stress, PAI, SpO₂, skin temperature, body battery, training load, VO₂ max, respiratory rate and body measurements. Availability varies by account, region, firmware and device.

If Telegram is already configured in Hermes, the sync job sends a credential-free alert after three consecutive failures or after the dataset remains stale for more than 48 hours. Alerts are throttled to one per condition per day.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

Only synthetic fixtures are permitted. Before publishing, inspect the complete Git history as well as the working tree for `.env` files, sessions, databases, identifiers and real health values.

## License

MIT. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).
