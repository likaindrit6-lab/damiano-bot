import os,time,requests,threading,json,fcntl
from flask import Flask,Response
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
BOT=os.getenv("BOT_TOKEN")
CHAT=os.getenv("CHAT_ID")
KEY=os.getenv("API_FOOTBALL_KEY")
ODDS_KEY=os.getenv("ODDS_API_KEY")
SB=os.getenv("VITE_SUPABASE_URL") or os.getenv("SUPABASE_URL")
SBK=os.getenv("VITE_SUPABASE_ANON_KEY") or os.getenv("SUPABASE_ANON_KEY")
ROME=ZoneInfo("Europe/Rome")
is_paused=False
last_id=0
seen=set()
av_g={}
av_s=set()
av_s_first=set()
av_sfiga_score={}
av_sfiga_sent=set()
av_sts={}
_stats_cache={}
appi_on=True
appi_wake=threading.Event()
STAKE=10.0
MULTI_RANGES=[(1,2),(1,3),(1,4),(2,3),(2,4),(2,5),(1,5)]
TAST={"keyboard":[[{"text":"QUOTA 1.80 SICURA 90%"},{"text":"BASKET 80%+"}],[{"text":"STATUS"},{"text":"ACCENDI"},{"text":"SPEGNI"}],[{"text":"APPI ON"},{"text":"APPI OFF"}],[{"text":"CHIUDI MENU"}]],"resize_keyboard":True}
TAST_C={"remove_keyboard":True}
app=Flask(__name__)
@app.route("/")
def home():
 return "BOT V56 SLIM + APPI SCALATA QUOTA 3",200
def tg(m,cid=None,keys=False,chiudi=False):
 try:
  cid=cid or CHAT
  if not cid or not BOT:
   return
  base="https://api.telegram.org/bot"+BOT
  pay={"chat_id":cid,"text":m,"parse_mode":"HTML"}
  if keys:
   pay["reply_markup"]=json.dumps(TAST_C if chiudi else TAST)
  requests.post(base+"/sendMessage",json=pay,timeout=20)
 except Exception as e:
  print(e)
def api(url):
 try:
  r=requests.get(url,headers={"x-apisports-key":KEY},timeout=30)
  if r.status_code==429:
   return "LIMIT"
  return r.json().get("response",[])
 except:
  return []
def odds_api(url):
 try:
  r=requests.get(url,timeout=20)
  if r.status_code==429:
   return []
  data=r.json()
  if isinstance(data,str):
   try:
    data=json.loads(data)
   except:
    return []
  if isinstance(data,list):
   return data
  return []
 except:
  return []
def cache_get(k):
 v=_stats_cache.get(k)
 if v and time.time()-v[0]<1800:
  return v[1]
 return None
def cache_set(k,val):
 _stats_cache[k]=(time.time(),val)
def cache_cleaner():
 while True:
  time.sleep(3600)
  try:
   now=time.time()
   for k in list(_stats_cache):
    if now-_stats_cache[k][0]>1800:
     del _stats_cache[k]
  except:
   pass
def get_sfigata(fid):
 try:
  u="https://v3.football.api-sports.io/odds?fixture="+str(fid)
  data=api(u)
  if not data or data=="LIMIT":
   return None
  for book in data[0].get("bookmakers",[])[:2]:
   for bet in book.get("bets",[]):
    if bet.get("name")=="Match Winner":
     q={}
     for v in bet.get("values",[]):
      try:
       q[v.get("value")]=float(v.get("odd"))
      except:
       pass
     h=q.get("Home",0)
     a=q.get("Away",0)
     if h>=4.5 and h>a and a<=1.8:
      return ("HOME",h,"AWAY",a)
     if a>=4.5 and a>h and h<=1.8:
      return ("AWAY",a,"HOME",h)
  return None
 except:
  return None
def get_team_stats(fid):
 st=api(f"https://v3.football.api-sports.io/fixtures/statistics?fixture={fid}")
 if st=="LIMIT":
  return "LIMIT"
 teams=[]
 if not st or len(st)<2:
  return teams
 for s in st:
  if not isinstance(s,dict):
   continue
  nome=s.get("team",{}).get("name","?")
  sot=0
  cor=0
  pos=0
  for x in s.get("statistics",[]):
   t=x.get("type","")
   v=x.get("value")
   if "Shots on Goal" in t:
    try:
     sot=int(str(v))
    except:
     pass
   if "corner" in t.lower():
    try:
     cor=int(str(v))
    except:
     pass
   if "possession" in t.lower():
    try:
     pos=int(str(v).replace("%",""))
    except:
     pass
  teams.append((nome,sot,cor,pos))
 return teams
def fmt(g,mm=None):
 lg=g.get("league",{})
 tm=g.get("teams",{})
 gh=g.get("goals",{}).get("home")
 ga=g.get("goals",{}).get("away")
 if mm is None:
  mm=g.get("fixture",{}).get("status",{}).get("elapsed")
 return f"[{lg.get('country','')} - {lg.get('name','')}] {tm.get('home',{}).get('name','?')} {gh}-{ga} {tm.get('away',{}).get('name','?')} {mm}'"
# --- STATS ULTIME 10 (cache 30 min) ---
def last10_fixtures(tid):
 ck=f"fx10_{tid}"
 v=cache_get(ck)
 if v is not None:
  return v
 u=f"https://v3.football.api-sports.io/fixtures?team={tid}&last=10&status=FT"
 data=api(u)
 if data=="LIMIT":
  return "LIMIT"
 cache_set(ck,data)
 return data
def team_percs(tid):
 ck=f"perc_{tid}"
 v=cache_get(ck)
 if v is not None:
  return v
 data=last10_fixtures(tid)
 if data=="LIMIT":
  return "LIMIT"
 if not data or len(data)<5:
  return None
 tot=len(data)
 o15=0
 o25=0
 gg=0
 w=0
 d=0
 m15=0
 for f in data:
  gh=f.get("goals",{}).get("home") or 0
  ga=f.get("goals",{}).get("away") or 0
  tg_=gh+ga
  if tg_>=2:
   o15+=1
  if tg_>=3:
   o25+=1
  if gh>0 and ga>0:
   gg+=1
  if 1<=tg_<=5:
   m15+=1
  tid_h=f.get("teams",{}).get("home",{}).get("id")
  tid_a=f.get("teams",{}).get("away",{}).get("id")
  if (tid==tid_h and gh>ga) or (tid==tid_a and ga>gh):
   w+=1
  elif gh==ga:
   d+=1
 out={"tot":tot,"o15":o15/tot*100,"o25":o25/tot*100,"gg":gg/tot*100,"m15":m15/tot*100,"wx":(w+d)/tot*100}
 cache_set(ck,out)
 return out
def fixture_markets(fx):
 tm=fx.get("teams",{})
 hid=tm.get("home",{}).get("id")
 aid=tm.get("away",{}).get("id")
 hn=tm.get("home",{}).get("name","?")
 an=tm.get("away",{}).get("name","?")
 lg=fx.get("league",{})
 label=f"[{lg.get('country','')} - {lg.get('name','')}]"
 p1=team_percs(hid)
 if p1=="LIMIT":
  return "LIMIT",None
 time.sleep(0.3)
 p2=team_percs(aid)
 if p2=="LIMIT":
  return "LIMIT",None
 if p1 is None or p2 is None:
  return None,None
 mk=[]
 def add(nome,p):
  if p>=85:
   mk.append((nome,p))
 add("Over 1.5",(p1["o15"]+p2["o15"])/2)
 add("Over 2.5",(p1["o25"]+p2["o25"])/2)
 add("GG",(p1["gg"]+p2["gg"])/2)
 add("Multigol 1-5",(p1["m15"]+p2["m15"])/2)
 add("1X",p1["wx"])
 add("X2",p2["wx"])
 return mk,(label,hn,an)
def run_quota180(cid=None):
 try:
  tg("QUOTA 1.80 SICURA 90% - Analizzo TUTTE le partite di oggi nel mondo...",cid,True)
  today=datetime.now(ROME).strftime("%Y-%m-%d")
  data=api(f"https://v3.football.api-sports.io/fixtures?date={today}") or []
  if data=="LIMIT":
   data=[]
  now_dt=datetime.now(ROME)
  markets=[]
  chk=0
  for fx in data:
   if fx.get("fixture",{}).get("status",{}).get("short")!="NS":
    continue
   try:
    fd=fx.get("fixture",{}).get("date","").replace("Z","+00:00")
    fdt=datetime.fromisoformat(fd).astimezone(ROME)
   except:
    continue
   if fdt<now_dt:
    continue
   chk+=1
   if chk>60:
    break
   mk,info=fixture_markets(fx)
   if mk=="LIMIT":
    time.sleep(60)
    mk,info=fixture_markets(fx)
   if mk and info:
    for nome,p in mk:
     markets.append((p,f"{info[0]} {info[1]} vs {info[2]} -> {nome} {p:.0f}%"))
   time.sleep(0.3)
  if not markets:
   tg(f"0 mercati sopra 85% oggi. Analizzate {chk} partite",cid,True)
   return
  markets.sort(key=lambda x:x[0],reverse=True)
  tickets=[]
  cur=[]
  cur_q=1.0
  for p,desc in markets:
   q=100/p
   nq=cur_q*q
   if nq>1.90:
    if cur and 1.70<=cur_q<=1.90:
     tickets.append(list(cur))
    cur=[(p,desc)]
    cur_q=q
   else:
    cur.append((p,desc))
    cur_q=nq
   if 1.70<=cur_q<=1.90:
    tickets.append(list(cur))
    cur=[]
    cur_q=1.0
  if cur and 1.70<=cur_q<=1.90:
   tickets.append(list(cur))
  if not tickets:
   tg(f"Nessuna combinazione in quota 1.70-1.90 trovata su {len(markets)} mercati sopra 85%",cid,True)
   return
  out=f"QUOTA 1.80 SICURA 90% - {len(tickets)} combinazioni (da {chk} partite, {len(markets)} mercati 85%+)\n\n"
  for i,t in enumerate(tickets,1):
   q=1.0
   for p,desc in t:
    q*=100/p
   out+=f"📋 COMBINAZIONE {i} - Quota finale {q:.2f}\n"
   for p,desc in t:
    out+=f"  - {desc} (quota {100/p:.2f})\n"
   out+="\n"
  tg(out,cid,True)
 except Exception as e:
  tg(f"Errore Quota 1.80: {e}",cid,True)
# --- BASKET 80%+ (The Odds API, tutto il mondo) ---
def all_basketball_sports():
 data=odds_api(f"https://api.the-odds-api.com/v4/sports/?apiKey={ODDS_KEY or ''}")
 sports=[]
 if isinstance(data,list):
  for sp in data:
   if isinstance(sp,dict):
    k=sp.get("key","")
    if isinstance(k,str) and k.startswith("basketball_"):
     sports.append(k)
 return sports
def run_basket80(cid=None):
 try:
  tg("BASKET 80%+ - Analizzo TUTTE le partite di oggi nel mondo...",cid,True)
  today=datetime.now(ROME).strftime("%Y-%m-%d")
  sports=all_basketball_sports()
  sel=[]
  for sport in sports:
   url=f"https://api.the-odds-api.com/v4/sports/{sport}/odds/?apiKey={ODDS_KEY or ''}&regions=eu,us,uk,au&markets=h2h&oddsFormat=decimal"
   data=odds_api(url)
   if not isinstance(data,list):
    time.sleep(0.2)
    continue
   for gm in data:
    if not isinstance(gm,dict):
     continue
    ct=gm.get("commence_time","")
    if not isinstance(ct,str) or not ct.startswith(today):
     continue
    best={}
    for bm in gm.get("bookmakers",[]):
     if not isinstance(bm,dict):
      continue
     for mkt in bm.get("markets",[]):
      if not isinstance(mkt,dict) or mkt.get("key")!="h2h":
       continue
      for o in mkt.get("outcomes",[]):
       if not isinstance(o,dict):
        continue
       nome=o.get("name","")
       try:
        q=float(o.get("price"))
       except:
        continue
       if nome not in best or q<best[nome]:
        best[nome]=q
    if len(best)<2:
     continue
    probs={n:100/q for n,q in best.items()}
    tot=sum(probs.values())
    if tot<=0:
     continue
    for n,q in best.items():
     p=probs[n]/tot*100
     if p>=80:
      home=gm.get("home_team","?")
      away=gm.get("away_team","?")
      try:
       fdt=datetime.fromisoformat(ct.replace("Z","+00:00")).astimezone(ROME)
       ora=fdt.strftime("%H:%M")
      except:
       ora="?"
      nome_l=sport.replace("basketball_","").upper()
      sel.append((p,f"[{nome_l}] {home} vs {away} {ora} -> {n} vince {p:.0f}% (quota {q:.2f})"))
    time.sleep(0.2)
  if not sel:
   tg("0 partite basket 80%+ oggi nel mondo",cid,True)
   return
  sel.sort(key=lambda x:x[0],reverse=True)
  out=f"🏀 BASKET 80%+ - {len(sel)} partite di oggi\n\n"
  for p,desc in sel:
   out+=f"{desc}\n"
  tg(out,cid,True)
 except Exception as e:
  tg(f"Errore Basket 80%: {e}",cid,True)
# ================= APPI - SCALATA QUOTA 3 AUTOMATICA =================
def sb_request(method,path,body=None,params=None):
 try:
  if not SB or not SBK:
   return None
  h={"apikey":SBK,"Authorization":"Bearer "+SBK,"Content-Type":"application/json"}
  r=requests.request(method,SB+"/rest/v1/"+path,headers=h,json=body,params=params,timeout=20)
  if r.status_code>=400:
   return None
  if r.text.strip():
   return r.json()
  return []
 except:
  return None
def today_str():
 return datetime.now(ROME).strftime("%Y-%m-%d")
def day_rows(giorno=None):
 rows=sb_request("GET","schedine",params={"data_giorno":"eq."+(giorno or today_str()),"order":"creata_at.asc"})
 return rows or []
def used_teams(rows):
 used=set()
 for r in rows:
  for p in r.get("partite") or []:
   used.add(p.get("home",""))
   used.add(p.get("away",""))
 return {u for u in used if u}
def fixture_odds(fid):
 data=api("https://v3.football.api-sports.io/odds?fixture="+str(fid))
 if not data or data=="LIMIT":
  return None
 mw={}
 dc={}
 multi={}
 try:
  for book in data[0].get("bookmakers",[])[:3]:
   for bet in book.get("bets",[]):
    bn=(bet.get("name") or "").lower()
    for v in bet.get("values",[]):
     val=(v.get("value") or "").strip()
     try:
      q=float(v.get("odd"))
     except:
      continue
     if "match winner" in bn and val in ("Home","Draw","Away"):
      k={"Home":"1","Draw":"X","Away":"2"}[val]
      if k not in mw or q<mw[k]:
       mw[k]=q
     if "double chance" in bn and val in ("1X","12","X2"):
      if val not in dc or q<dc[val]:
       dc[val]=q
     if "multigol" in bn:
      val2=val.replace(" ","")
      for a,b in MULTI_RANGES:
       if val2==f"{a}-{b}":
        if (a,b) not in multi or q<multi[(a,b)]:
         multi[(a,b)]=q
 except:
  return None
 if not mw or not dc or not multi:
  return None
 return mw,dc,multi
def build_candidates():
 rows=day_rows()
 used=used_teams(rows)
 now_dt=datetime.now(ROME)
 data=api("https://v3.football.api-sports.io/fixtures?date="+today_str())
 if not data or data=="LIMIT":
  return [],used
 cands=[]
 for fx in data:
  if fx.get("fixture",{}).get("status",{}).get("short")!="NS":
   continue
  try:
   fd=fx.get("fixture",{}).get("date","").replace("Z","+00:00")
   fdt=datetime.fromisoformat(fd).astimezone(ROME)
  except:
   continue
  if fdt<now_dt+timedelta(minutes=10):
   continue
  tm=fx.get("teams",{})
  hn=tm.get("home",{}).get("name","?")
  an=tm.get("away",{}).get("name","?")
  if hn in used or an in used:
   continue
  fid=fx.get("fixture",{}).get("id")
  lg=fx.get("league",{})
  label=f"[{lg.get('country','')} - {lg.get('name','')}]"
  od=fixture_odds(fid)
  if not od:
   continue
  mw,dc,multi=od
  q1=mw.get("1",99)
  q2=mw.get("2",99)
  if q1<=q2:
   fav=hn
   side="1X"
  else:
   fav=an
   side="X2"
  dco=dc.get(side)
  if not dco or dco<1.15:
   continue
  mv=None
  mo=None
  for key in sorted(multi,key=lambda k:multi[k]):
   if multi[key]>=1.15:
    mv=key
    mo=multi[key]
    break
  if not mv:
   continue
  cands.append({"fid":fid,"label":label,"home":hn,"away":an,"fav":fav,"side":side,"dco":dco,"mr":mv,"mo":mo,"kick":fdt,"league_id":lg.get("id"),"kick_s":fdt.strftime("%H:%M")})
  time.sleep(0.3)
 return cands,used
def build_schedina():
 cands,used=build_candidates()
 cands.sort(key=lambda c:c["dco"])
 picks=[]
 leagues=set()
 q=1.0
 for c in cands:
  if c["league_id"] in leagues:
   continue
  ok=True
  for p in picks:
   if abs((c["kick"]-p["kick"]).total_seconds())<30*60:
    ok=False
    break
  if not ok:
   continue
  nq=q*c["dco"]*c["mo"]
  if nq>3.20:
   continue
  picks.append(c)
  leagues.add(c["league_id"])
  q=nq
  if q>=2.80:
   break
 if q<2.80 or len(picks)<2:
  return None
 partite=[{"label":c["label"],"home":c["home"],"away":c["away"],"fav":c["fav"],"side":c["side"],"dco":c["dco"],"multigol":f"{c['mr'][0]}-{c['mr'][1]}","mo":c["mo"],"kick":c["kick_s"],"fid":c["fid"]} for c in picks]
 row=sb_request("POST","schedine",{"data_giorno":today_str(),"partite":partite,"quota_totale":round(q,2),"stato":"attiva"})
 if row and isinstance(row,list):
  return row[0]
 return None
def notify_schedina(r):
 out=f"🎟️ NUOVA SCHEDINA APPI - Quota {r['quota_totale']} - 10 EURO\n\n"
 for p in r["partite"]:
  out+=f"{p['kick']} {p['label']} {p['home']} vs {p['away']}\n"
  out+=f"  -> {p['side']} ({p['fav']} favorita) @ {p['dco']}\n"
  out+=f"  -> Multigol {p['multigol']} @ {p['mo']}\n\n"
 out+=f"Quota totale: {r['quota_totale']}"
 tg(out)
def check_schedina(r):
 for p in r["partite"]:
  d=api("https://v3.football.api-sports.io/fixtures?id="+str(p["fid"]))
  if not d or d=="LIMIT":
   return None
  fx=d[0]
  st=fx.get("fixture",{}).get("status",{}).get("short","")
  if st not in ("FT","AET","PEN"):
   return None
  gh=fx.get("goals",{}).get("home") or 0
  ga=fx.get("goals",{}).get("away") or 0
  tot=gh+ga
  side=p["side"]
  if side=="1X":
   win=gh>=ga
  elif side=="X2":
   win=ga>=gh
  else:
   win=gh!=ga
  if not win:
   return "persa"
  a,b=p["multigol"].split("-")
  if not (int(a)<=tot<=int(b)):
   return "persa"
 return "vinta"
def saldo_giorno(rows):
 v=sum(1 for r in rows if r.get("stato")=="vinta")
 p=sum(1 for r in rows if r.get("stato")=="persa")
 won=round(sum(float(r["quota_totale"])*STAKE for r in rows if r.get("stato")=="vinta"),2)
 spent=round(len(rows)*STAKE,2)
 return len(rows),v,p,won,spent,round(won-spent,2)
def send_daily_summary():
 rows=day_rows()
 n,v,p,won,spent,saldo=saldo_giorno(rows)
 tg(f"🌙 RIEPILOGO APPI DEL GIORNO {today_str()}\n\nSchedine: {n} - Vinte: {v} - Perse: {p}\nSpeso: {spent:.0f} EURO\nVinto: {won:.2f} EURO\nSALDO OGGI CON 10 EURO: {saldo:+.2f} EURO")
_summary_day=None
def appi_scheduler():
 global appi_on,_summary_day
 while True:
  try:
   now=datetime.now(ROME)
   if now.hour==23 and now.minute>=59 and _summary_day!=today_str():
    _summary_day=today_str()
    send_daily_summary()
   if not appi_on:
    appi_wake.wait(30)
    appi_wake.clear()
    continue
   rows=day_rows()
   active=[r for r in rows if r.get("stato")=="attiva"]
   if active:
    r=active[0]
    res=check_schedina(r)
    if res:
     n,v,p,won,spent,saldo=saldo_giorno(rows)
     if res=="vinta":
      sb_request("PATCH","schedine",{"stato":"vinta","risolta_at":datetime.now(ROME).isoformat()},{"id":"eq."+r["id"]})
      nuovo=round(saldo+float(r["quota_totale"])*STAKE,2)
      tg(f"✅ VINTA! Quota {r['quota_totale']} - +{round(float(r['quota_totale'])*STAKE,2)} EURO\n\nOggi: {n+1} schedine - Vinte: {v+1} - Perse: {p}\nSALDO OGGI CON 10 EURO: {nuovo:+.2f} EURO\n\nEcco la prossima schedina da quota 3...")
     else:
      sb_request("PATCH","schedine",{"stato":"persa","risolta_at":datetime.now(ROME).isoformat()},{"id":"eq."+r["id"]})
      tg(f"❌ PERSA, riparto. Quota {r['quota_totale']} - -10 EURO\n\nOggi: {n+1} schedine - Vinte: {v} - Perse: {p+1}\nSALDO OGGI CON 10 EURO: {saldo:+.2f} EURO")
     time.sleep(10)
     continue
   else:
    if len(rows)<60:
     r=build_schedina()
     if r:
      notify_schedina(r)
   appi_wake.wait(60)
   appi_wake.clear()
  except Exception as e:
   print(e)
   time.sleep(60)
APPI_HTML="""<!DOCTYPE html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>APPI - Scalata Quota 3</title><style>*{margin:0;padding:0;box-sizing:border-box}body{font-family:system-ui,sans-serif;background:#0d1117;color:#e6edf3;padding:20px}.w{max-width:640px;margin:0 auto}h1{font-size:22px;margin-bottom:4px}.s{color:#8b949e;font-size:14px;margin-bottom:16px}.p{background:#161b22;border:1px solid #30363d;border-radius:12px;padding:16px;margin-bottom:14px}.p h2{font-size:12px;text-transform:uppercase;color:#8b949e;margin-bottom:10px}.sr{display:flex;justify-content:space-between;align-items:center}.sw{position:relative;width:60px;height:30px}.sw input{opacity:0;width:0;height:0}.sl{position:absolute;inset:0;background:#30363d;border-radius:30px;cursor:pointer;transition:.2s}.sl:before{content:"";position:absolute;width:22px;height:22px;border-radius:50%;background:#e6edf3;top:4px;left:4px;transition:.2s}input:checked+.sl{background:#1a7f37}input:checked+.sl:before{transform:translateX(30px)}.sa{font-size:24px;font-weight:800}.pos{color:#3fb950}.neg{color:#f85149}.e{color:#8b949e;font-size:14px}.m{padding:10px;border:1px solid #30363d;border-radius:8px;margin-bottom:8px;background:#0d1117;font-size:14px}.b{padding:3px 10px;border-radius:16px;font-size:12px;font-weight:700}.bv{background:#1a3a1f;color:#3fb950}.bp{background:#4a1d20;color:#f85149}.h{display:flex;justify-content:space-between;padding:10px;border:1px solid #30363d;border-radius:8px;margin-bottom:6px;font-size:14px}</style></head><body><div class="w"><h1>APPI</h1><div class="s">Scalata Quota 3 Automatica</div><div class="p sr"><strong>APPI AUTOMATICA</strong><label class="sw"><input type="checkbox" id="sw" checked><span class="sl"></span></label></div><div class="p"><h2>SALDO OGGI CON 10 EURO</h2><div class="sa pos" id="sa">0 euro</div><div class="e" id="riep"></div></div><div class="p"><h2>Schedina attiva</h2><div id="at" class="e">Nessuna schedina attiva.</div></div><div class="p"><h2>Storico di oggi</h2><div id="st" class="e">Nessuna schedina oggi.</div></div></div><script>const $=id=>document.getElementById(id);$('sw').addEventListener('change',e=>{fetch('/api/appi/toggle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({on:e.target.checked})})});async function rf(){try{const r=await fetch('/api/appi/state');if(!r.ok)return;const s=await r.json();$('sw').checked=s.on;const sa=$('sa');sa.textContent=(s.saldo>=0?'+':'')+s.saldo+' euro';sa.className='sa '+(s.saldo>=0?'pos':'neg');$('riep').textContent='Oggi: '+s.n+' schedine - '+s.vinte+' Vinte - '+s.perse+' Perse | Speso '+s.speso+' - Vinto '+s.vinto;const at=$('at');if(s.attiva){at.innerHTML='';for(const p of s.attiva.partite||[]){const d=document.createElement('div');d.className='m';d.textContent=p.kick+' '+p.label+' '+p.home+' vs '+p.away+' | '+p.side+' + Multigol '+p.multigol;at.appendChild(d)}const q=document.createElement('div');q.className='h';q.innerHTML='<span>Quota totale</span><strong>'+s.attiva.quota_totale+'</strong>';at.appendChild(q);at.className='';}else{at.textContent='Nessuna schedina attiva.';at.className='e';}const st=$('st');if(s.storico&&s.storico.length){st.innerHTML='';for(const x of s.storico){const d=document.createElement('div');d.className='h';const lb=x.stato==='vinta'?'VINTA':(x.stato==='persa'?'PERSA':'ATTIVA');const cl=x.stato==='vinta'?'bv':(x.stato==='persa'?'bp':'');d.innerHTML='<span>Quota '+x.quota_totale+' - '+(x.partite||[]).length+' partite</span><span class="b '+cl+'">'+lb+'</span>';st.appendChild(d)}st.className='';}else{st.textContent='Nessuna schedina oggi.';st.className='e';}}catch(e){}}setInterval(rf,10000);rf();</script></body></html>"""
@app.route("/appi")
def appi_page():
 return Response(APPI_HTML,mimetype="text/html")
@app.route("/api/appi/state")
def appi_state():
 rows=day_rows()
 n,v,p,won,spent,saldo=saldo_giorno(rows)
 attiva=next((r for r in rows if r.get("stato")=="attiva"),None)
 return {"on":appi_on,"n":n,"vinte":v,"perse":p,"speso":spent,"vinto":won,"saldo":saldo,"attiva":attiva,"storico":list(reversed(rows))[:20]}
@app.route("/api/appi/toggle",methods=["POST"])
def appi_toggle():
 global appi_on
 from flask import request as rq
 d=rq.get_json(silent=True) or {}
 appi_on=bool(d.get("on"))
 if appi_on:
  appi_wake.set()
 return {"on":appi_on}
# ================= FINE APPI =================
def live_loop():
 tg("BOT V56 SLIM + APPI ATTIVO - ZERO FILTRI - TUTTO IL MONDO 24H",None)
 while True:
  try:
   if is_paused:
    time.sleep(30)
    continue
   games=api("https://v3.football.api-sports.io/fixtures?live=all")
   if games=="LIMIT":
    time.sleep(3600)
    continue
   if not games:
    time.sleep(60)
    continue
   for g in games:
    fid=g.get("fixture",{}).get("id")
    mm=g.get("fixture",{}).get("status",{}).get("elapsed")
    if mm is None:
     continue
    gh=g.get("goals",{}).get("home")
    ga=g.get("goals",{}).get("away")
    tm=g.get("teams",{})
    home=tm.get("home",{}).get("name")
    away=tm.get("away",{}).get("name")
    label=fmt(g,mm)
    if fid not in av_sfiga_score:
     av_sfiga_score[fid]=(gh,ga)
    else:
     oh,oa=av_sfiga_score[fid]
     if gh!=oh or ga!=oa:
      chi="HOME" if gh>oh else "AWAY"
      av_sfiga_score[fid]=(gh,ga)
      sf=get_sfigata(fid)
      if sf:
       tipo,qs,tf,qf=sf
       if chi==tipo:
        sg=gh if tipo=="HOME" else ga
        fg=ga if tipo=="HOME" else gh
        if sg>=fg:
         stato="PAREGGIA" if sg==fg else "VANTAGGIO"
         ns=home if tipo=="HOME" else away
         nf=away if tipo=="HOME" else home
         tg(f"⚫ SFIGATA {stato} {label}\nSfigata {ns} @{qs}\nFavorita {nf} @{qf}")
         av_sfiga_sent.add(fid)
    stats=get_team_stats(fid)
    if stats=="LIMIT":
     time.sleep(3600)
     continue
    sot=sum(t[1] for t in stats)
    cor=sum(t[2] for t in stats)
    if 30<=mm<=45 and fid not in av_s_first:
     if sot>=4 or cor>=6:
      tg(f"🔥 PREPARATI {label} Tiri in porta:{sot} Corner:{cor}")
      av_s_first.add(fid)
    if 60<=mm<=85 and fid not in av_s:
     if sot>=7:
      tg(f"🚀 GIOCALO {label} Tiri in porta:{sot}")
      av_s.add(fid)
      av_g[fid]=gh+ga
    for nome,s,corp,pos in stats:
     key=(fid,nome)
     if key in av_sts:
      continue
     if s>=3 and corp>=4 and pos>60:
      av_sts[key]=True
      tg(f"⚽ STA PER SEGNARE {label}\n{nome}: Tiri in porta {s} | Corner {corp} | Possesso {pos}%")
   for g in games:
    fid=g.get("fixture",{}).get("id")
    if fid in av_g:
     gh2=g.get("goals",{}).get("home")
     ga2=g.get("goals",{}).get("away")
     if gh2+ga2>av_g[fid]:
      tg(f"🟢 GOAL VINTO! {fmt(g)}")
      del av_g[fid]
   time.sleep(60)
  except Exception as e:
   print(e)
   time.sleep(15)
def acquire_single_instance():
 f=open("/tmp/bot_v56.lock","w")
 try:
  fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  return f
 except OSError:
  f.close()
  return None
def poll():
 global is_paused,last_id,appi_on
 try:
  if BOT:
   requests.get("https://api.telegram.org/bot"+BOT+"/deleteWebhook?drop_pending_updates=true",timeout=10)
 except:
  pass
 while True:
  try:
   if not BOT:
    time.sleep(20)
    continue
   base="https://api.telegram.org/bot"+BOT
   url=base+"/getUpdates?offset="+str(last_id+1)+"&timeout=20"
   r=requests.get(url,timeout=30).json()
   if r.get("ok"):
    for u in r.get("result",[]):
     last_id=u["update_id"]
     if last_id in seen:
      continue
     seen.add(last_id)
     msg=u.get("message",{})
     txt=(msg.get("text") or "").strip()
     low=txt.lower()
     cid=msg.get("chat",{}).get("id")
     if not txt:
      continue
     if "chiudi menu" in low:
      tg("Menu chiuso",cid,True,True)
      continue
     if "spegni" in low:
      is_paused=True
      tg("PAUSA",cid)
      continue
     if "accendi" in low or "/start" in low:
      is_paused=False
      tg("BOT V56 SLIM + APPI ATTIVO - ZERO FILTRI - TUTTO IL MONDO 24H",cid,True)
      continue
     if "status" in low:
      rows=day_rows()
      n,v,p,won,spent,saldo=saldo_giorno(rows)
      tg(f"STATUS V56 SLIM + APPI\nLIVE 24H OK - QUOTA 1.80 OK - BASKET 80% OK\nAPPI: {'ON' if appi_on else 'OFF'}\nSchedine oggi: {n} - Vinte: {v} - Perse: {p}\nSPESO: {spent:.0f} - VINTO: {won:.2f} - SALDO: {saldo:+.2f} EURO",cid)
      continue
     if "appi off" in low:
      appi_on=False
      tg("APPI AUTOMATICA OFF - la scalata e in pausa",cid)
      continue
     if "appi on" in low or "appi" in low:
      appi_on=True
      tg("APPI AUTOMATICA ON - cerco subito la prima schedina da quota 3...",cid)
      appi_wake.set()
      continue
     if "quota" in low or "1.80" in low:
      run_quota180(cid)
      continue
     if "basket" in low:
      run_basket80(cid)
      continue
  except:
   pass
  time.sleep(2)
_LOCK=acquire_single_instance()
if _LOCK:
 threading.Thread(target=poll,daemon=True).start()
 threading.Thread(target=live_loop,daemon=True).start()
 threading.Thread(target=cache_cleaner,daemon=True).start()
 threading.Thread(target=appi_scheduler,daemon=True).start()
if __name__=="__main__":
 app.run(host="0.0.0.0",port=int(os.environ.get("PORT",10000)),use_reloader=False)
