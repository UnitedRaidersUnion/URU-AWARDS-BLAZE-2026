# URU BLAZE 2026 — Discord bot and authenticated voting

The bot retains the existing Discord `/letter` command and Firestore vote notifications. The added `web_auth.py` module provides Discord OAuth and a protected voting API.

## Existing bot behaviour
- Keep the existing private `config.py` with `BOT_TOKEN`.
- Keep Firebase Admin credentials in the host environment using `FIREBASE_SERVICE_ACCOUNT_JSON` or `GOOGLE_APPLICATION_CREDENTIALS`.
- `/letter` and vote notifications remain available.

## OAuth server configuration
Set these environment variables on the existing bot host:
- `DISCORD_CLIENT_ID` — OAuth2 application client ID.
- `DISCORD_CLIENT_SECRET` — OAuth2 client secret. Keep it private.
- `URU_AUTH_SIGNING_SECRET` — a random secret of at least 32 characters.
- `URU_AUTH_PUBLIC_URL` — the public HTTPS base URL of this running bot service, without a trailing slash.
- `PORT` — normally supplied by the host; defaults to 8080.

In Discord Developer Portal, add the redirect URI `URU_AUTH_PUBLIC_URL/auth/callback` and enable OAuth scopes `identify` and `guilds.members.read`.

If the four OAuth variables are not configured, the bot still starts normally and its existing commands/notifications continue to work; the web authorization API stays disabled.

## Website connection
The GitHub Pages frontend must point `AUTH_API_BASE` to the public HTTPS value of `URU_AUTH_PUBLIC_URL`. The site is `https://unitedraidersunion.github.io/URU-AWARDS-BLAZE-2026/`. The frontend connection is not activated until the actual service URL is configured.

## Vote protection
- The server verifies Discord OAuth; no Discord client secret is placed in the website.
- A short-lived signed session identifies the verified Discord user.
- `discord_voters/{Discord user ID}` is the permanent one-vote lock.
- The lock and vote are written atomically in Firestore.
- The displayed callsign is taken from the user's URU server nickname when Discord returns it; otherwise the global display name, then username.
- The existing vote collection remains `votes`, so the current results and admin journal can continue reading votes.

Legacy votes cannot be retroactively associated with Discord IDs. They remain in the historical results, but a previous callsign-only vote cannot securely prove which Discord account submitted it.

## Deploy
Install the updated `requirements.txt` and deploy both `main.py` and `web_auth.py` to the existing service. Configure the OAuth environment variables, add the exact callback URI in Discord Developer Portal, and restart. Never commit `config.py`, service-account JSON, bot tokens, OAuth client secrets, or signing secrets.
