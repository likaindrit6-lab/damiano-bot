import os,time,requests,threading,json,fcntl,re
from flask import Flask
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
BOT=os.getenv("BOT_TOKEN")
CHAT=os.getenv("CHAT_ID")
KEY=os.getenv("API_FOOTBALL_KEY")
ODDS_KEY=os.getenv("ODDS_API_KEY")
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
TAST={"keyboard":[[{"text":"QUOTA 1.80 SICURA 90%"},{"text":"BASKET METODO"}],[{"text":"STATUS"},{"text":"ACCENDI"},{"text":"SPEGNI"}],[{"text":"CHIUDI MENU"}]],"resize_keyboard":True}
TAST_C={"remove_keyboard":True}
app=Flask(__name__)
@app.route("/")
def home():
 return "BOT V57 BASKET",200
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
# --- BASKET METODO DAMIANO (API-Basketball api-sports.io) ---
# Metodo: favorita handicap -12.5 o piu' negativo, totale visibile = partita
# forte/elite (segnale di Damiano), nazione + campionato sempre, orario
# Europe/Rome, primi quarti H2H precedenti vs linea Over 1o quarto di oggi.
# Avviso automatico circa 20 minuti prima. Solo segnali Telegram: nessuna
# puntata automatica, nessun accesso al conto bet365.
# Token: scan completo max ogni 30 min (cache), cap quote per scan, H2H solo
# per le candidate. Con 7500 token/giorno deve bastare e avanzare.
BASKET_KEY=os.getenv("API_BASKETBALL_KEY") or KEY
BASKET_BASE="https://v1.basketball.api-sports.io"
BASKET_SCAN_TTL=1800
BASKET_MAX_ODDS=120
_basket_cache={"ts":0,"cand":[],"stats":{}}
_basket_alerted=set()
_basket_lock=threading.Lock()
_ELITE_BASKET=("euroleague","eurocup","champions league","nba","acb","lega a","bbl","bundesliga","super league","pro a","lnb","aba","nbl","cba","b.league","kbl","p. league","vtb","liga endesa","serie a","basket league","ligue","cup")
def api_basket(path):
    try:
        r=requests.get(BASKET_BASE+path,headers={"x-apisports-key":BASKET_KEY},timeout=30)
        if r.status_code==429:
            return "LIMIT"
        return r.json().get("response",[])
    except Exception:
        return []
def _b_num(s):
    m=re.findall(r"-?\d+(?:\.\d+)?",str(s))
    if not m:
        return None
    try:
        return float(m[-1])
    except Exception:
        return None
def _b_parse_odds(data):
    # Ritorna dict con handicap favorito (<= -12.5), lato, totale, linea 1Q.
    # I nomi dei mercati API-Basketball variano: parsing difensivo, mai inventare.
    out={"handicap":None,"fav_side":None,"total":None,"q1":None}
    if not data or data=="LIMIT" or not isinstance(data,list):
        return out
    for item in data:
        if not isinstance(item,dict):
            continue
        for book in item.get("bookmakers",[]) or []:
            if not isinstance(book,dict):
                continue
            for bet in book.get("bets",[]) or []:
                if not isinstance(bet,dict):
                    continue
                name=str(bet.get("name","")).lower()
                is_q1=("1st quarter" in name or "first quarter" in name or "1 quarter" in name or "quarter 1" in name)
                for v in bet.get("values",[]) or []:
                    if not isinstance(v,dict):
                        continue
                    val=str(v.get("value",""))
                    low=val.lower()
                    num=_b_num(val)
                    if num is None:
                        continue
                    if ("handicap" in name or "spread" in name) and not is_q1 and "half" not in name:
                        side=None
                        if "home" in low or low.strip().startswith("1"):
                            side="home"
                        elif "away" in low or low.strip().startswith("2"):
                            side="away"
                        if side and num<=-12.5:
                            if out["handicap"] is None or num<out["handicap"]:
                                out["handicap"]=num
                                out["fav_side"]=side
                    elif is_q1 and ("over" in low or "o " in low):
                        if out["q1"] is None and num>0:
                            out["q1"]=num
                    elif ("over/under" in name or "total" in name) and not is_q1 and "half" not in name and "team" not in name:
                        if "over" in low and out["total"] is None and num>0:
                            out["total"]=num
    return out
def _b_h2h_q1(hid,aid):
    # Primi quarti dei testa a testa precedenti (ultimi 5 con parziali).
    ck=f"bh2h_{hid}_{aid}"
    v=cache_get(ck)
    if v is not None:
        return v
    data=api_basket(f"/games?h2h={hid}-{aid}")
    if data=="LIMIT":
        return "LIMIT"
    rows=[]
    if isinstance(data,list):
        for g in data:
            if not isinstance(g,dict):
                continue
            sc=g.get("scores",{}) or {}
            try:
                qh=(sc.get("home",{}) or {}).get("quarter_1")
                qa=(sc.get("away",{}) or {}).get("quarter_1")
                if qh is None or qa is None:
                    continue
                rows.append((str(g.get("date","")),int(qh)+int(qa)))
            except Exception:
                continue
    rows.sort(reverse=True)
    out=[t for _,t in rows[:5]]
    cache_set(ck,out)
    return out
def _b_game_start(g):
    try:
        d=str(g.get("date","")).replace("Z","+00:00")
        dt=datetime.fromisoformat(d)
        if dt.tzinfo is None:
            dt=dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(ROME)
    except Exception:
        return None
def scan_basket(force=False):
    # Ritorna (candidate, stats) oppure ("LIMIT", stats) / ("NOKEY", stats).
    with _basket_lock:
        if not force and time.time()-_basket_cache["ts"]<BASKET_SCAN_TTL and _basket_cache["ts"]:
            return _basket_cache["cand"],_basket_cache["stats"]
        if not BASKET_KEY:
            return "NOKEY",{}
        today=datetime.now(ROME).strftime("%Y-%m-%d")
        games=api_basket(f"/games?date={today}&timezone=Europe/Rome")
        if games=="LIMIT":
            return "LIMIT",{}
        now_dt=datetime.now(ROME)
        upcoming=[]
        if isinstance(games,list):
            for g in games:
                if not isinstance(g,dict):
                    continue
                st=str((g.get("status",{}) or {}).get("short","")).upper()
                start=_b_game_start(g)
                if start is None or start<=now_dt:
                    continue
                if st not in ("NS",""):
                    continue
                lg=g.get("league",{}) or {}
                co=g.get("country",{}) or {}
                label=(str(co.get("name",""))+" "+str(lg.get("name",""))).lower()
                elite=any(k in label for k in _ELITE_BASKET)
                upcoming.append((0 if elite else 1,start,g))
        upcoming.sort(key=lambda x:(x[0],x[1]))
        stats={"today":len(upcoming),"checked":0,"no_handicap":0,"skipped_cap":0,"updated":now_dt.strftime("%H:%M")}
        cand=[]
        for _,start,g in upcoming:
            if stats["checked"]>=BASKET_MAX_ODDS:
                stats["skipped_cap"]+=1
                continue
            gid=g.get("id")
            if gid is None:
                continue
            stats["checked"]+=1
            odds=api_basket(f"/odds?game={gid}")
            if odds=="LIMIT":
                return "LIMIT",stats
            parsed=_b_parse_odds(odds)
            if parsed["handicap"] is None:
                stats["no_handicap"]+=1
                time.sleep(0.15)
                continue
            tm=g.get("teams",{}) or {}
            home=(tm.get("home",{}) or {}).get("name","?")
            away=(tm.get("away",{}) or {}).get("name","?")
            hid=(tm.get("home",{}) or {}).get("id")
            aid=(tm.get("away",{}) or {}).get("id")
            lg=g.get("league",{}) or {}
            co=g.get("country",{}) or {}
            fav=home if parsed["fav_side"]=="home" else away
            h2h=[]
            if hid and aid and len(cand)<20:
                h=_b_h2h_q1(hid,aid)
                if h=="LIMIT":
                    return "LIMIT",stats
                h2h=h or []
            cand.append({"id":gid,"start":start,"country":co.get("name","?"),"league":lg.get("name","?"),"home":home,"away":away,"fav":fav,"handicap":parsed["handicap"],"total":parsed["total"],"q1":parsed["q1"],"h2h_q1":h2h})
            time.sleep(0.15)
        cand.sort(key=lambda c:c["start"])
        _basket_cache["ts"]=time.time()
        _basket_cache["cand"]=cand
        _basket_cache["stats"]=stats
        return cand,stats
def fmt_basket(c):
    ora=c["start"].strftime("%H:%M")
    lines=[f"🏀 [{c['country']} - {c['league']}] {c['home']} vs {c['away']} - {ora}"]
    if c["total"] is not None:
        tot=f"Totale {c['total']:.1f} visibile (partita forte/elite)"
    else:
        tot="Totale non visibile nelle quote API"
    if c["q1"] is not None:
        q1=f"Over 1°Q linea {c['q1']:.1f}"
    else:
        q1="Over 1°Q: linea non disponibile nelle quote API, controlla in schedina"
    lines.append(f"Favorita {c['fav']} handicap {c['handicap']:.1f} | {tot} | {q1}")
    if c["h2h_q1"]:
        vals=", ".join(str(x) for x in c["h2h_q1"])
        if c["q1"] is not None:
            sopra=sum(1 for x in c["h2h_q1"] if x>c["q1"])
            lines.append(f"1°Q testa a testa precedenti: {vals} (sopra linea {sopra}/{len(c['h2h_q1'])})")
        else:
            lines.append(f"1°Q testa a testa precedenti: {vals} (confrontali con la linea in schedina)")
    else:
        lines.append("1°Q testa a testa precedenti: parziali non disponibili")
    return "\n".join(lines)
def run_basket_metodo(cid=None):
    try:
        tg("BASKET METODO - Cerco le partite di oggi con favorita handicap -12.5 in su (nazione, campionato, orario)...",cid,True)
        cand,stats=scan_basket()
        if cand=="NOKEY":
            tg("Basket: manca la chiave API_BASKETBALL_KEY nelle variabili del bot.",cid,True)
            return
        if cand=="LIMIT":
            tg("Basket: limite token API-Basketball raggiunto, riprova piu' tardi.",cid,True)
            return
        if not cand:
            tg(f"0 partite basket col metodo oggi (controllate {stats.get('checked',0)}, senza quote handicap disponibili {stats.get('no_handicap',0)}).",cid,True)
            return
        out=f"🏀 BASKET METODO - {len(cand)} partite di oggi (aggiornato {stats.get('updated','?')})\n\n"
        for c in cand:
            out+=fmt_basket(c)+"\n\n"
        out+=f"Controllate {stats.get('checked',0)} partite, {stats.get('no_handicap',0)} senza quote handicap nelle API (non inventate)."
        if stats.get("skipped_cap"):
            out+=f" Altre {stats['skipped_cap']} non controllate per risparmiare token (priorita' alle elite)."
        out+="\nVerifica finale in schedina bet365: linea bassa Over 1°Q a quota circa 1.20 solo se quel mercato c'e' davvero. Nessuna e' sicura."
        tg(out,cid,True)
    except Exception as e:
        tg(f"Errore Basket Metodo: {e}",cid,True)
def basket_alert_loop():
    # Avviso una sola volta circa 20 minuti prima dell'inizio.
    while True:
        try:
            now_dt=datetime.now(ROME)
            if not is_paused and 6<=now_dt.hour<=23:
                cand,stats=scan_basket()
                if isinstance(cand,list):
                    for c in cand:
                        mins=(c["start"]-now_dt).total_seconds()/60
                        key=(now_dt.strftime("%Y-%m-%d"),c["id"])
                        if 10<=mins<=25 and key not in _basket_alerted:
                            _basket_alerted.add(key)
                            tg("⏰ BASKET tra circa 20 minuti\n"+fmt_basket(c)+"\nControlla in schedina bet365 la linea bassa Over 1°Q prima di giocarla.")
            time.sleep(300)
        except Exception as e:
            print(e)
            time.sleep(300)
def live_loop():
 tg("BOT V56 SLIM ATTIVO - ZERO FILTRI - TUTTO IL MONDO 24H",None)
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
 global is_paused,last_id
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
      tg("BOT V56 SLIM ATTIVO - ZERO FILTRI - TUTTO IL MONDO 24H",cid,True)
      continue
     if "status" in low:
      tg("STATUS V57 - QUOTA 1.80 + BASKET METODO (handicap -12.5, avviso 20 min prima) + LIVE 24H OK",cid)
      continue
     if "quota" in low or "1.80" in low:
      run_quota180(cid)
      continue
     if "basket" in low:
      run_basket_metodo(cid)
      continue
  except:
   pass
  time.sleep(2)
_LOCK=acquire_single_instance()
if _LOCK:
 threading.Thread(target=poll,daemon=True).start()
 threading.Thread(target=live_loop,daemon=True).start()
 threading.Thread(target=cache_cleaner,daemon=True).start()
 threading.Thread(target=basket_alert_loop,daemon=True).start()
if __name__=="__main__":
 app.run(host="0.0.0.0",port=int(os.environ.get("PORT",10000)),use_reloader=False)
