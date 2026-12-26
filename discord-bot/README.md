# URU BLAZE 2026 — Discord bot and authenticated voting

The bot retains the existing Discord `/letter` command and Firestore vote notifications. The `web_auth.py` module provides Discord OAuth and the complete server-side API for voting, candidate proposals, private administration, and public aggregate results.

## Existing bot behaviour
- Keep the existing private `config.py` with `BOT_TOKEN`.
- Keep Firebase Admin credentials in the host environment using `FIREBASE_SERVICE_ACCOUNT_JSON` or `GOOGLE_APPLICATION_CREDENTIALS`.
- `/letter` and vote notifications remain available.

## Required host environment variables
- `DISCORD_CLIENT_ID` — OAuth2 application client ID.
- `DISCORD_CLIENT_SECRET` — OAuth2 client secret. Keep it private.
- `URU_AUTH_SIGNING_SECRET` — random secret of at least 32 characters.
- `URU_AUTH_PUBLIC_URL` — public HTTPS base URL of this running bot service, without a trailing slash.
- `URU_ADMIN_DISCORD_IDS` — comma-separated Discord user IDs allowed to open the private admin archive. No spaces are required; multiple IDs may be separated by commas.
- `FIREBASE_SERVICE_ACCOUNT_JSON` or `GOOGLE_APPLICATION_CREDENTIALS` — Firebase Admin credentials.
- `PORT` — normally supplied by the host; defaults to 8080.

Never commit `config.py`, service-account JSON, bot tokens, OAuth client secrets, or signing secrets.

## Discord Developer Portal
Add the exact redirect URI:

```
URU_AUTH_PUBLIC_URL/auth/callback
```

The OAuth application needs the `identify` and `guilds.members.read` scopes. The OAuth flow uses the user's URU server nickname when Discord returns it; otherwise it falls back to global display name and then username.

## Website connection
The GitHub Pages site is:

https://unitedraidersunion.github.io/URU-AWARDS-BLAZE-2026/

In `index.html`, set `AUTH_API_BASE` to the exact same public HTTPS base URL as `URU_AUTH_PUBLIC_URL`. Do not include a trailing slash. The website contains no Firebase client database access after this migration.

## Server-side API
- `GET /auth/start` and `GET /auth/callback` — Discord OAuth.
- `POST /api/session` — exchange one-time OAuth ticket for a short-lived signed session.
- `GET /api/me` — current Discord identity and whether that account has voted.
- `POST /api/vote` — validates the complete ballot and atomically writes the vote plus the permanent `discord_voters/{Discord ID}` lock.
- `POST /api/proposals` — validates and stores candidate proposals with basic per-IP rate limiting.
- `GET /api/admin/data` — returns the voter journal and candidate proposals only to IDs in `URU_ADMIN_DISCORD_IDS`.
- `GET /api/results` — after the deadline, returns aggregate counts only; it never returns voter identities.

The server enforces the deadline and candidate IDs. The browser cannot write votes or read the private journal directly.

## Firestore rules
The repository root contains `firestore.rules` and `firebase.json`. Publish those rules only after the updated bot service and the updated GitHub Pages frontend are deployed and the API URL is configured. Firebase Admin SDK calls made by the bot bypass Firestore client security rules.

## Deploy
1. Deploy the updated `discord-bot/main.py` and `discord-bot/web_auth.py` to the existing bot host.
2. Install dependencies from `requirements.txt`.
3. Configure all required environment variables, including `URU_ADMIN_DISCORD_IDS`.
4. Add the OAuth callback URL in Discord Developer Portal.
5. Restart the bot service and confirm its logs say the OAuth and secure voting API is listening.
6. Set `AUTH_API_BASE` in the website to the bot's public HTTPS URL and deploy GitHub Pages.
7. Test Discord login, a test proposal, and a test ballot before publishing Firestore rules.
8. Publish the repository's `firestore.rules` to Firebase.

Legacy votes are preserved and included in aggregate totals. They cannot be retroactively associated with Discord accounts, so a legacy callsign-only vote cannot be used to prove which Discord account submitted it.
