import asyncio, hashlib, hmac, json, logging, os, secrets, time, base64
from datetime import datetime, timezone
from urllib.parse import urlencode, urlparse
import aiohttp
from aiohttp import web
from firebase_admin import firestore

log=logging.getLogger("uru-auth")
GUILD="1578709005981720716"
DEADLINE=datetime(2026,12,31,21,0,tzinfo=timezone.utc)
ALLOWED={"uru_king":{"king_1","king_2","king_3"},"active_employee":{"active_1","active_2","active_3"},"pvp_master":{"pvp_1","pvp_2","pvp_3"},"creative":{"creative_1"},"squad":{"squad_1","squad_2","squad_3"},"voice":{"voice_4","voice_5"}}
ORIGINS={"https://unitedraidersunion.github.io"}
states={}
tickets={}

def _b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def _token(payload,key):
    body=_b64(json.dumps(payload,separators=(",",":")).encode())
    return body+"."+_b64(hmac.new(key.encode(),body.encode(),hashlib.sha256).digest())
def _decode(token,key):
    try:
        body,sig=token.split(".",1)
        expected=hmac.new(key.encode(),body.encode(),hashlib.sha256).digest()
        got=base64.urlsafe_b64decode(sig+"="*(-len(sig)%4))
        if not hmac.compare_digest(expected,got): return None
        p=json.loads(base64.urlsafe_b64decode(body+"="*(-len(body)%4)))
        return p if p.get("exp",0)>=int(time.time()) else None
    except Exception: return None

async def start_auth_server(bot,db):
    required = ["DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET", "URU_AUTH_SIGNING_SECRET", "URU_AUTH_PUBLIC_URL"]
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        log.warning("OAuth API пока выключен. Не заданы переменные: %s. Discord-бот продолжит обычную работу.", ", ".join(missing))
        return
    cid=os.environ["DISCORD_CLIENT_ID"]; secret=os.environ["DISCORD_CLIENT_SECRET"]
    signing=os.environ["URU_AUTH_SIGNING_SECRET"]; base=os.environ["URU_AUTH_PUBLIC_URL"].rstrip("/")
    redirect=base+"/auth/callback"; port=int(os.getenv("PORT","8080"))
    def cors(resp,origin):
        if origin in ORIGINS:
            resp.headers["Access-Control-Allow-Origin"]=origin
            resp.headers["Vary"]="Origin"
            resp.headers["Access-Control-Allow-Headers"]="Authorization, Content-Type"
            resp.headers["Access-Control-Allow-Methods"]="GET, POST, OPTIONS"
        return resp
    def js(data,status,origin): return cors(web.json_response(data,status=status),origin)
    def identity(req):
        p=_decode(req.headers.get("Authorization","")[7:],signing) if req.headers.get("Authorization","").startswith("Bearer ") else None
        return p if p and str(p.get("sub","")).isdigit() else None
    async def options(req): return cors(web.Response(status=204),req.headers.get("Origin"))
    async def start(req):
        dest=req.query.get("return",""); u=urlparse(dest)
        if u.scheme!="https" or u.netloc!="unitedraidersunion.github.io" or not u.path.startswith("/URU-AWARDS-BLAZE-2026"):
            return web.Response(text="Invalid return URL",status=400)
        state=secrets.token_urlsafe(32); states[state]=(time.time()+600,dest)
        q=urlencode({"client_id":cid,"redirect_uri":redirect,"response_type":"code","scope":"identify guilds.members.read","state":state,"prompt":"consent"})
        raise web.HTTPFound("https://discord.com/oauth2/authorize?"+q)
    async def callback(req):
        state=req.query.get("state",""); item=states.pop(state,None)
        if not item or item[0]<time.time(): return web.Response(text="Срок авторизации истёк. Вернитесь на сайт.",status=400)
        if req.query.get("error"): raise web.HTTPFound(item[1])
        async with aiohttp.ClientSession() as s:
            async with s.post("https://discord.com/api/oauth2/token",data={"client_id":cid,"client_secret":secret,"grant_type":"authorization_code","code":req.query.get("code",""),"redirect_uri":redirect}) as r:
                td=await r.json()
                if r.status!=200: log.error("OAuth exchange failed: %s",td); return web.Response(text="Discord OAuth error",status=502)
            h={"Authorization":"Bearer "+td["access_token"]}
            async with s.get("https://discord.com/api/users/@me",headers=h) as r:
                profile=await r.json()
                if r.status!=200: return web.Response(text="Discord profile error",status=502)
            nick=profile.get("global_name") or profile.get("username") or ""
            async with s.get("https://discord.com/api/users/@me/guilds/"+GUILD+"/member",headers=h) as r:
                if r.status==200:
                    member=await r.json(); nick=member.get("nick") or nick
        ticket=secrets.token_urlsafe(32)
        tickets[ticket]={"id":str(profile["id"]),"nick":nick[:80],"exp":time.time()+120}
        dest=item[1]; sep="&" if "?" in dest else "?"
        raise web.HTTPFound(dest+sep+urlencode({"discord_ticket":ticket}))
    async def exchange(req):
        origin=req.headers.get("Origin")
        try: data=await req.json()
        except Exception: return js({"error":"bad_json"},400,origin)
        t=tickets.pop(str(data.get("ticket","")),None)
        if not t or t["exp"]<time.time(): return js({"error":"ticket_expired"},401,origin)
        return js({"token":_token({"sub":t["id"],"nick":t["nick"],"exp":int(time.time())+43200},signing),"callsign":t["nick"]},200,origin)
    async def me(req):
        origin=req.headers.get("Origin"); p=identity(req)
        if not p:return js({"error":"unauthorized"},401,origin)
        snap=await asyncio.to_thread(db.collection("discord_voters").document(p["sub"]).get)
        return js({"discordId":p["sub"],"callsign":p["nick"],"hasVoted":snap.exists},200,origin)
    async def vote(req):
        origin=req.headers.get("Origin"); p=identity(req)
        if not p:return js({"error":"unauthorized"},401,origin)
        if datetime.now(timezone.utc)>=DEADLINE:return js({"error":"voting_closed"},403,origin)
        try:
            data=await req.json(); choices=data.get("choices")
            if not isinstance(choices,dict) or set(choices)!=set(ALLOWED):return js({"error":"invalid_choices"},400,origin)
            for n,c in choices.items():
                if not isinstance(c,dict) or c.get("candidateId") not in ALLOWED[n]:return js({"error":"invalid_choices"},400,origin)
            uid=p["sub"]; vid=hashlib.sha256(("discord:"+uid).encode()).hexdigest()
            voter=db.collection("discord_voters").document(uid); vote_ref=db.collection("votes").document(vid)
            def save():
                tx=db.transaction(); old= voter.get(transaction=tx); existing=vote_ref.get(transaction=tx)
                if old.exists or existing.exists: raise ValueError("ALREADY_VOTED")
                tx.set(voter,{"discordId":uid,"callsign":p["nick"],"voteId":vid,"timestamp":firestore.SERVER_TIMESTAMP})
                tx.set(vote_ref,{"discordId":uid,"callsign":p["nick"],"choices":choices,"timestamp":firestore.SERVER_TIMESTAMP})
                tx.commit()
            await asyncio.to_thread(save)
            return js({"ok":True,"callsign":p["nick"]},200,origin)
        except ValueError as e:
            if str(e)=="ALREADY_VOTED":return js({"error":"already_voted"},409,origin)
            return js({"error":"invalid_request"},400,origin)
        except Exception:
            log.exception("vote api error"); return js({"error":"server_error"},500,origin)
    app=web.Application(client_max_size=65536)
    app.router.add_route("OPTIONS","/{tail:.*}",options)
    app.router.add_get("/auth/start",start); app.router.add_get("/auth/callback",callback)
    app.router.add_post("/api/session",exchange); app.router.add_get("/api/me",me); app.router.add_post("/api/vote",vote)
    runner=web.AppRunner(app); await runner.setup()
    await web.TCPSite(runner,"0.0.0.0",port).start()
    log.info("Discord OAuth and secure vote API listening on %s",port)
