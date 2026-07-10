# Security

Report vulnerabilities privately to the repository owner instead of opening a
public issue containing credentials, tokens, device identifiers or health data.

The plugin stores credentials only in `~/.hermes/.env`, sessions and health data
under the user's home directory, and applies mode `0600` to sensitive files and
`0700` to their directories. Logs and tool errors redact emails, passwords,
tokens, user IDs, MAC addresses and serial-like identifiers.

Never commit a real `.env`, session file, SQLite database, API payload, export,
screenshot or capture. Tests and documentation use synthetic data only.
