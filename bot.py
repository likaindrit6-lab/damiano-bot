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
  tg(f"Errore Basket 80%: {e}",# ================= APPI - SCALATA QUOTA 3 AUTOMATICA =================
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
  mw,dc,m,True)8
