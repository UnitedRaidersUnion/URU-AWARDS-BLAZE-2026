import asyncio, hashlib, hmac, json, logging, os, secrets, time, base64
from datetime import datetime, timezone
from urllib.parse import urlencode, urlparse
import aiohttp
from aiohttp import web
from firebase_admin import firestore

log = logging.getLogger("uru-auth")
GUILD = "1578709005981720716"
DEADLINE = datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc)
ALLOWED = {
    "uru_king": {"king_1", "king_2", "king_3"},
    "active_employee": {"active_1", "active_2", "active_3"},
    "pvp_master": {"pvp_1", "pvp_2", "pvp_3"},
    "creative": {"creative_1", "creative_spawntale"},
    "squad": {"squad_1", "squad_2", "squad_3"},
    "voice": {"voice_4", "voice_5"},
}
ORIGINS = {"https://unitedraidersunion.github.io"}
NOMINATION_TITLES = {
    "uru_king": "URU KING",
    "active_employee": "Активер",
    "pvp_master": "Мастер PvP",
    "creative": "Творец",
    "squad": "Отряд",
    "voice": "Голос",
}
states, tickets = {}, {}
proposal_hits = {}


class AlreadyVotedError(Exception):
    """Raised only when this Discord account already has a stored vote."""

def _b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()

def _token(payload, key):
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(key.encode(), body.encode(), hashlib.sha256).digest()
    return body + "." + _b64(signature)

def _decode(token, key):
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(key.encode(), body.encode(), hashlib.sha256).digest()
        actual = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if not hmac.compare_digest(expected, actual):
            return None
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return payload if payload.get("exp", 0) >= int(time.time()) else None
    except Exception:
        return None

def _json_safe(value):
    if hasattr(value, "to_datetime"):
        value = value.to_datetime()
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value

def _choice_id(choice):
    return choice if isinstance(choice, str) else (choice or {}).get("candidateId")

async def start_auth_server(bot, db):
    required = ["DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET", "URU_AUTH_SIGNING_SECRET", "URU_AUTH_PUBLIC_URL"]
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        log.warning("OAuth API disabled; missing environment variables: %s", ", ".join(missing))
        return

    client_id = os.environ["DISCORD_CLIENT_ID"]
    client_secret = os.environ["DISCORD_CLIENT_SECRET"]
    signing_secret = os.environ["URU_AUTH_SIGNING_SECRET"]
    public_url = os.environ["URU_AUTH_PUBLIC_URL"].rstrip("/")
    redirect_uri = public_url + "/auth/callback"
    port = int(os.getenv("PORT", "8080"))
    # Владелец панели URU Awards всегда имеет доступ.
    # Дополнительные администраторы при необходимости задаются через URU_ADMIN_DISCORD_IDS.
    admin_ids = {"1017865361951035483"}
    configured_admin_ids = {
        value.strip()
        for value in os.getenv("URU_ADMIN_DISCORD_IDS", "").split(",")
        if value.strip().isdigit()
    }
    admin_ids.update(configured_admin_ids)
    log.info("URU Awards admin allowlist loaded: %s", ", ".join(sorted(admin_ids)))

    def cors(response, origin):
        if origin in ORIGINS:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
            response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return response

    def reply(data, status, origin):
        return cors(web.json_response(data, status=status), origin)

    def identity(request):
        header = request.headers.get("Authorization", "")
        payload = _decode(header[7:], signing_secret) if header.startswith("Bearer ") else None
        return payload if payload and str(payload.get("sub", "")).isdigit() else None

    def allowed_origin(request):
        origin = request.headers.get("Origin")
        return origin in ORIGINS

    def require_identity(request):
        payload = identity(request)
        return payload

    def is_admin(payload):
        return bool(payload and str(payload.get("sub")) in admin_ids)

    async def options(request):
        return cors(web.Response(status=204), request.headers.get("Origin"))

    async def start(request):
        destination = request.query.get("return", "")
        parsed = urlparse(destination)
        if parsed.scheme != "https" or parsed.netloc != "unitedraidersunion.github.io" or not parsed.path.startswith("/URU-AWARDS-BLAZE-2026"):
            return web.Response(text="Invalid return URL", status=400)
        state = secrets.token_urlsafe(32)
        states[state] = (time.time() + 600, destination)
        query = urlencode({
            "client_id": client_id, "redirect_uri": redirect_uri,
            "response_type": "code", "scope": "identify guilds.members.read",
            "state": state, "prompt": "consent",
        })
        raise web.HTTPFound("https://discord.com/oauth2/authorize?" + query)

    async def callback(request):
        state = request.query.get("state", "")
        item = states.pop(state, None)
        if not item or item[0] < time.time():
            return web.Response(text="Срок авторизации истёк. Вернитесь на сайт.", status=400)
        if request.query.get("error"):
            raise web.HTTPFound(item[1])
        async with aiohttp.ClientSession() as session:
            async with session.post("https://discord.com/api/oauth2/token", data={
                "client_id": client_id, "client_secret": client_secret,
                "grant_type": "authorization_code", "code": request.query.get("code", ""),
                "redirect_uri": redirect_uri,
            }) as response:
                token_data = await response.json()
                if response.status != 200:
                    log.error("Discord OAuth exchange failed: %s", token_data)
                    return web.Response(text="Discord OAuth error", status=502)
            headers = {"Authorization": "Bearer " + token_data["access_token"]}
            async with session.get("https://discord.com/api/users/@me", headers=headers) as response:
                profile = await response.json()
                if response.status != 200:
                    return web.Response(text="Discord profile error", status=502)
            callsign = profile.get("global_name") or profile.get("username") or ""
            async with session.get("https://discord.com/api/users/@me/guilds/" + GUILD + "/member", headers=headers) as response:
                if response.status == 200:
                    member = await response.json()
                    callsign = member.get("nick") or callsign
        ticket = secrets.token_urlsafe(32)
        tickets[ticket] = {"id": str(profile["id"]), "nick": callsign[:80], "exp": time.time() + 120}
        destination = item[1]
        separator = "&" if "?" in destination else "?"
        raise web.HTTPFound(destination + separator + urlencode({"discord_ticket": ticket}))

    async def exchange(request):
        origin = request.headers.get("Origin")
        if not allowed_origin(request):
            return reply({"error": "origin_not_allowed"}, 403, origin)
        try:
            data = await request.json()
        except Exception:
            return reply({"error": "bad_json"}, 400, origin)
        ticket = tickets.pop(str(data.get("ticket", "")), None)
        if not ticket or ticket["exp"] < time.time():
            return reply({"error": "ticket_expired"}, 401, origin)
        signed = _token({"sub": ticket["id"], "nick": ticket["nick"], "exp": int(time.time()) + 43200}, signing_secret)
        return reply({"token": signed, "callsign": ticket["nick"]}, 200, origin)

    async def me(request):
        origin = request.headers.get("Origin")
        payload = require_identity(request)
        if not payload:
            return reply({"error": "unauthorized"}, 401, origin)
        try:
            snapshot = await asyncio.to_thread(db.collection("discord_voters").document(payload["sub"]).get)
            return reply({"discordId": payload["sub"], "callsign": payload["nick"], "hasVoted": snapshot.exists, "isAdmin": is_admin(payload)}, 200, origin)
        except Exception:
            log.exception("Discord voter status lookup failed")
            return reply({"error": "server_error"}, 500, origin)

    vote_reset_in_progress = False

    class ResetAlreadyDoneError(Exception):
        pass

    async def vote(request):
        nonlocal vote_reset_in_progress
        origin = request.headers.get("Origin")
        if vote_reset_in_progress:
            return reply({"error": "reset_in_progress"}, 503, origin)
        if not allowed_origin(request):
            return reply({"error": "origin_not_allowed"}, 403, origin)
        payload = require_identity(request)
        if not payload:
            return reply({"error": "unauthorized"}, 401, origin)
        if datetime.now(timezone.utc) >= DEADLINE:
            return reply({"error": "voting_closed"}, 403, origin)
        try:
            try:
                data = await request.json()
            except (json.JSONDecodeError, ValueError):
                return reply({"error": "invalid_json"}, 400, origin)
            if not isinstance(data, dict):
                return reply({"error": "invalid_json"}, 400, origin)
            choices = data.get("choices")
            if not isinstance(choices, dict) or set(choices) != set(ALLOWED):
                return reply({"error": "invalid_choices"}, 400, origin)
            for nomination_id, choice in choices.items():
                if not isinstance(choice, dict) or choice.get("candidateId") not in ALLOWED[nomination_id]:
                    return reply({"error": "invalid_choices"}, 400, origin)
            user_id = payload["sub"]
            vote_id = hashlib.sha256(("discord:uru-awards-vote-v2:" + user_id).encode()).hexdigest()
            voter_ref = db.collection("discord_voters").document(user_id)
            vote_ref = db.collection("votes").document(vote_id)

            def save_vote_sync():
                # Create and execute the Firestore transaction in the same worker thread.
                transaction = db.transaction()

                @firestore.transactional
                def save(transaction):
                    old_voter = voter_ref.get(transaction=transaction)
                    old_vote = vote_ref.get(transaction=transaction)
                    if old_voter.exists or old_vote.exists:
                        raise AlreadyVotedError()
                    transaction.set(voter_ref, {
                        "discordId": user_id, "callsign": payload["nick"],
                        "voteId": vote_id, "timestamp": firestore.SERVER_TIMESTAMP,
                    })
                    transaction.set(vote_ref, {
                        "discordId": user_id, "callsign": payload["nick"],
                        "choices": choices, "timestamp": firestore.SERVER_TIMESTAMP,
                    })

                save(transaction)

            await asyncio.to_thread(save_vote_sync)
            log.info("Vote stored successfully for Discord account %s", user_id)
            return reply({"ok": True, "callsign": payload["nick"]}, 200, origin)
        except AlreadyVotedError:
            return reply({"error": "already_voted"}, 409, origin)
        except Exception:
            # Do not misreport Firestore/SDK ValueErrors as malformed client requests.
            # The full traceback is required to diagnose a failed database write.
            log.exception("Vote API failed while validating or storing a ballot")
            return reply({"error": "server_error"}, 500, origin)

    async def proposals(request):
        origin = request.headers.get("Origin")
        if not allowed_origin(request):
            return reply({"error": "origin_not_allowed"}, 403, origin)
        try:
            data = await request.json()
            nomination_id = str(data.get("nominationId", ""))
            name = str(data.get("candidateName", "")).strip()
            reason = str(data.get("reason", "")).strip()
            if nomination_id not in ALLOWED or len(name) < 2 or len(name) > 60 or len(reason) > 500:
                return reply({"error": "invalid_proposal"}, 400, origin)
            ip = request.remote or "unknown"
            now = time.time()
            recent = [stamp for stamp in proposal_hits.get(ip, []) if now - stamp < 3600]
            if len(recent) >= 5:
                return reply({"error": "rate_limited"}, 429, origin)
            recent.append(now)
            proposal_hits[ip] = recent
            db.collection("candidate_proposals").add({
                "nominationId": nomination_id,
                "nominationTitle": NOMINATION_TITLES.get(nomination_id, nomination_id),
                "candidateName": name,
                "reason": reason,
                "timestamp": firestore.SERVER_TIMESTAMP,
                "status": "pending",
            })
            return reply({"ok": True}, 200, origin)
        except Exception:
            log.exception("Proposal API error")
            return reply({"error": "server_error"}, 500, origin)

    async def admin_data(request):
        origin = request.headers.get("Origin")
        payload = require_identity(request)
        if not payload:
            return reply({"error": "unauthorized"}, 401, origin)
        if not is_admin(payload):
            return reply({"error": "forbidden"}, 403, origin)
        try:
            def load():
                votes = [{"id": doc.id, **(doc.to_dict() or {})} for doc in db.collection("votes").stream()]
                proposals = [{"id": doc.id, **(doc.to_dict() or {})} for doc in db.collection("candidate_proposals").stream()]
                reset_marker = db.collection("system").document("uru_awards_votes_reset_v1").get()
                reset_completed = reset_marker.exists and (reset_marker.to_dict() or {}).get("status") == "completed"
                return votes, proposals, reset_completed
            votes, proposals_list, reset_completed = await asyncio.to_thread(load)
            return reply({
                "votes": _json_safe(votes),
                "proposals": _json_safe(proposals_list),
                "resetCompleted": reset_completed,
            }, 200, origin)
        except Exception:
            log.exception("Admin archive load failed")
            return reply({"error": "server_error"}, 500, origin)

    async def reset_votes(request):
        nonlocal vote_reset_in_progress
        origin = request.headers.get("Origin")
        if not allowed_origin(request):
            return reply({"error": "origin_not_allowed"}, 403, origin)
        payload = require_identity(request)
        if not payload:
            return reply({"error": "unauthorized"}, 401, origin)
        if not is_admin(payload):
            return reply({"error": "forbidden"}, 403, origin)
        if vote_reset_in_progress:
            return reply({"error": "reset_in_progress"}, 409, origin)

        vote_reset_in_progress = True
        reset_ref = db.collection("system").document("uru_awards_votes_reset_v1")

        def perform_reset():
            marker = reset_ref.get()
            if marker.exists and (marker.to_dict() or {}).get("status") == "completed":
                raise ResetAlreadyDoneError()

            reset_ref.set({
                "status": "in_progress",
                "requestedBy": payload["sub"],
                "startedAt": firestore.SERVER_TIMESTAMP,
            }, merge=True)

            def delete_collection(collection_name):
                deleted = 0
                collection = db.collection(collection_name)
                while True:
                    documents = list(collection.limit(400).stream())
                    if not documents:
                        break
                    batch = db.batch()
                    for document in documents:
                        batch.delete(document.reference)
                    batch.commit()
                    deleted += len(documents)
                return deleted

            try:
                votes_deleted = delete_collection("votes")
                voters_deleted = delete_collection("discord_voters")
                notification_markers_deleted = delete_collection("discord_vote_notifications")
                reset_ref.set({
                    "status": "completed",
                    "votesDeleted": votes_deleted,
                    "voterLocksDeleted": voters_deleted,
                    "notificationMarkersDeleted": notification_markers_deleted,
                    "completedAt": firestore.SERVER_TIMESTAMP,
                }, merge=True)
                return votes_deleted, voters_deleted, notification_markers_deleted
            except Exception:
                reset_ref.set({
                    "status": "failed",
                    "failedAt": firestore.SERVER_TIMESTAMP,
                }, merge=True)
                raise

        try:
            votes_deleted, voters_deleted, notification_markers_deleted = await asyncio.to_thread(perform_reset)
            log.warning(
                "URU Awards votes reset by Discord account %s: deleted %s votes, %s voter locks, and %s notification markers",
                payload["sub"], votes_deleted, voters_deleted, notification_markers_deleted
            )
            return reply({
                "ok": True,
                "votesDeleted": votes_deleted,
                "voterLocksDeleted": voters_deleted,
                "notificationMarkersDeleted": notification_markers_deleted,
                "proposalsPreserved": True,
                "resetCompleted": True,
            }, 200, origin)
        except ResetAlreadyDoneError:
            return reply({"error": "reset_already_done"}, 409, origin)
        except Exception:
            log.exception("URU Awards vote reset failed")
            return reply({"error": "server_error"}, 500, origin)
        finally:
            vote_reset_in_progress = False

    async def public_results(request):
        origin = request.headers.get("Origin")
        if datetime.now(timezone.utc) < DEADLINE:
            return reply({"error": "results_not_published"}, 403, origin)
        try:
            def load():
                return [doc.to_dict() or {} for doc in db.collection("votes").stream()]
            votes = await asyncio.to_thread(load)
            results = {}
            for nomination_id, candidate_ids in ALLOWED.items():
                counts = {candidate_id: 0 for candidate_id in candidate_ids}
                for vote_record in votes:
                    picked = _choice_id((vote_record.get("choices") or {}).get(nomination_id))
                    if picked in counts:
                        counts[picked] += 1
                results[nomination_id] = counts
            return reply({"totalVotes": len(votes), "results": results}, 200, origin)
        except Exception:
            log.exception("Public results load failed")
            return reply({"error": "server_error"}, 500, origin)

    @web.middleware
    async def cors_error_middleware(request, handler):
        origin = request.headers.get("Origin")
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            response = exc
        except Exception:
            log.exception("Unhandled API request error: %s %s", request.method, request.path)
            response = web.json_response({"error": "server_error"}, status=500)
        return cors(response, origin)

    app = web.Application(middlewares=[cors_error_middleware], client_max_size=65536)
    app.router.add_route("OPTIONS", "/{tail:.*}", options)
    app.router.add_get("/auth/start", start)
    app.router.add_get("/auth/callback", callback)
    app.router.add_post("/api/session", exchange)
    app.router.add_get("/api/me", me)
    app.router.add_post("/api/vote", vote)
    app.router.add_post("/api/proposals", proposals)
    app.router.add_get("/api/admin/data", admin_data)
    app.router.add_post("/api/admin/reset-votes", reset_votes)
    app.router.add_get("/api/results", public_results)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    log.info("Discord OAuth and secure voting API listening on port %s", port)
