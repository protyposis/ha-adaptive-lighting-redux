# Agent Dev Instance Contract

Use this for environment setup, Home Assistant development instance management, and local API access.

## Environment setup

```bash
# Install required system packages (reduced set from HA's Ubuntu/Debian development docs)
sudo apt-get update
sudo apt-get install -y build-essential python3-dev libturbojpeg0

# Setup venv and install project dependencies
scripts/setup
```

All scripts source `scripts/env` before invoking uv or HA. In a sandbox, it puts the venv at `$HOME/venv` and the uv cache at `$HOME/uv-cache` to avoid slow mapped-directory package operations. Outside the sandbox the defaults are used. Source `scripts/env` before ad-hoc uv commands if you need the same environment.

## Restarting HA

Use the project script:

```bash
scripts/restart-ha
```

It kills any running instance (`kill -9`), removes stale PID/lock files, starts HA via `setsid`, and polls until the API responds. Default startup timeout is 600 seconds; override with `HA_STARTUP_TIMEOUT`. Logs are written to `logs/ha-dev.log`.

`kill -9` is intentional: `pkill -f` sends SIGTERM and waits for child processes, which can hang for minutes.

### Preview debug settings

Create an empty `.alx-dev-mode-enabled` file in the Home Assistant configuration directory (for example, `/config/.alx-dev-mode-enabled`) and restart Home Assistant. The preview action then exposes **Debug** fields for playback frequency (`debug_playback_frequency`, 0.25–4 Hz) and fade duration (`debug_playback_transition`, 0–5 seconds).

Remove the file and restart to hide the fields and reject those parameters again. This opt-in works regardless of the installed integration version.

## Restart ownership rule

After finishing a change that affects runtime behavior, restart HA **if and only if you started the current instance**. If HA was already running when the session began, leave it untouched; the user will restart it themselves.

When starting HA, immediately write a marker file:

```bash
bash scripts/restart-ha && echo "HA_STARTED_BY_AGENT=1" > /tmp/ha_agent_started
```

Check ownership later with:

```bash
test -f /tmp/ha_agent_started && echo "I started HA" || echo "HA was already running"
```

The marker lives in `/tmp/` so it is cleared with the local session lifecycle.

## Access

- Log: `logs/ha-dev.log`
- UI: `http://localhost:8123`
- Credentials: `dev / dev` baked into the dev auth store; do not commit them.

The dev instance has a pre-configured user `dev / dev`. To call the REST API, create a bearer token.

### Option 1 — UI

1. Open `http://localhost:8123` and log in as `dev / dev`.
2. Go to the user profile → **Long-Lived Access Tokens**.
3. Create a token named `opencode-agent` and copy it.
4. Save it to `/tmp/ha_agent_token` with owner-only permissions:

   ```bash
   (umask 077 && printf '%s\n' "YOUR_TOKEN_HERE" > /tmp/ha_agent_token)
   ```

### Option 2 — Script

Avoid ad-hoc `pip install` for token automation. If scripted token creation is needed, first add any required tooling through the project-managed dev dependency flow in `pyproject.toml`, then authenticate via HA's websocket login flow and store the token with the same owner-only permissions shown above.

### Use the token

```bash
TOKEN=$(cat /tmp/ha_agent_token 2>/dev/null || echo "")
curl -s http://localhost:8123/api/ -H "Authorization: Bearer $TOKEN"
```
