# URU BLAZE 2026 — Discord vote notifier

This adds Firebase vote forwarding to the existing discord.py bot and keeps the existing /letter command.

## Files
- main.py — updated bot entry point
- requirements.txt — Python dependencies
- Keep your existing config.py on the host; it must define BOT_TOKEN.

## Host environment
Set ONE Firebase credential method:
1. FIREBASE_SERVICE_ACCOUNT_JSON = the complete service-account JSON as a secret environment variable; OR
2. GOOGLE_APPLICATION_CREDENTIALS = path to a service-account JSON file on the host.

The service account must belong to Firebase project uru-awards-2026 and have permission to read Firestore and write marker documents. Never put the JSON key in the website or public repository.

## Deploy
1. Replace the bot's current Python entry-point with main.py (or rename it to the host's configured entry point).
2. Keep config.py with the NEW rotated Discord bot token.
3. Install requirements.txt.
4. Add the Firebase credential environment variable.
5. Restart the existing bot process.

The bot polls Firestore every 8 seconds. It watches votes created after its first successful startup, sends each eligible vote to Discord channel 1586367823901368473, then records a marker in discord_vote_notifications. If it is offline, it catches up when restarted. Existing historical votes from before first startup are not announced.

## Website change
The website now stores callsign alongside choices and timestamp in votes/{sha256(callsign)}. This is needed because the previous schema stored only the hash as document ID.

## Important
- Rotate the Discord token that was pasted into chat before deploying.
- Do not commit config.py, .env, service-account JSON, or any secrets.
- Firestore client-side write rules must already permit the website's existing vote write. Firebase Admin SDK on the bot bypasses Firestore security rules.
- Legacy vote documents without callsign are intentionally skipped.
