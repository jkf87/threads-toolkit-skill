# Threads Token Refresh Notes

## Endpoint

Use the Threads Graph API refresh endpoint:

```text
GET https://graph.threads.net/refresh_access_token?grant_type=th_refresh_token&access_token=<LONG_LIVED_TOKEN>
```

Expected success payload shape includes:

- `access_token`
- `token_type`
- `expires_in`

## Timing rules

- A long-lived token is refreshable only after it is at least 24 hours old.
- A long-lived token must be refreshed before it expires.
- A refreshed token becomes the token that should be stored for future use.

## Practical cron guidance

Use a monthly schedule unless the user asks for something else. Refreshing too often is unnecessary.

Suggested cadence:

- every 30 days for a 60-day token
- or every 45 days if the workflow is monitored and alerts exist

## Local env convention

This skill assumes the project stores the token in:

```text
THREADS_ACCESS_TOKEN=...
```

If a project uses another variable name, patch the script or pass through a wrapper script instead of editing the skill instructions ad hoc.
