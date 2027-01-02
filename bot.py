import os,time,requests,threading,json,fcntl,re
from flask import Flask
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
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
av_tiri_totali=set()  # V77: totale tiri in porta gia avvisato, una volta a partita
av_sfiga_score={}
av_sfiga_sent=set()
av_sts={}
av_rosso=set()  # (fid, squadra) rossi gia' avvisati
_stats_cache={}
# --- BANCA BETFAIR EXCHANGE (solo avvisi Telegram, il bot non punta) ---
# Damiano gioca in banca il risultato "quasi impossibile": se la squadra
# che spinge fa gol, il risultato attuale non puo' piu' uscire e vince lui;
# se la favorita a quota bassa e' in difficolta', banca la favorita.
# Il pulsante riusa l'ultima scansione live gia' fatta dal bot: zero
# chiamate API extra, zero token bruciati. Nessuna chiave Betfair.
_live_banca={"ts":0,"signals":[]}
_sfigata_cache={}
_sfigata_banca_sent=set()
# Regola Damiano 18/12/2026 (Viettel 1-1 al 37'): bancare la favorita
# troppo presto e' rischioso, la favorita in casa ha ancora meta' partita
# per segnare. La riga BANCA favorita esce solo dal 60' in poi, e solo
# se la sfigata in quel momento non sta perdendo.
BANCA_FAVORITA_DA_MINUTO=60
def _banca_rischio(quota):
 # Conto su 10 euro bancati: se entra incassi 10 (meno commissione
 # Betfair), se salta perdi 10 x (quota-1). Es. quota 1.08 -> 0.80.
 try:
  q=float(quota)
 except:
  return "quota da vedere in Exchange"
 if q<=1:
  return "quota da vedere in Exchange"
 return f"banchi 10\u20ac: se entra incassi 10\u20ac (meno commissione), se salta perdi {10*(q-1):.2f}\u20ac"
def _banca_risultato(gh,ga):
 return f"BANCA risultato attuale {gh}-{ga} (col prossimo gol quel risultato non puo' piu' uscire)"
def run_banca(cid=None):
 try:
  eta=time.time()-_live_banca["ts"] if _live_banca["ts"] else None
  segnali=_live_banca["signals"]
  if eta is None or eta>180 or not segnali:
   if is_paused:
    tg("💱 BANCA BETFAIR: bot in pausa (SPEGNI), nessun segnale banca adesso. Premi ACCENDI e riprova tra un minuto.",cid,True)
   elif eta is None:
    tg("💱 BANCA BETFAIR: prima scansione live ancora in corso, nessun segnale banca adesso. Riprova tra un minuto.",cid,True)
   else:
    tg("💱 BANCA BETFAIR: nessun segnale banca adesso.",cid,True)
   return
  out=f"💱 BANCA BETFAIR EXCHANGE - {len(segnali)} segnali live adesso\n"
  for sg in segnali:
   out+=f"\n{sg['label']}\n  {sg['tipo']}\n  👉 {sg['banca']}\n  {sg['rischio']}\n"
  out+="\nIl bot non entra in Betfair: vai tu in Exchange e banchi a mano. Quote banca da vedere li', salvo dove il conto e' gia' scritto."
  tg(out,cid,True)
 except Exception as e:
  tg(f"Errore BANCA BETFAIR: {e}",cid,True)
TAST={"keyboard":[[{"text":"BASKET METODO"}],[{"text":"VOLLEY"},{"text":"HOCKEY"},{"text":"PALLAMANO"}],[{"text":"STATUS"},{"text":"ACCENDI"},{"text":"SPEGNI"}],[{"text":"BANCA BETFAIR"},{"text":"TOTALE BASKET"},{"text":"TOTALE PALLAMANO"},{"text":"TOTALE VOLLEY"}],[{"text":"CHIUDI MENU"}]],"resize_keyboard":True}
TAST_C={"remove_keyboard":True}
app=Flask(__name__)
@app.route("/")
def home():
 return "BOT V77 - TOTALE 3 TIRI IN PORTA PRIMO TEMPO + V76 IDENTICA",200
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
def _righe_stats_sfigata(fid):
 stats_sf=get_team_stats(fid)
 if stats_sf and stats_sf!="LIMIT":
  righe=""
  for nome_s,sot_s,cor_s,pos_s in stats_sf:
   righe+=f"\n{nome_s}: Tiri in porta {sot_s} | Corner {cor_s} | Possesso {pos_s}%"
  return righe
 return "\nStatistiche live non arrivate dalle API in questo momento"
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
# --- SPORT METODO DAMIANO (API-Sports: basket, volley, hockey, pallamano) ---
# Semplice, come chiesto da Damiano il 17/12/2026: solo pre-match.
# Partite di oggi (24 ore su 24) con favorita handicap forte, avviso
# automatico circa 20 minuti prima dell'inizio. Tutto qua: niente ricerche
# extra, niente bet365, dopo va lui a cercarla in schedina.
# Segnale: nazione, campionato, squadre, orario Europe/Rome, favorita e
# handicap, totale solo se gia' nella stessa risposta quote.
# Soglie handicap forte per sport:
#   basket    -10.0 punti in su
#   volley    -10.5 punti totali in su, oppure -1.5 set in su
#   hockey    -1.5 gol in su
#   pallamano -5.5 gol in su
# Token: Damiano ha 100 token gratis/giorno per sport e gli basta UNA
# ricerca al giorno per sport (fa il giro e se li salva). Quindi la
# scansione si fa una sola volta al giorno per sport: pulsante e avvisi
# 20 minuti prima riusano la lista salvata, senza nuove chiamate API.
# Il giorno dopo si rifa' il giro da capo.
# Endpoint difensivi: games?date= e odds?date= con fallback odds?game=.
# Se per uno sport le quote handicap non arrivano, il bot lo dice in una
# riga, senza inventare. Solo segnali Telegram, nessuna puntata.
SPORTS={
 "basket":{"label":"BASKET METODO","emoji":"🏀","base":"https://v1.basketball.api-sports.io","env":"API_BASKETBALL_KEY","soglia":-10.0,"soglia_txt":"handicap -10 in su","total_min":80},
 "volley":{"label":"VOLLEY","emoji":"🏐","base":"https://v1.volleyball.api-sports.io","env":"API_VOLLEYBALL_KEY","soglia":-10.5,"soglia_set":-1.5,"soglia_txt":"handicap -10.5 punti o -1.5 set in su","total_min":100},
 "hockey":{"label":"HOCKEY","emoji":"🏒","base":"https://v1.hockey.api-sports.io","env":"API_HOCKEY_KEY","soglia":-1.5,"soglia_txt":"handicap -1.5 in su","total_min":2},
 "pallamano":{"label":"PALLAMANO","emoji":"🤾","base":"https://v1.handball.api-sports.io","env":"API_HANDBALL_KEY","soglia":-5.5,"soglia_txt":"handicap -5.5 in su","total_min":25},
}
SPORT_MAX_ODDS=90
SPORT_WORKERS=8  # quote/H2H in parallelo: stessa quantita chiamate, niente attesa in fila
_sport_cache={k:{"ts":0,"date":"","limit_date":"","cand":[],"stats":{}} for k in SPORTS}
_sport_alerted=set()
# Lock per sport: una scansione volley lenta non blocca piu basket (prima un lock unico per tutti).
_sport_locks={k:threading.Lock() for k in SPORTS}
def _sport_key(cfg):
    return os.getenv(cfg["env"]) or KEY
def api_sport(cfg,path):
    try:
        r=requests.get(cfg["base"]+path,headers={"x-apisports-key":_sport_key(cfg)},timeout=10)
        if r.status_code==429:
            return "LIMIT"
        return r.json().get("response",[])
    except Exception:
        return []
def _s_num(s):
    m=re.findall(r"-?\d+(?:\.\d+)?",str(s))
    if not m:
        return None
    try:
        return float(m[-1])
    except Exception:
        return None
def _s_book_name(book):
    return str(book.get("name") or book.get("bookmaker") or "").strip()
def _s_is_bet365(name):
    n=name.lower().replace(" ","").replace("-","")
    return "bet365" in n
def _s_odd(v):
    try:
        return float(v.get("odd"))
    except Exception:
        return None
def _s_num_signed(s):
    # V76 basket: segno esplicito, +18.5 resta positivo e -18.5 negativo.
    m=re.findall(r"[+-]?\d+(?:\.\d+)?",str(s))
    if not m:
        return None
    try:
        return float(m[-1])
    except Exception:
        return None
def _s_side(low,hn,an):
    if "away" in low:
        return "away"
    if "home" in low:
        return "home"
    if hn and hn in low:
        return "home"
    if an and an in low:
        return "away"
    t=low.strip()
    if t.startswith("1"):
        return "home"
    if t.startswith("2"):
        return "away"
    return None
def _s_moneyline_fav(ml_cands,main_book):
    # Stessa risposta quote gia' scaricata: zero chiamate extra.
    # Preferisci il bookmaker della linea handicap scelta, poi bet365,
    # poi gli altri. Serve coppia casa/trasferta dello stesso bookmaker
    # e favorita chiara (quota bassa almeno 20% sotto l'altra).
    if not ml_cands:
        return None
    books=[]
    for c in ml_cands:
        if c["book"] not in books:
            books.append(c["book"])
    order=sorted(books,key=lambda b:(0 if b==main_book else 1 if _s_is_bet365(b) else 2))
    for book in order:
        odds={}
        for c in ml_cands:
            if c["book"]==book and c["odd"] and c["odd"]>1:
                if c["side"] not in odds or c["odd"]<odds[c["side"]]:
                    odds[c["side"]]=c["odd"]
        if "home" in odds and "away" in odds:
            fav="home" if odds["home"]<odds["away"] else "away"
            other="away" if fav=="home" else "home"
            if odds[fav]<=odds[other]*0.80:
                return fav
            return None
    return None
def _s_parse_odds(data,home,away,cfg,sport):
    # BASKET (detto da Damiano 27/12/2026, segnale Corea -10.5 API contro
    # -4.5 bet365): NON prendere l'handicap piu' forte tra tutti i
    # bookmaker, perche' quello e' spesso una linea alternativa.
    # Se nelle API c'e' bet365 si usano solo le sue linee; in ogni caso
    # la linea principale e' quella con quota piu' vicina a 1.90.
    # Il segnale dice sempre da quale bookmaker viene la linea.
    # Altri sport: comportamento V73 invariato.
    # V76 (31/12/2026, Memphis-East Carolina e UCLA W-Northwestern W
    # con favorita invertita): l'etichetta handicap da sola non basta.
    # Si incrocia col mercato vincente gia' nella stessa risposta: se
    # la favorita chiara del vincente e' l'altra squadra, fav_side
    # segue il vincente; linea, totale e Fonte restano quelli scelti.
    out={"handicap":None,"fav_side":None,"hcap_txt":None,"total":None,"has_odds":False,"passed":False,"source":None}
    if not data or data=="LIMIT" or not isinstance(data,list):
        return out
    hn=str(home).lower() if len(str(home))>3 else ""; an=str(away).lower() if len(str(away))>3 else ""
    best=None
    hcap_cands=[]; total_cands=[]; ml_cands=[]
    for item in data:
        if not isinstance(item,dict):
            continue
        for book in item.get("bookmakers",[]) or []:
            if not isinstance(book,dict):
                continue
            book_name=_s_book_name(book)
            for bet in book.get("bets",[]) or []:
                if not isinstance(bet,dict):
                    continue
                name=str(bet.get("name","")).lower()
                is_partial=any(k in name for k in ("1st quarter","first quarter","1 quarter","quarter 1","1st qtr","q1","half","1st period","first period","period 1","1st set","first set","set 1"))
                is_set_hcap=(sport=="volley" and "set" in name and "handicap" in name and not is_partial)
                is_handicap=any(k in name for k in ("handicap","spread","point spread","asian handicap")) and not is_partial
                is_total=any(k in name for k in ("over/under","total points","total goals","total","points total")) and not is_handicap and not is_partial
                is_moneyline=(sport=="basket" and not is_partial and not is_handicap and not is_total and any(k in name for k in ("home/away","match winner","winner","moneyline","to win")))
                for v in bet.get("values",[]) or []:
                    if not isinstance(v,dict):
                        continue
                    out["has_odds"]=True
                    val=str(v.get("value","")); low=val.lower()
                    if is_moneyline:
                        side=_s_side(low,hn,an)
                        odd=_s_odd(v)
                        if side and odd:
                            ml_cands.append({"side":side,"odd":odd,"book":book_name})
                        continue
                    num=_s_num_signed(val) if sport=="basket" else _s_num(val)
                    if num is None:
                        continue
                    if is_handicap:
                        side=None
                        if "away" in low:
                            side="away"
                        elif "home" in low:
                            side="home"
                        elif hn and hn in low:
                            side="home"
                        elif an and an in low:
                            side="away"
                        elif low.strip().startswith("1"):
                            side="home"
                        elif low.strip().startswith("2"):
                            side="away"
                        if side and num<0:
                            if is_set_hcap:
                                soglia=cfg.get("soglia_set",-1.5); txt=f"handicap set {num:.1f}"
                            else:
                                soglia=cfg["soglia"]; txt=f"handicap {num:.1f}"
                            passa=num<=soglia; forza=abs(num)/abs(soglia)
                            cand=(passa,forza,num,side,txt)
                            if best is None or (cand[0],cand[1])>(best[0],best[1]):
                                best=cand
                            if sport=="basket":
                                hcap_cands.append({"num":num,"side":side,"txt":txt,"odd":_s_odd(v),"book":book_name,"passa":passa})
                    elif is_total and "team" not in name and "set" not in name:
                        if "over" in low and num>cfg["total_min"]:
                            if out["total"] is None:
                                out["total"]=num
                            if sport=="basket":
                                total_cands.append({"num":num,"odd":_s_odd(v),"book":book_name})
    if sport=="basket" and hcap_cands:
        pool=[c for c in hcap_cands if _s_is_bet365(c["book"])] or hcap_cands
        with_odd=[c for c in pool if c["odd"] and 1.30<c["odd"]<2.80]
        if with_odd:
            main=min(with_odd,key=lambda c:(abs(c["odd"]-1.90),abs(c["num"])))
        else:
            # Senza quote non si puo' distinguere principale da alternativa:
            # si tiene la piu' debole (la principale e' la piu' vicina allo zero
            # tra le alternative forti) e la fonte resta dichiarata.
            main=max(pool,key=lambda c:c["num"])
        out["handicap"]=main["num"]; out["fav_side"]=main["side"]; out["hcap_txt"]=main["txt"]
        ml_fav=_s_moneyline_fav(ml_cands,main["book"])
        if ml_fav and ml_fav!=out["fav_side"]:
            out["fav_side"]=ml_fav
        out["passed"]=main["num"]<=cfg["soglia"]
        out["source"]=main["book"] or "bookmaker non nominato API"
        if total_cands:
            tpool=[c for c in total_cands if _s_is_bet365(c["book"])] or total_cands
            twith=[c for c in tpool if c["odd"] and 1.30<c["odd"]<2.80]
            if twith:
                out["total"]=min(twith,key=lambda c:(abs(c["odd"]-1.90),c["num"]))["num"]
    elif best:
        out["passed"],_,out["handicap"],out["fav_side"],out["hcap_txt"]=best
    return out

def _s_game_start(g):
    try:
        d=str(g.get("date","")).replace("Z","+00:00")
        dt=datetime.fromisoformat(d)
        if dt.tzinfo is None:
            dt=dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(ROME)
    except Exception:
        return None
def _s_odds_by_date(cfg,today):
    # Prova a prendere TUTTE le quote del giorno in poche chiamate.
    # La variante odds?date= non e' garantita per ogni sport API-Sports:
    # fallback difensivo, se la risposta non contiene partite con
    # id+bookmakers ritorna None e si passa alle chiamate singole.
    out={}
    for page in (1,2,3):
        data=api_sport(cfg,f"/odds?date={today}&timezone=Europe/Rome&page={page}")
        if data=="LIMIT":
            return "LIMIT"
        if not isinstance(data,list) or not data:
            break
        found=0
        for item in data:
            if not isinstance(item,dict):
                continue
            gid=(item.get("game",{}) or {}).get("id") or item.get("id")
            if gid is not None and item.get("bookmakers"):
                out[gid]=[item]
                found+=1
        if not found:
            break
        if len(data)<10:
            break
    return out or None

# --- BASKET H2H Q1 + TOTALE FINALE (dettatura Damiano 26/12/2026) ---
# Per ogni candidata basket handicap -10 in su: ultimi 5 testa a testa,
# totale punti 1° quarto + media, totale finale + media e differenza
# tra totale pre-match di oggi e media finale (es. media 162, oggi 182,
# differenza +20). Stessa risposta H2H per entrambi: zero chiamate extra.
# Endpoint difensivo /games/h2h?h2h=id-id, fallback /games?h2h=id-id.
# Cache per coppia per giorno, tetto duro 30 chiamate H2H/giorno. Se i
# dati non arrivano dalle API si scrive non disponibili, mai inventare.
BASKET_H2H_MAX_CALLS=30
_basket_h2h_state={"date":"","pairs":{},"calls":0}
_basket_h2h_lock=threading.Lock()
def _q1_side(scores,side):
    d=(scores or {}).get(side,{}) or {}
    if not isinstance(d,dict):
        return None
    for k in ("quarter_1","quarter1","q1","first_quarter","1st_quarter"):
        v=d.get(k)
        if v is not None:
            try:
                return float(v)
            except Exception:
                return None
    return None
def _final_side(scores,side):
    d=(scores or {}).get(side,{}) or {}
    if not isinstance(d,dict):
        return None
    v=d.get("total")
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        return None
def _bt_h2h_totals(data,exclude_id=None):
    # Ultimi 5 H2H finiti: totali Q1 e totali finali, recente per primo.
    # Le due liste sono indipendenti: se manca il Q1 ma c'e' il finale,
    # il finale si mostra lo stesso, e viceversa. Mai inventare.
    q1_rows=[]; final_rows=[]
    if not data or data=="LIMIT" or not isinstance(data,list):
        return {"q1":[],"final":[]}
    for g in data:
        if not isinstance(g,dict) or g.get("id")==exclude_id:
            continue
        sc=g.get("scores",{}) or {}
        st=str((g.get("status",{}) or {}).get("short","")).upper()
        if st in ("NS","Q1","Q2","Q3","Q4","HT","OT"):
            continue
        fh=_final_side(sc,"home"); fa=_final_side(sc,"away")
        final_present=fh is not None and fa is not None
        if st not in ("FT","AOT","") and not final_present:
            continue
        start=_s_game_start(g) or datetime.min.replace(tzinfo=timezone.utc)
        qh=_q1_side(sc,"home"); qa=_q1_side(sc,"away")
        # V76: Q1 0-0 = quarti non dati dalle API (NCAA maschile a due
        # tempi), non un quarto vero: si salta il Q1, finale resta.
        if qh is not None and qa is not None and not (qh==0 and qa==0):
            q1_rows.append((start,qh+qa))
        if final_present:
            final_rows.append((start,fh+fa))
    q1_rows.sort(key=lambda x:x[0],reverse=True)
    final_rows.sort(key=lambda x:x[0],reverse=True)
    return {"q1":[t for _,t in q1_rows[:5]],"final":[t for _,t in final_rows[:5]]}
def _basket_h2h(home_id,away_id,exclude_id=None):
    empty={"q1":[],"final":[]}
    if not home_id or not away_id:
        return empty
    today=datetime.now(ROME).strftime("%Y-%m-%d")
    key=tuple(sorted((str(home_id),str(away_id))))
    with _basket_h2h_lock:
        if _basket_h2h_state["date"]!=today:
            _basket_h2h_state.update({"date":today,"pairs":{},"calls":0})
        if key in _basket_h2h_state["pairs"]:
            return _basket_h2h_state["pairs"][key]
    cfg=SPORTS["basket"]
    totals=empty
    for path in (f"/games/h2h?h2h={home_id}-{away_id}&timezone=Europe/Rome",f"/games?h2h={home_id}-{away_id}&timezone=Europe/Rome"):
        # Prenota la chiamata in modo atomico: tetto 30 rispettato anche in parallelo.
        with _basket_h2h_lock:
            if _basket_h2h_state["calls"]>=BASKET_H2H_MAX_CALLS:
                break
            _basket_h2h_state["calls"]+=1
        data=api_sport(cfg,path)
        if data=="LIMIT":
            break
        totals=_bt_h2h_totals(data,exclude_id)
        if totals["q1"] or totals["final"]:
            break
        if isinstance(data,list) and data:
            break
    with _basket_h2h_lock:
        _basket_h2h_state["pairs"][key]=totals
    return totals
def scan_sport(sport,force=False,progress=None):
    # Ritorna (candidate, stats) oppure ("LIMIT", stats) / ("NOKEY", stats).
    cfg=SPORTS[sport]
    cache=_sport_cache[sport]
    with _sport_locks[sport]:
        today_str=datetime.now(ROME).strftime("%Y-%m-%d")
        if not force and cache["date"]==today_str and cache["ts"]:
            return cache["cand"],cache["stats"]
        if not force and cache["limit_date"]==today_str:
            return "LIMIT",cache["stats"]
        if not _sport_key(cfg):
            return "NOKEY",{}
        today=today_str
        games=api_sport(cfg,f"/games?date={today}&timezone=Europe/Rome")
        if games=="LIMIT":
            cache["limit_date"]=today_str
            return "LIMIT",{}
        now_dt=datetime.now(ROME)
        upcoming=[]
        total_today=0
        if isinstance(games,list):
            total_today=len([g for g in games if isinstance(g,dict)])
            for g in games:
                if not isinstance(g,dict):
                    continue
                st=str((g.get("status",{}) or {}).get("short","")).upper()
                start=_s_game_start(g)
                if start is None or start<=now_dt:
                    continue
                if st not in ("NS",""):
                    continue
                upcoming.append((start,g))
        upcoming.sort(key=lambda x:x[0])
        stats={"today":total_today,"upcoming":len(upcoming),"checked":0,"with_handicap":0,"no_handicap":0,"passed":0,"skipped_cap":0,"odds_calls":0,"updated":now_dt.strftime("%H:%M")}
        if progress:
            progress(f"⏳ {cfg['label']}: {len(upcoming)} partite da controllare, cerco favorita {cfg['soglia_txt']}...")
        by_date=_s_odds_by_date(cfg,today)
        if by_date=="LIMIT":
            cache["limit_date"]=today_str; cache["stats"]=stats
            return "LIMIT",stats
        prefetched={}
        if not by_date:
            eligible=[g for _,g in upcoming if g.get("id") is not None]
            jobs=eligible[:SPORT_MAX_ODDS]
            stats["skipped_cap"]=max(0,len(eligible)-len(jobs))
            stats["odds_calls"]=len(jobs)
            if jobs:
                with ThreadPoolExecutor(max_workers=SPORT_WORKERS) as ex:
                    results=list(ex.map(lambda gg: api_sport(cfg,f"/odds?game={gg.get('id')}"),jobs))
                if any(r=="LIMIT" for r in results):
                    cache["limit_date"]=today_str; cache["stats"]=stats
                    return "LIMIT",stats
                prefetched={gg.get("id"):r for gg,r in zip(jobs,results)}
        cand=[]
        for start,g in upcoming:
            gid=g.get("id")
            if gid is None:
                continue
            tm=g.get("teams",{}) or {}
            home=(tm.get("home",{}) or {}).get("name","?")
            away=(tm.get("away",{}) or {}).get("name","?")
            if by_date and gid in by_date:
                odds=by_date[gid]
            elif by_date:
                stats["checked"]+=1
                stats["no_handicap"]+=1
                continue
            else:
                if gid not in prefetched:
                    continue
                odds=prefetched[gid]
            stats["checked"]+=1
            parsed=_s_parse_odds(odds,home,away,cfg,sport)
            if sport=="basket":
                _bt_total=parsed.get("total") if parsed.get("total") is not None else _bt_extract_total(odds)
                if _bt_total is not None:
                    _lg=g.get("league",{}) or {}
                    _co=g.get("country",{}) or {}
                    _bt_register(gid,start,_co.get("name","?"),_lg.get("name","?"),home,away,_bt_total)
            if sport=="pallamano":
                _ht_total=_ht_extract_total(odds)
                if _ht_total is not None:
                    _lg=g.get("league",{}) or {}
                    _co=g.get("country",{}) or {}
                    _ht_register(gid,start,_co.get("name","?"),_lg.get("name","?"),home,away,_ht_total)
            if sport=="volley":
                _vt_total=_vt_extract_total(odds)
                if _vt_total is not None:
                    _lg=g.get("league",{}) or {}
                    _co=g.get("country",{}) or {}
                    _vt_register(gid,start,_co.get("name","?"),_lg.get("name","?"),home,away,_vt_total)
            if parsed["handicap"] is None:
                stats["no_handicap"]+=1
                continue
            stats["with_handicap"]+=1
            if not parsed["passed"]:
                continue
            stats["passed"]+=1
            lg=g.get("league",{}) or {}
            co=g.get("country",{}) or {}
            fav=home if parsed["fav_side"]=="home" else away
            cand.append({"sport":sport,"id":gid,"start":start,"country":co.get("name","?"),"league":lg.get("name","?"),"home":home,"away":away,"home_id":(tm.get("home",{}) or {}).get("id"),"away_id":(tm.get("away",{}) or {}).get("id"),"fav":fav,"handicap":parsed["handicap"],"hcap_txt":parsed["hcap_txt"],"total":(parsed["total"] if parsed["total"] is not None else (_bt_total if sport=="basket" else None)),"source":parsed.get("source"),"q1_h2h":[],"q1_avg":None,"final_h2h":[],"final_avg":None})
        cand.sort(key=lambda c:c["start"])
        if sport=="basket":
            if progress:
                progress(f"⏳ BASKET METODO: {len(cand)} partite handicap -10 in su, carico ultimi 5 testa a testa...")
            if cand:
                with ThreadPoolExecutor(max_workers=SPORT_WORKERS) as ex:
                    h2h_list=list(ex.map(lambda c: _basket_h2h(c.get("home_id"),c.get("away_id"),c.get("id")),cand))
            else:
                h2h_list=[]
            for c,h2h in zip(cand,h2h_list):
                q1=h2h.get("q1") or []
                fin=h2h.get("final") or []
                c["q1_h2h"]=q1
                c["q1_avg"]=(sum(q1)/len(q1)) if q1 else None
                c["final_h2h"]=fin
                c["final_avg"]=(sum(fin)/len(fin)) if fin else None
            stats["h2h_calls"]=_basket_h2h_state["calls"]
        cache["ts"]=time.time()
        cache["date"]=today_str
        cache["cand"]=cand
        cache["stats"]=stats
        return cand,stats

# --- TOTALE BASKET LIVE (trucco storico di Damiano) ---
# Prima della partita il bot si scrive la linea totale punti fine
# partita (es. 175.5) dalla scansione giornaliera gia' esistente.
# Report a fine primo tempo (intervallo HT o prima osservazione Q3):
# se la linea si muove di 8+ punti in giu' Damiano valuta Over basso;
# se sale di 8+ valuta Under alto. Una volta per partita, rispetta SPEGNI.
# LIMITE ONESTO: le quote totale LIVE aggiornate possono non arrivare
# dalle API. Il bot ricontrolla in modo difensivo (odds?date= in una
# chiamata, fallback odds?game= per max 2 partite a giro) con tetto
# duro di 2500 chiamate live al giorno, dentro i 7500 token basket.
# V75 (27/12, oscillazioni mai arrivate): le quote si chiedono UNA
# volta a fine primo tempo (e una in Q4), non ogni 2 minuti per
# ogni partita live: prima con 20 partite live erano ~600
# chiamate/ora e il tetto finiva in poche ore, poi silenzio.
# La proiezione da punteggio non costa chiamate: solo games live.
# Se le quote live non arrivano: proiezione da punteggio primo
# tempo x2 (dettatura 26/12, Bundesliga 120 punti HT vs 185.5),
# etichettata come proiezione, quota vera in schedina.
BASKET_TOTAL_SHIFT=8.0  # dettatura 26/12: 8 punti (non 10)
BASKET_TOTAL_LIVE_MAX_CALLS=2500  # budget basket 7500 token/giorno: scansione ~124 + live
BASKET_TOTAL_CHECK_SEC=120
_basket_total={"date":"","baseline":{},"live":{},"alerted":set(),"q3_seen":set(),"odds_checked":set(),"calls":0,"last_check":0,"live_seen":False,"last_note":"","cap_warned":False}
_basket_total_lock=threading.Lock()
def _bt_today():
    return datetime.now(ROME).strftime("%Y-%m-%d")
def _bt_reset():
    today=_bt_today()
    if _basket_total["date"]!=today:
        _basket_total.update({"date":today,"baseline":{},"live":{},"alerted":set(),"q3_seen":set(),"odds_checked":set(),"calls":0,"last_check":0,"live_seen":False,"last_note":"","cap_warned":False})
    return today
def _bt_extract_total(data):
    # Totale principale dai mercati Over/Under partita (no quarto/meta'/team):
    # mediana delle linee Over trovate, difensivo, mai inventare.
    vals=[]
    if not data or data=="LIMIT" or not isinstance(data,list):
        return None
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
                if any(k in name for k in ("quarter","half","period","team","handicap","spread")):
                    continue
                if not any(k in name for k in ("over/under","total points","total","points total")):
                    continue
                for v in bet.get("values",[]) or []:
                    if not isinstance(v,dict):
                        continue
                    val=str(v.get("value",""))
                    if "over" in val.lower():
                        num=_s_num(val)
                        if num is not None and num>80:
                            try:
                                odd=float(v.get("odd"))
                            except Exception:
                                odd=None
                            vals.append((num,odd,_s_book_name(book)))
    if not vals:
        return None
    b365=[x for x in vals if _s_is_bet365(x[2])]
    if b365:
        vals=b365
    with_odd=[x for x in vals if x[1] and 1.01<x[1]<3.0]
    if with_odd:
        # Linea principale: quota Over piu' vicina a 1.90 (le alternative
        # basse/alte hanno quote lontane e falsano lo scostamento).
        with_odd.sort(key=lambda x:(abs(x[1]-1.90),x[0]))
        return with_odd[0][0]
    nums=sorted(x[0] for x in vals)
    return nums[len(nums)//2]
def _bt_register(gid,start,country,league,home,away,total):
    if gid is None or total is None:
        return
    with _basket_total_lock:
        _bt_reset()
        if gid not in _basket_total["baseline"]:
            _basket_total["baseline"][gid]={"id":gid,"start":start,"country":country,"league":league,"home":home,"away":away,"total0":float(total)}
def _bt_live_info(g):
    # Punteggio e quarto/minuto difensivi dalla risposta games?live=all.
    st=g.get("status",{}) or {}
    short=str(st.get("short","")).upper()
    timer=st.get("timer")
    sc=g.get("scores",{}) or {}
    def _tot(side):
        d=sc.get(side,{}) or {}
        if isinstance(d,dict):
            return d.get("total")
        return None
    label_q={"Q1":"1° quarto","Q2":"2° quarto","Q3":"3° quarto","Q4":"4° quarto","OT":"supplementare","HT":"intervallo"}.get(short,short or "live")
    if timer not in (None,""):
        label_q+=f" {timer}'"
    def _q(side,n):
        d=sc.get(side,{}) or {}
        if not isinstance(d,dict):
            return None
        for k in (f"quarter_{n}",f"quarter{n}",f"q{n}",f"period_{n}"):
            v=d.get(k)
            if v is not None:
                try:
                    return float(v)
                except Exception:
                    return None
        return None
    # Punti primo tempo (Q1+Q2): a HT e' il punteggio totale, in
    # Q3/Q4 servono i parziali quarti, altrimenti non si proietta.
    ht_points=None
    q1h,q1a,q2h,q2a=_q("home",1),_q("away",1),_q("home",2),_q("away",2)
    if None not in (q1h,q1a,q2h,q2a):
        ht_points=q1h+q1a+q2h+q2a
    elif short=="HT" and _tot("home") is not None and _tot("away") is not None:
        ht_points=float(_tot("home"))+float(_tot("away"))
    return {"quarter":label_q,"score_home":_tot("home"),"score_away":_tot("away"),"status":short,"ht_points":ht_points}
def _bt_projection(entry,info):
    # Proiezione da punteggio: punti primo tempo x2 contro linea
    # iniziale pre-match. Ritorna (proiettato, scostamento) o None.
    ht=(info or {}).get("ht_points")
    if ht is None:
        return None
    projected=float(ht)*2
    return projected,projected-entry["total0"]
def _bt_fmt(entry,live=None):
    base=f"🏀 [{entry['country']} - {entry['league']}] {entry['home']} vs {entry['away']}"
    if live and live.get("total_now") is not None:
        shift=live["total_now"]-entry["total0"]
        segno="+" if shift>0 else ""
        score=""
        if live.get("score_home") is not None and live.get("score_away") is not None:
            score=f" | punteggio {live['score_home']}-{live['score_away']}"
        riga="👉 Totale sceso: valutare Over basso in schedina" if shift<0 else "👉 Totale salito: valutare Under alto in schedina"
        return (base+chr(10)+f"{live.get('quarter','live')}{score} | linea iniziale {entry['total0']:.1f} -> adesso {live['total_now']:.1f} (scostamento {segno}{shift:.1f})"+chr(10)+riga)
    if live and live.get("projected") is not None:
        shift=live["projected"]-entry["total0"]
        segno="+" if shift>0 else ""
        score=""
        if live.get("score_home") is not None and live.get("score_away") is not None:
            score=f" | punteggio {live['score_home']}-{live['score_away']}"
        riga="👉 Proiezione giu': valutare Over basso in schedina" if shift<0 else "👉 Proiezione su: valutare Under alto in schedina"
        return (base+chr(10)+f"{live.get('quarter','live')}{score} | primo tempo {live.get('ht_points',0):.0f} punti | linea iniziale {entry['total0']:.1f} -> proiezione {live['projected']:.1f} (scostamento {segno}{shift:.1f})"+chr(10)+riga)
    return base+f" - {entry['start'].strftime('%H:%M')} | linea iniziale {entry['total0']:.1f}"
def _bt_check_live():
    # Giro ogni 120s: registra totale live in Q2/HT/Q3/Q4, avvisa una
    # volta per direzione da fine primo tempo (HT in poi) se shift>=8.
    # Quote per partita in parallelo (niente odds?date pagina 1 che
    # perdeva le partite oltre la prima pagina / fallback max 2).
    cfg=SPORTS["basket"]
    with _basket_total_lock:
        _bt_reset()
        baseline=dict(_basket_total["baseline"])
    if not baseline:
        scan_sport("basket")
        with _basket_total_lock:
            baseline=dict(_basket_total["baseline"])
    if not baseline:
        with _basket_total_lock:
            _basket_total["last_note"]="nessuna linea totale pre-match registrata oggi dalle API"
        return 0
    now_dt=datetime.now(ROME)
    in_window={gid:e for gid,e in baseline.items() if e["start"]-timedelta(minutes=10)<=now_dt<=e["start"]+timedelta(minutes=210)}
    if not in_window:
        return 0
    with _basket_total_lock:
        if _basket_total["calls"]>=BASKET_TOTAL_LIVE_MAX_CALLS:
            _basket_total["last_note"]=f"tetto {BASKET_TOTAL_LIVE_MAX_CALLS} chiamate live/giorno raggiunto"
            warn=not _basket_total["cap_warned"]
            _basket_total["cap_warned"]=True
        else:
            warn=False
    if _basket_total["calls"]>=BASKET_TOTAL_LIVE_MAX_CALLS:
        if warn:
            tg("⚠️ TOTALE BASKET: tetto chiamate live di oggi raggiunto, gli avvisi oscillazione si fermano fino a domani. Non e' un giorno tranquillo: e' il bot senza chiamate.")
        return 0
    with _basket_total_lock:
        _basket_total["calls"]+=1
        _basket_total["last_check"]=time.time()
    live_games=api_sport(cfg,"/games?live=all")
    if live_games=="LIMIT":
        with _basket_total_lock:
            _basket_total["last_note"]="limite token API raggiunto (games live)"
        return 0
    info_by_id={}
    live_no_baseline=0
    if isinstance(live_games,list):
        for g in live_games:
            if not isinstance(g,dict):
                continue
            info=_bt_live_info(g)
            if info.get("status") not in ("Q2","HT","Q3","Q4"):
                continue
            if g.get("id") in in_window:
                info_by_id[g["id"]]=info
            else:
                live_no_baseline+=1
    if not info_by_id:
        with _basket_total_lock:
            _basket_total["last_note"]=f"nessuna partita registrata in Q2/HT/Q3/Q4 adesso ({live_no_baseline} live senza linea iniziale registrata)"
        return 0
    # Quote UNA volta per partita a fine primo tempo (HT/Q3) e una
    # in Q4: la proiezione da punteggio gira gratis ogni giro.
    with _basket_total_lock:
        gids=[]
        for gid in sorted(info_by_id,key=lambda g:in_window[g]["start"]):
            st=info_by_id[gid].get("status")
            if st not in ("HT","Q3","Q4"):
                continue
            phase="Q4" if st=="Q4" else "HT"
            if (gid,phase) in _basket_total["odds_checked"]:
                continue
            _basket_total["odds_checked"].add((gid,phase))
            gids.append(gid)
    with _basket_total_lock:
        room=max(0,BASKET_TOTAL_LIVE_MAX_CALLS-_basket_total["calls"])
        gids=gids[:room]
        _basket_total["calls"]+=len(gids)
    if not gids:
        with _basket_total_lock:
            _basket_total["last_note"]=f"ultimo giro {now_dt.strftime('%H:%M:%S')}: {len(info_by_id)} partite registrate live, nessuna nuova a fine primo tempo da controllare ({live_no_baseline} live senza linea iniziale)"
        return 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        odds_list=list(ex.map(lambda gid: api_sport(cfg,f"/odds?game={gid}"),gids))
    totals={}
    limit=False
    for gid,odds in zip(gids,odds_list):
        if odds=="LIMIT":
            limit=True
            continue
        t=_bt_extract_total(odds)
        if t is not None:
            totals[gid]=float(t)
    sent=0
    with _basket_total_lock:
        for gid,t in totals.items():
            if abs(t-in_window[gid]["total0"])>=0.5:
                _basket_total["live_seen"]=True
        if limit:
            _basket_total["last_note"]="limite token API raggiunto sulle quote basket"
        elif totals and not _basket_total["live_seen"]:
            _basket_total["last_note"]="API rimanda linea pre-match invariata: totale live non aggiornato"
        elif not totals:
            _basket_total["last_note"]=f"quote totale live non arrivate per {len(gids)} partite in Q2/HT/Q3/Q4"
        else:
            _basket_total["last_note"]=f"ultimo giro {now_dt.strftime('%H:%M:%S')}: {len(totals)}/{len(gids)} totali live letti, {live_no_baseline} live senza linea iniziale"
    for gid,t in totals.items():
        entry=in_window[gid]
        info=info_by_id[gid]
        live=dict(info)
        live["total_now"]=t
        live["updated"]=now_dt.strftime("%H:%M:%S")
        with _basket_total_lock:
            _basket_total["live"][gid]=live
        shift=t-entry["total0"]
        # Avviso solo da fine primo tempo in poi; Q2 solo registrazione.
        if info.get("status") not in ("HT","Q3","Q4"):
            continue
        if abs(shift)<BASKET_TOTAL_SHIFT:
            continue
        direction="giu" if shift<0 else "su"
        key=(_bt_today(),gid,direction)  # una volta per direzione
        with _basket_total_lock:
            if key in _basket_total["alerted"]:
                continue
            _basket_total["alerted"].add(key)
        freccia="⬇️" if shift<0 else "⬆️"
        tg(f"{freccia} REPORT TOTALE BASKET LIVE {direction.upper()} {abs(shift):.1f} punti"+chr(10)+_bt_fmt(entry,live)+chr(10)+"Filtro Damiano: totale mosso di 8+ punti dal pre-match, valuta al contrario. Il bot non punta: vai tu in schedina.")
        sent+=1
    # Proiezione da punteggio (26/12 Bundesliga: primo tempo 120 punti,
    # partenza 185.5, totale live API mai arrivato): se il totale live
    # API manca o resta fermo sulla linea pre-match, proietta primo
    # tempo x2 e avvisa al contrario con shift>=8, una volta/direzione.
    for gid in gids:
        entry=in_window[gid]
        info=info_by_id[gid]
        if info.get("status") not in ("HT","Q3","Q4"):
            continue
        odds_t=totals.get(gid)
        if odds_t is not None and abs(odds_t-entry["total0"])>=0.5:
            continue  # totale live API arrivato: vale l'avviso quote sopra
        proj=_bt_projection(entry,info)
        if proj is None:
            continue
        projected,shift=proj
        live=dict(info)
        live["projected"]=projected
        live["updated"]=now_dt.strftime("%H:%M:%S")
        with _basket_total_lock:
            prev=_basket_total["live"].get(gid,{})
            if prev.get("total_now") is not None:
                live["total_now"]=prev["total_now"]
            _basket_total["live"][gid]=live
        if abs(shift)<BASKET_TOTAL_SHIFT:
            continue
        direction="giu" if shift<0 else "su"
        key=("proj",_bt_today(),gid,direction)
        with _basket_total_lock:
            if key in _basket_total["alerted"]:
                continue
            _basket_total["alerted"].add(key)
        freccia="⬇️" if shift<0 else "⬆️"
        tg(f"{freccia} REPORT BASKET PROIEZIONE {direction.upper()} {abs(shift):.1f} punti"+chr(10)+_bt_fmt(entry,live)+chr(10)+"⚠️ Proiezione da punteggio (primo tempo x2), totale live API non arrivato: quota vera da vedere in schedina. Filtro Damiano: valuta al contrario, c'e' sempre un limite. Il bot non punta.")
        sent+=1
    return sent
def run_basket_total(cid=None):
    try:
        scan_sport("basket")
        try:
            _bt_check_live()  # diagnostica fresca al pulsante
        except Exception:
            pass
        with _basket_total_lock:
            _bt_reset()
            baseline=dict(_basket_total["baseline"])
            live=dict(_basket_total["live"])
            calls=_basket_total["calls"]
            live_seen=_basket_total["live_seen"]
            note=_basket_total["last_note"]
        if not baseline:
            tg("🏀 TOTALE BASKET: nessuna linea totale pre-match registrata oggi dalle API (quote totale non arrivate nella scansione giornaliera). Senza linea iniziale il filtro 8 punti non puo' partire.",cid,True)
            return
        entries=sorted(baseline.values(),key=lambda e:e["start"])
        out=f"🏀 TOTALE BASKET - controllo ogni 2 min Q2/HT/Q3, avviso 8+ punti da fine primo tempo | {len(entries)} linee iniziali registrate oggi"+chr(10)+chr(10)
        recent=[]
        for e in entries:
            lv=live.get(e["id"])
            if lv and lv.get("total_now") is not None and abs(lv["total_now"]-e["total0"])>=0.5:
                recent.append((abs(lv["total_now"]-e["total0"]),e,lv))
            elif lv and lv.get("projected") is not None:
                recent.append((abs(lv["projected"]-e["total0"]),e,lv))
        recent.sort(key=lambda x:-x[0])
        if recent:
            out+="Ultimi totali live/proiezioni da punteggio (scostamento dal pre-match):"+chr(10)
            for _,e,lv in recent[:12]:
                out+=_bt_fmt(e,lv)+chr(10)+f"aggiornato {lv.get('updated','?')}"+chr(10)+chr(10)
        else:
            out+="Nessun totale live letto finora. Prossime linee registrate:"+chr(10)
            now_dt=datetime.now(ROME)
            nxt=[e for e in entries if e["start"]>=now_dt-timedelta(minutes=210)][:8]
            for e in nxt:
                out+=_bt_fmt(e)+chr(10)
        out+=chr(10)+f"Controlli live API oggi: {calls}/{BASKET_TOTAL_LIVE_MAX_CALLS} chiamate (budget basket 7500 token/giorno)."
        if note:
            out+=chr(10)+f"Diagnostica: {note}"
        if not live_seen:
            out+=chr(10)+"⚠️ Quote totale live non ancora arrivate dalle API: se restano ferme sulla linea pre-match, il bot lo dice e non inventa scostamenti."
        tg(out,cid,True)
    except Exception as e:
        tg(f"Errore TOTALE BASKET: {e}",cid,True)
def basket_total_loop():
    while True:
        try:
            if not is_paused:
                _bt_check_live()
            time.sleep(BASKET_TOTAL_CHECK_SEC)
        except Exception as e:
            print(e)
            time.sleep(BASKET_TOTAL_CHECK_SEC)
# --- TOTALE PALLAMANO A FINE PRIMO TEMPO (dettatura Damiano 19/12/2026) ---
# Come il messaggio "preparati" pre-match: il bot si scrive il totale
# iniziale (es. 60.5) dalla scansione giornaliera gia' esistente, per
# TUTTE le partite di pallamano di oggi con totale nelle API.
# L'handicap NON c'entra: conta solo l'oscillazione enorme del totale.
# A fine primo tempo (intervallo) il bot manda un messaggio con il
# totale di partenza e quello live adesso: calato (es. 60 -> 52, primo
# tempo lento, nel secondo spingono: valutare Over basso) oppure salito
# (es. 60 -> 68, primo tempo a razzo, nel secondo si calmano: valutare
# Under alto). Avviso solo se l'oscillazione e' almeno 7 gol, una volta
# per partita, rispetta SPEGNI/pausa.
# LIMITE ONESTO: le API pallamano gratuite danno quote pre-match; le
# quote totale LIVE aggiornate possono non arrivare. Il bot ricontrolla
# in modo difensivo (odds?date= in una chiamata, fallback odds?game=
# per max 2 partite a giro) con tetto duro di 40 chiamate live al
# giorno per non bruciare i 100 token gratis. Se le quote live non
# arrivano, pulsante e stato lo dicono chiaro, senza inventare linee.
HANDBALL_TOTAL_SHIFT=7.0
HANDBALL_TOTAL_LIVE_MAX_CALLS=40
HANDBALL_TOTAL_CHECK_SEC=180
_handball_total={"date":"","baseline":{},"live":{},"alerted":set(),"calls":0,"last_check":0,"live_seen":False,"last_note":""}
_handball_total_lock=threading.Lock()
def _ht_today():
    return datetime.now(ROME).strftime("%Y-%m-%d")
def _ht_reset():
    today=_ht_today()
    if _handball_total["date"]!=today:
        _handball_total.update({"date":today,"baseline":{},"live":{},"alerted":set(),"calls":0,"last_check":0,"live_seen":False,"last_note":""})
    return today
def _ht_extract_total(data):
    # Totale principale dai mercati Over/Under partita (no tempo/team):
    # mediana delle linee Over trovate sopra 25, difensivo, mai inventare.
    vals=[]
    if not data or data=="LIMIT" or not isinstance(data,list):
        return None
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
                if any(k in name for k in ("quarter","half","period","team","handicap","spread")):
                    continue
                if not any(k in name for k in ("over/under","total goals","total","goals total")):
                    continue
                for v in bet.get("values",[]) or []:
                    if not isinstance(v,dict):
                        continue
                    val=str(v.get("value",""))
                    if "over" in val.lower():
                        num=_s_num(val)
                        if num is not None and num>25:
                            vals.append(num)
    if not vals:
        return None
    vals.sort()
    return vals[len(vals)//2]
def _ht_register(gid,start,country,league,home,away,total):
    if gid is None or total is None:
        return
    with _handball_total_lock:
        _ht_reset()
        if gid not in _handball_total["baseline"]:
            _handball_total["baseline"][gid]={"id":gid,"start":start,"country":country,"league":league,"home":home,"away":away,"total0":float(total)}
def _ht_live_info(g):
    # Punteggio, tempo e minuto difensivi dalla risposta games?live=all.
    st=g.get("status",{}) or {}
    short=str(st.get("short","")).upper()
    timer=st.get("timer")
    sc=g.get("scores",{}) or {}
    def _tot(side):
        d=sc.get(side,{}) or {}
        if isinstance(d,dict):
            return d.get("total")
        return None
    label={"HT":"fine primo tempo","1H":"1° tempo","2H":"2° tempo","FT":"finita","ET":"supplementare"}.get(short,short or "live")
    if timer not in (None,""):
        label+=f" {timer}'"
    return {"period":label,"score_home":_tot("home"),"score_away":_tot("away"),"status":short}
def _ht_fmt(entry,live=None):
    base=f"🤾 [{entry['country']} - {entry['league']}] {entry['home']} vs {entry['away']}"
    if live and live.get("total_now") is not None:
        shift=live["total_now"]-entry["total0"]
        segno="+" if shift>0 else ""
        score=""
        if live.get("score_home") is not None and live.get("score_away") is not None:
            score=f" | punteggio {live['score_home']}-{live['score_away']}"
        riga="👉 Totale calato: valutare Over basso in schedina, nel secondo tempo spingono" if shift<0 else "👉 Totale salito: valutare Under alto in schedina, nel secondo tempo si calmano"
        return (base+chr(10)+f"{live.get('period','live')}{score} | totale iniziale {entry['total0']:.1f} -> adesso {live['total_now']:.1f} (oscillazione {segno}{shift:.1f})"+chr(10)+riga)
    return base+f" - {entry['start'].strftime('%H:%M')} | totale iniziale {entry['total0']:.1f}"
def _ht_check_live():
    # Un giro di controllo: avviso solo a fine primo tempo (intervallo)
    # e solo con oscillazione enorme, almeno 7 gol su o giu'.
    cfg=SPORTS["pallamano"]
    with _handball_total_lock:
        _ht_reset()
        baseline=dict(_handball_total["baseline"])
    if not baseline:
        scan_sport("pallamano")
        with _handball_total_lock:
            baseline=dict(_handball_total["baseline"])
    if not baseline:
        with _handball_total_lock:
            _handball_total["last_note"]="nessuna linea totale pre-match registrata oggi dalle API"
        return 0
    now_dt=datetime.now(ROME)
    in_window={gid:e for gid,e in baseline.items() if e["start"]+timedelta(minutes=20)<=now_dt<=e["start"]+timedelta(minutes=100)}
    if not in_window:
        return 0
    with _handball_total_lock:
        if _handball_total["calls"]>=HANDBALL_TOTAL_LIVE_MAX_CALLS:
            _handball_total["last_note"]=f"tetto {HANDBALL_TOTAL_LIVE_MAX_CALLS} chiamate live/giorno raggiunto, stop controlli fino a domani"
            return 0
        _handball_total["calls"]+=1
        _handball_total["last_check"]=time.time()
    live_games=api_sport(cfg,"/games?live=all")
    info_by_id={}
    if isinstance(live_games,list):
        for g in live_games:
            if isinstance(g,dict) and g.get("id") in in_window:
                info_by_id[g["id"]]=_ht_live_info(g)
    # Solo partite a fine primo tempo (intervallo). Se lo stato non
    # arriva dalle API, niente avviso: mai inventare il momento.
    ht_games={gid:info for gid,info in info_by_id.items() if info.get("status")=="HT"}
    if not ht_games:
        return 0
    totals={}
    with _handball_total_lock:
        can_call=_handball_total["calls"]<HANDBALL_TOTAL_LIVE_MAX_CALLS
        if can_call:
            _handball_total["calls"]+=1
    if can_call:
        data=api_sport(cfg,f"/odds?date={_ht_today()}&timezone=Europe/Rome&page=1")
        if isinstance(data,list):
            for item in data:
                if not isinstance(item,dict):
                    continue
                gid=(item.get("game",{}) or {}).get("id") or item.get("id")
                if gid in ht_games and item.get("bookmakers"):
                    t=_ht_extract_total([item])
                    if t is not None:
                        totals[gid]=t
    if not totals:
        for gid in list(ht_games)[:2]:
            with _handball_total_lock:
                if _handball_total["calls"]>=HANDBALL_TOTAL_LIVE_MAX_CALLS:
                    break
                _handball_total["calls"]+=1
            odds=api_sport(cfg,f"/odds?game={gid}")
            if odds=="LIMIT":
                with _handball_total_lock:
                    _handball_total["last_note"]="limite token API raggiunto sulle quote pallamano"
                break
            t=_ht_extract_total(odds)
            if t is not None:
                totals[gid]=t
            time.sleep(0.15)
    sent=0
    with _handball_total_lock:
        for gid,t in totals.items():
            if abs(t-in_window[gid]["total0"])>=0.5:
                _handball_total["live_seen"]=True
        if totals and not _handball_total["live_seen"]:
            _handball_total["last_note"]="le API rimandano la linea pre-match invariata: quote totale live non arrivano (finora)"
        elif not totals:
            _handball_total["last_note"]="quote totale live non arrivate dalle API a fine primo tempo"
    for gid,t in totals.items():
        entry=in_window[gid]
        info=ht_games.get(gid,{"period":"fine primo tempo","score_home":None,"score_away":None})
        live=dict(info)
        live["total_now"]=float(t)
        live["updated"]=now_dt.strftime("%H:%M")
        with _handball_total_lock:
            _handball_total["live"][gid]=live
        shift=float(t)-entry["total0"]
        if abs(shift)<HANDBALL_TOTAL_SHIFT:
            continue
        direction="giu" if shift<0 else "su"
        key=(_ht_today(),gid,direction)
        with _handball_total_lock:
            if key in _handball_total["alerted"]:
                continue
            _handball_total["alerted"].add(key)
        freccia="⬇️" if shift<0 else "⬆️"
        tg(f"{freccia} TOTALE PALLAMANO FINE PRIMO TEMPO {direction.upper()} {abs(shift):.1f} gol"+chr(10)+_ht_fmt(entry,live)+chr(10)+"Oscillazione enorme dall'inizio, gioca in contrario nel secondo tempo. Il bot non punta: vai tu in schedina, quota vera da vedere li'.")
        sent+=1
    return sent
def run_handball_total(cid=None):
    try:
        scan_sport("pallamano")
        with _handball_total_lock:
            _ht_reset()
            baseline=dict(_handball_total["baseline"])
            live=dict(_handball_total["live"])
            calls=_handball_total["calls"]
            live_seen=_handball_total["live_seen"]
            note=_handball_total["last_note"]
        if not baseline:
            tg("🤾 TOTALE PALLAMANO: nessuna linea totale pre-match registrata oggi dalle API (quote totale non arrivate nella scansione giornaliera). Senza totale iniziale il controllo fine primo tempo non puo' partire.",cid,True)
            return
        entries=sorted(baseline.values(),key=lambda e:e["start"])
        out=f"🤾 TOTALE PALLAMANO - controllo fine primo tempo, oscillazione 7+ gol su/giu' | {len(entries)} totali iniziali registrati oggi"+chr(10)+chr(10)
        shown=0
        for e in entries:
            lv=live.get(e["id"])
            if lv and lv.get("total_now") is not None and abs(lv["total_now"]-e["total0"])>=1:
                out+=_ht_fmt(e,lv)+chr(10)+chr(10)
                shown+=1
        if not shown:
            out+="Nessuna oscillazione live da mostrare adesso. Prossimi totali registrati:"+chr(10)
            now_dt=datetime.now(ROME)
            nxt=[e for e in entries if e["start"]>=now_dt-timedelta(minutes=100)][:8]
            for e in nxt:
                out+=_ht_fmt(e)+chr(10)
        out+=chr(10)+f"Controlli live API oggi: {calls}/{HANDBALL_TOTAL_LIVE_MAX_CALLS} chiamate (tetto per i 100 token gratis)."
        if not live_seen:
            out+=chr(10)+"⚠️ Quote totale live non ancora arrivate dalle API: se restano ferme sul totale pre-match, il bot lo dice e non inventa oscillazioni."
            if note:
                out+=chr(10)+f"({note})"
        tg(out,cid,True)
    except Exception as e:
        tg(f"Errore TOTALE PALLAMANO: {e}",cid,True)
def handball_total_loop():
    while True:
        try:
            if not is_paused:
                _ht_check_live()
            time.sleep(HANDBALL_TOTAL_CHECK_SEC)
        except Exception as e:
            print(e)
            time.sleep(HANDBALL_TOTAL_CHECK_SEC)
# --- TOTALE VOLLEY A FINE SECONDO SET (dettatura Damiano 19/12/2026) ---
# Stessa cosa della pallamano, applicata alla pallavolo su dettatura
# di Damiano: il bot si scrive il totale punti iniziale (es. 185.5)
# dalla scansione giornaliera gia' esistente, per TUTTE le partite di
# volley di oggi con totale nelle API. L'handicap NON c'entra: conta
# solo l'oscillazione enorme del totale.
# A fine secondo set (2 set chiusi) il bot manda un messaggio con il
# totale di partenza e quello live adesso: calato (es. 185 -> 165,
# primi set corti e netti, partita che si allunga: valutare Over
# basso) oppure salito (es. 185 -> 205, primi set lunghi ai vantaggi,
# poi si chiude netta: valutare Under alto). Avviso solo se
# l'oscillazione e' almeno 15 punti, una volta per partita, rispetta
# SPEGNI/pausa.
# LIMITE ONESTO: le API volley gratuite danno quote pre-match; le
# quote totale LIVE aggiornate possono non arrivare. Il bot ricontrolla
# in modo difensivo (odds?date= in una chiamata, fallback odds?game=
# per max 2 partite a giro) con tetto duro di 40 chiamate live al
# giorno per non bruciare i 100 token gratis. Se le quote live non
# arrivano, pulsante e stato lo dicono chiaro, senza inventare linee.
VOLLEY_TOTAL_SHIFT=15.0
VOLLEY_TOTAL_LIVE_MAX_CALLS=40
VOLLEY_TOTAL_CHECK_SEC=180
_volley_total={"date":"","baseline":{},"live":{},"alerted":set(),"calls":0,"last_check":0,"live_seen":False,"last_note":""}
_volley_total_lock=threading.Lock()
def _vt_today():
    return datetime.now(ROME).strftime("%Y-%m-%d")
def _vt_reset():
    today=_vt_today()
    if _volley_total["date"]!=today:
        _volley_total.update({"date":today,"baseline":{},"live":{},"alerted":set(),"calls":0,"last_check":0,"live_seen":False,"last_note":""})
    return today
def _vt_extract_total(data):
    # Totale punti partita dai mercati Over/Under (no set singolo/team):
    # mediana delle linee Over trovate sopra 100, difensivo, mai inventare.
    vals=[]
    if not data or data=="LIMIT" or not isinstance(data,list):
        return None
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
                if any(k in name for k in ("quarter","half","period","team","handicap","spread")):
                    continue
                if "set" in name and "total" not in name:
                    continue
                if not any(k in name for k in ("over/under","total points","total","points total")):
                    continue
                for v in bet.get("values",[]) or []:
                    if not isinstance(v,dict):
                        continue
                    val=str(v.get("value",""))
                    if "over" in val.lower():
                        num=_s_num(val)
                        if num is not None and num>100:
                            vals.append(num)
    if not vals:
        return None
    vals.sort()
    return vals[len(vals)//2]
def _vt_register(gid,start,country,league,home,away,total):
    if gid is None or total is None:
        return
    with _volley_total_lock:
        _vt_reset()
        if gid not in _volley_total["baseline"]:
            _volley_total["baseline"][gid]={"id":gid,"start":start,"country":country,"league":league,"home":home,"away":away,"total0":float(total)}
def _vt_live_info(g):
    # Set vinti e parziali difensivi dalla risposta games?live=all.
    st=g.get("status",{}) or {}
    short=str(st.get("short","")).upper()
    sc=g.get("scores",{}) or {}
    def _side(side):
        d=sc.get(side,{}) or {}
        return d if isinstance(d,dict) else {}
    home_d,away_d=_side("home"),_side("away")
    sets_home=home_d.get("total")
    sets_away=away_d.get("total")
    # Set chiusi: conta i parziali con punti registrati (set_1, set_2...).
    closed=0
    partials=[]
    for i in range(1,6):
        ph=home_d.get(f"set_{i}")
        pa=away_d.get(f"set_{i}")
        if ph is not None and pa is not None:
            partials.append(f"{ph}-{pa}")
            if max(ph,pa)>=25 and abs(ph-pa)>=2:
                closed+=1
            elif i==5 and max(ph,pa)>=15 and abs(ph-pa)>=2:
                closed+=1
    label=f"fine {closed}° set" if closed else (short or "live")
    return {"period":label,"sets_home":sets_home,"sets_away":sets_away,"closed_sets":closed,"partials":partials,"status":short}
def _vt_fmt(entry,live=None):
    base=f"🏐 [{entry['country']} - {entry['league']}] {entry['home']} vs {entry['away']}"
    if live and live.get("total_now") is not None:
        shift=live["total_now"]-entry["total0"]
        segno="+" if shift>0 else ""
        score=""
        if live.get("sets_home") is not None and live.get("sets_away") is not None:
            score=f" | set {live['sets_home']}-{live['sets_away']}"
        if live.get("partials"):
            score+=" ("+", ".join(live["partials"])+")"
        riga="👉 Totale calato: valutare Over basso in schedina, la partita si allunga" if shift<0 else "👉 Totale salito: valutare Under alto in schedina, poi si chiude netta"
        return (base+chr(10)+f"{live.get('period','live')}{score} | totale iniziale {entry['total0']:.1f} -> adesso {live['total_now']:.1f} (oscillazione {segno}{shift:.1f})"+chr(10)+riga)
    return base+f" - {entry['start'].strftime('%H:%M')} | totale iniziale {entry['total0']:.1f}"
def _vt_check_live():
    # Un giro di controllo: avviso solo a fine secondo set (2 set
    # chiusi) e solo con oscillazione enorme, almeno 15 punti su/giu'.
    cfg=SPORTS["volley"]
    with _volley_total_lock:
        _vt_reset()
        baseline=dict(_volley_total["baseline"])
    if not baseline:
        scan_sport("volley")
        with _volley_total_lock:
            baseline=dict(_volley_total["baseline"])
    if not baseline:
        with _volley_total_lock:
            _volley_total["last_note"]="nessuna linea totale pre-match registrata oggi dalle API"
        return 0
    now_dt=datetime.now(ROME)
    in_window={gid:e for gid,e in baseline.items() if e["start"]+timedelta(minutes=25)<=now_dt<=e["start"]+timedelta(minutes=150)}
    if not in_window:
        return 0
    with _volley_total_lock:
        if _volley_total["calls"]>=VOLLEY_TOTAL_LIVE_MAX_CALLS:
            _volley_total["last_note"]=f"tetto {VOLLEY_TOTAL_LIVE_MAX_CALLS} chiamate live/giorno raggiunto, stop controlli fino a domani"
            return 0
        _volley_total["calls"]+=1
        _volley_total["last_check"]=time.time()
    live_games=api_sport(cfg,"/games?live=all")
    info_by_id={}
    if isinstance(live_games,list):
        for g in live_games:
            if isinstance(g,dict) and g.get("id") in in_window:
                info_by_id[g["id"]]=_vt_live_info(g)
    # Solo partite con esattamente 2 set chiusi. Se i parziali non
    # arrivano dalle API, niente avviso: mai inventare il momento.
    two_sets={gid:info for gid,info in info_by_id.items() if info.get("closed_sets")==2}
    if not two_sets:
        return 0
    totals={}
    with _volley_total_lock:
        can_call=_volley_total["calls"]<VOLLEY_TOTAL_LIVE_MAX_CALLS
        if can_call:
            _volley_total["calls"]+=1
    if can_call:
        data=api_sport(cfg,f"/odds?date={_vt_today()}&timezone=Europe/Rome&page=1")
        if isinstance(data,list):
            for item in data:
                if not isinstance(item,dict):
                    continue
                gid=(item.get("game",{}) or {}).get("id") or item.get("id")
                if gid in two_sets and item.get("bookmakers"):
                    t=_vt_extract_total([item])
                    if t is not None:
                        totals[gid]=t
    if not totals:
        for gid in list(two_sets)[:2]:
            with _volley_total_lock:
                if _volley_total["calls"]>=VOLLEY_TOTAL_LIVE_MAX_CALLS:
                    break
                _volley_total["calls"]+=1
            odds=api_sport(cfg,f"/odds?game={gid}")
            if odds=="LIMIT":
                with _volley_total_lock:
                    _volley_total["last_note"]="limite token API raggiunto sulle quote volley"
                break
            t=_vt_extract_total(odds)
            if t is not None:
                totals[gid]=t
            time.sleep(0.15)
    sent=0
    with _volley_total_lock:
        for gid,t in totals.items():
            if abs(t-in_window[gid]["total0"])>=0.5:
                _volley_total["live_seen"]=True
        if totals and not _volley_total["live_seen"]:
            _volley_total["last_note"]="le API rimandano la linea pre-match invariata: quote totale live non arrivano (finora)"
        elif not totals:
            _volley_total["last_note"]="quote totale live non arrivate dalle API a fine secondo set"
    for gid,t in totals.items():
        entry=in_window[gid]
        info=two_sets.get(gid,{"period":"fine 2° set","sets_home":None,"sets_away":None,"partials":[]})
        live=dict(info)
        live["total_now"]=float(t)
        live["updated"]=now_dt.strftime("%H:%M")
        with _volley_total_lock:
            _volley_total["live"][gid]=live
        shift=float(t)-entry["total0"]
        if abs(shift)<VOLLEY_TOTAL_SHIFT:
            continue
        direction="giu" if shift<0 else "su"
        key=(_vt_today(),gid,direction)
        with _volley_total_lock:
            if key in _volley_total["alerted"]:
                continue
            _volley_total["alerted"].add(key)
        freccia="⬇️" if shift<0 else "⬆️"
        tg(f"{freccia} TOTALE VOLLEY FINE SECONDO SET {direction.upper()} {abs(shift):.1f} punti"+chr(10)+_vt_fmt(entry,live)+chr(10)+"Oscillazione enorme dall'inizio, gioca in contrario. Il bot non punta: vai tu in schedina, quota vera da vedere li'.")
        sent+=1
    return sent
def run_volley_total(cid=None):
    try:
        scan_sport("volley")
        with _volley_total_lock:
            _vt_reset()
            baseline=dict(_volley_total["baseline"])
            live=dict(_volley_total["live"])
            calls=_volley_total["calls"]
            live_seen=_volley_total["live_seen"]
            note=_volley_total["last_note"]
        if not baseline:
            tg("🏐 TOTALE VOLLEY: nessuna linea totale pre-match registrata oggi dalle API (quote totale non arrivate nella scansione giornaliera). Senza totale iniziale il controllo fine secondo set non puo' partire.",cid,True)
            return
        entries=sorted(baseline.values(),key=lambda e:e["start"])
        out=f"🏐 TOTALE VOLLEY - controllo fine secondo set, oscillazione 15+ punti su/giu' | {len(entries)} totali iniziali registrati oggi"+chr(10)+chr(10)
        shown=0
        for e in entries:
            lv=live.get(e["id"])
            if lv and lv.get("total_now") is not None and abs(lv["total_now"]-e["total0"])>=1:
                out+=_vt_fmt(e,lv)+chr(10)+chr(10)
                shown+=1
        if not shown:
            out+="Nessuna oscillazione live da mostrare adesso. Prossimi totali registrati:"+chr(10)
            now_dt=datetime.now(ROME)
            nxt=[e for e in entries if e["start"]>=now_dt-timedelta(minutes=150)][:8]
            for e in nxt:
                out+=_vt_fmt(e)+chr(10)
        out+=chr(10)+f"Controlli live API oggi: {calls}/{VOLLEY_TOTAL_LIVE_MAX_CALLS} chiamate (tetto per i 100 token gratis)."
        if not live_seen:
            out+=chr(10)+"⚠️ Quote totale live non ancora arrivate dalle API: se restano ferme sul totale pre-match, il bot lo dice e non inventa oscillazioni."
            if note:
                out+=chr(10)+f"({note})"
        tg(out,cid,True)
    except Exception as e:
        tg(f"Errore TOTALE VOLLEY: {e}",cid,True)
def volley_total_loop():
    while True:
        try:
            if not is_paused:
                _vt_check_live()
            time.sleep(VOLLEY_TOTAL_CHECK_SEC)
        except Exception as e:
            print(e)
            time.sleep(VOLLEY_TOTAL_CHECK_SEC)
def fmt_sport(c):
    cfg=SPORTS[c["sport"]]
    ora=c["start"].strftime("%H:%M")
    tot=f" | Totale {c['total']:.1f}" if c["total"] is not None else ""
    if c["sport"]=="basket" and c.get("source"):
        tot+=f" | Fonte {c['source']}"
    out=(f"{cfg['emoji']} [{c['country']} - {c['league']}] {c['home']} vs {c['away']} - {ora}"+chr(10)+
            f"Favorita {c['fav']} {c['hcap_txt']}{tot}")
    if c["sport"]=="basket":
        def _lista(vals):
            return ", ".join(f"{t:.0f}" if float(t).is_integer() else f"{t:.1f}" for t in vals)
        q1=c.get("q1_h2h") or []
        if q1:
            out+=chr(10)+f"Q1 ultimi {len(q1)} testa a testa: {_lista(q1)} | media Q1 {c['q1_avg']:.1f}"
        else:
            out+=chr(10)+"Q1 testa a testa non disponibili API"
        fin=c.get("final_h2h") or []
        if fin:
            riga=f"Totale ultimi {len(fin)} testa a testa: {_lista(fin)} | media totale {c['final_avg']:.1f}"
            if c.get("total") is not None:
                diff=c["total"]-c["final_avg"]
                segno="+" if diff>0 else ""
                riga+=f" | totale oggi {c['total']:.1f} | differenza {segno}{diff:.1f}"
            else:
                riga+=" | totale oggi non disponibile"
            out+=chr(10)+riga
        else:
            out+=chr(10)+"Totale testa a testa non disponibili API"
    if c["sport"]=="hockey":
        # Damiano gioca l'hockey come il calcio: Over gol a linea bassa,
        # non solo handicap. Il totale API e' la linea principale: in
        # schedina si cerca quella bassa, 1-2 gol sotto, a quota ~1.20.
        # La quota bassa la vede lui in schedina, qui non si inventa.
        if c["total"] is not None:
            bassa=max(0.5,c["total"]-1.0)
            out+=chr(10)+f"👉 Over gol: totale API {c['total']:.1f}, in schedina cerca linea bassa Over {bassa:.1f} (o piu' bassa) a quota circa 1.20"
        else:
            out+=chr(10)+"👉 Over gol: totale non nelle API, in schedina guarda l'Over totale gol a linea bassa a quota circa 1.20"
    return out
def _tg_chunks(blocks,cid=None,keys=False,limit=3500):
    # Telegram tronca/rifiuta messaggi lunghissimi: lista a pezzi.
    chunks=[]; cur=""
    for b in blocks:
        if cur and len(cur)+2+len(b)>limit:
            chunks.append(cur); cur=b
        else:
            cur=(cur+chr(10)+chr(10)+b) if cur else b
    if cur:
        chunks.append(cur)
    for i,ch in enumerate(chunks,1):
        prefix=f"[{i}/{len(chunks)}] "+chr(10) if len(chunks)>1 else ""
        tg(prefix+ch,cid,keys)
    return len(chunks)
def run_sport(sport,cid=None):
    cfg=SPORTS[sport]
    try:
        tg(f"{cfg['label']} - Partite di oggi con favorita {cfg['soglia_txt']}...",cid,True)
        cand,stats=scan_sport(sport,progress=lambda m: tg(m,cid,True))
        if cand=="NOKEY":
            tg(f"{cfg['label']}: manca la chiave {cfg['env']} nelle variabili del bot.",cid,True)
            return
        if cand=="LIMIT":
            tg(f"{cfg['label']}: limite token API raggiunto, riprova piu' tardi.",cid,True)
            return
        if not cand:
            out=f"0 partite {cfg['label'].lower()} oggi con {cfg['soglia_txt']}."
            if stats.get("no_handicap"):
                out+=chr(10)+chr(10)+f"({stats['no_handicap']} partite di oggi senza quote handicap nelle API: limite dell'API, non del filtro.)"
            tg(out,cid,True)
            return
        header=f"{cfg['emoji']} {cfg['label']} - {len(cand)} partite di oggi, {cfg['soglia_txt']}, in ordine di orario"
        blocks=[header]+[fmt_sport(c) for c in cand]
        if stats.get("no_handicap"):
            blocks.append(f"({stats['no_handicap']} partite di oggi senza quote handicap nelle API: limite dell'API, non del filtro.)")
        _tg_chunks(blocks,cid,True)
    except Exception as e:
        tg(f"Errore {cfg['label']}: {e}",cid,True)
def sport_alert_loop():
    # Avviso una sola volta circa 20 minuti prima dell'inizio, tutti
    # gli sport inclusi, 24 ore su 24, rispetta SPEGNI/pausa.
    while True:
        try:
            now_dt=datetime.now(ROME)
            if not is_paused:
                for sport in SPORTS:
                    cand,stats=scan_sport(sport)
                    if isinstance(cand,list):
                        for c in cand:
                            mins=(c["start"]-now_dt).total_seconds()/60
                            key=(now_dt.strftime("%Y-%m-%d"),sport,c["id"])
                            if 10<=mins<=25 and key not in _sport_alerted:
                                _sport_alerted.add(key)
                                tg(f"⏰ {SPORTS[sport]['label']} tra circa 20 minuti\n"+fmt_sport(c))
            time.sleep(300)
        except Exception as e:
            print(e)
            time.sleep(300)

# --- ROSSO PRIMA DEL 60' (dettatura Damiano 20/12/2026, v72) ---
# Qualsiasi rosso, qualsiasi partita live, solo entro il 60'.
# Compreso il secondo giallo (detail "Second Yellow card"): anche
# quello lascia la squadra in 10. Ogni espulsione avvisa una volta,
# anche la seconda della stessa squadra (in 9).
# I rossi si leggono dagli eventi gia' dentro la risposta live
# (fixtures?live=all): zero chiamate API extra, zero token.
# Se l'API non manda gli eventi, il bot non inventa niente.
def _controlla_rosso(g,mm,label):
 try:
  if mm is None or mm>60:
   return
  fid=g.get("fixture",{}).get("id")
  for ev in g.get("events") or []:
   if ev.get("type")!="Card":
    continue
   det=str(ev.get("detail") or "")
   if "Red" not in det and "Second Yellow" not in det:
    continue
   squadra=(ev.get("team") or {}).get("name","?")
   giocatore=(ev.get("player") or {}).get("name") or ""
   min_ev=(ev.get("time") or {}).get("elapsed")
   key=(fid,squadra,giocatore,min_ev)
   if key in av_rosso:
    continue
   av_rosso.add(key)
   riga=f"🟥 ROSSO {label}\n{squadra} in 10"
   if giocatore:
    riga+=f" - {giocatore}"
   if min_ev is not None:
    riga+=f" (rosso al {min_ev}')"
   tg(riga)
 except Exception as e:
  print(e)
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
    _live_banca["ts"]=time.time()
    _live_banca["signals"]=[]
    time.sleep(60)
    continue
   segnali_banca=[]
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
    _controlla_rosso(g,mm,label)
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
         tg(f"⚫ REPORT SFIGATA {stato} {label}\nMinuto gol sfigata: {mm}'\nSfigata {ns} @{qs}\nFavorita {nf} @{qf}{_righe_stats_sfigata(fid)}\n💱 Betfair Exchange: BANCA sfigata {ns} - quota da vedere in Exchange (pre-match @{qs}: per incassare 10€ rischi {round(10*(qs-1),2)}€, in live la quota scende)\nPunta altro gol a parte: se segna la favorita vinci entrambe, se segna chiunque la punta altro gol vince; perdi la banca solo se vince la sfigata")
         _sfigata_banca_sent.add(fid)
         av_sfiga_sent.add(fid)
         _sfigata_cache[fid]={"tipo":tipo,"ns":ns,"qs":qs,"nf":nf,"qf":qf}
    if fid in _sfigata_cache and mm<=85:
     sc=_sfigata_cache[fid]
     sg=gh if sc["tipo"]=="HOME" else ga
     fg=ga if sc["tipo"]=="HOME" else gh
     if sg>=fg:
      segnali_banca.append({"fid":fid,"prio":0,"label":label,"tipo":f"⚫ SFIGATA in piedi: banca sfigata {sc['ns']} (pre-match @{sc['qs']})","banca":f"BANCA sfigata {sc['ns']}","rischio":"quota da vedere in Exchange"})
    stats=get_team_stats(fid)
    if stats=="LIMIT":
     time.sleep(3600)
     continue
    sot=sum(t[1] for t in stats)
    cor=sum(t[2] for t in stats)
    # V77 dettatura Damiano 02/01/2027: solo primo tempo, appena il
    # TOTALE partita raggiunge 3 tiri in porta avvisa una volta.
    # Riusa stats gia' lette dal live calcio: zero chiamate extra.
    if mm<=45 and sot>=3 and fid not in av_tiri_totali:
     av_tiri_totali.add(fid)
     dettaglio=" - ".join(f"{nome_t} {sot_t}" for nome_t,sot_t,cor_t,pos_t in stats)
     linea=sot+2.5
     tg(f"🎯 3 TIRI IN PORTA TOTALI {label}\nTotale tiri in porta: {sot} ({dettaglio})\nLinea da valutare: Over {str(linea).replace('.',',')} tiri in porta totali")
    if 30<=mm<=45:
     if (sot>=4 or cor>=6) and fid not in av_s_first:
      tg(f"🔥 PREPARATI {label} Tiri in porta:{sot} Corner:{cor}\n💱 Betfair Exchange: preparati a {_banca_risultato(gh,ga)} se continua a spingere - quota da vedere in Exchange")
      av_s_first.add(fid)
     if sot>=4 or cor>=6:
      segnali_banca.append({"fid":fid,"prio":3,"label":label,"tipo":f"🔥 PREPARATI: tiri in porta {sot}, corner {cor}","banca":f"preparati a {_banca_risultato(gh,ga)} se continua a spingere","rischio":"quota da vedere in Exchange"})
    if 60<=mm<=85:
     if sot>=7 and fid not in av_s:
      tg(f"🚀 GIOCALO {label} Tiri in porta:{sot}\n💱 Betfair Exchange: {_banca_risultato(gh,ga)} / BANCA no altro gol - quota da vedere in Exchange")
      av_s.add(fid)
      av_g[fid]=gh+ga
     if sot>=7:
      segnali_banca.append({"fid":fid,"prio":2,"label":label,"tipo":f"🚀 GIOCALO: tiri in porta {sot}","banca":f"{_banca_risultato(gh,ga)} / BANCA no altro gol","rischio":"quota da vedere in Exchange"})
    for nome,s,corp,pos in stats:
     if s>=3 and corp>=4 and pos>60:
      segnali_banca.append({"fid":fid,"prio":1,"label":label,"tipo":f"⚽ STA PER SEGNARE: {nome} possesso {pos}%, tiri in porta {s}, corner {corp}","banca":f"{_banca_risultato(gh,ga)} / BANCA no gol","rischio":"quota da vedere in Exchange"})
     key=(fid,nome)
     if key in av_sts:
      continue
     if s>=3 and corp>=4 and pos>60:
      av_sts[key]=True
      tg(f"⚽ STA PER SEGNARE {label}\n{nome}: Tiri in porta {s} | Corner {corp} | Possesso {pos}%\n💱 Betfair Exchange: {_banca_risultato(gh,ga)} / BANCA no gol - quota da vedere in Exchange")
   visti=set()
   segnali_banca.sort(key=lambda x:x["prio"])
   puliti=[]
   for sg in segnali_banca:
    k=(sg["fid"],sg["tipo"].split(":")[0])
    if k not in visti:
     visti.add(k)
     puliti.append(sg)
   _live_banca["ts"]=time.time()
   _live_banca["signals"]=puliti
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
      tg("STATUS V77 - TOTALE 3 TIRI IN PORTA primo tempo appena raggiunti, una volta a partita, linea Over totale+2,5 da valutare (zero chiamate extra, resto V76 identico) + BASKET favorita controllata col mercato vincente nella stessa risposta quote (se etichetta handicap e vincente litigano vince il vincente, linea/fonte restano) + Q1 testa a testa 0-0 trattato non disponibile (NCAA due tempi) + linea principale (bet365 se presente nelle API, quota vicina 1.90, fonte nel segnale; niente handicap alternativo piu forte) + ROSSO prima del 60' qualsiasi partita live + BASKET/VOLLEY/HOCKEY/PALLAMANO (pre-match, handicap forte, avviso 20 min prima, 24H) + BASKET pre-match handicap -10 in su ordinato per orario con Q1 e totale finale ultimi 5 testa a testa + medie + differenza col totale di oggi (max 30 chiamate H2H/giorno, cache, zero chiamate extra) + TOTALE BASKET controllo ogni 2 min, quote chieste una volta a fine primo tempo e una in Q4 (niente spreco token), avviso 8+ punti una volta per direzione, se il tetto chiamate finisce il bot lo dice (max 2500 chiamate live/giorno, budget 7500) + TOTALE PALLAMANO fine primo tempo, oscillazione 7+ gol su/giu (max 40 chiamate live/giorno) + TOTALE VOLLEY fine secondo set, oscillazione 15+ punti su/giu, handicap non conta (max 40 chiamate live/giorno, quote live API non garantite) + LIVE 24H + BANCA BETFAIR (solo avvisi, il bot non punta) OK",cid)
      continue
     if "banca" in low or "betfair" in low:
      run_banca(cid)
      continue
     if "totale" in low and ("pallamano" in low or "handball" in low):
      run_handball_total(cid)
      continue
     if "totale" in low and ("volley" in low or "pallavolo" in low):
      run_volley_total(cid)
      continue
     if "totale" in low:
      run_basket_total(cid)
      continue
     if "basket" in low:
      threading.Thread(target=run_sport,args=("basket",cid),daemon=True).start()
      continue
     if "volley" in low or "pallavolo" in low:
      threading.Thread(target=run_sport,args=("volley",cid),daemon=True).start()
      continue
     if "hockey" in low:
      threading.Thread(target=run_sport,args=("hockey",cid),daemon=True).start()
      continue
     if "pallamano" in low or "handball" in low:
      threading.Thread(target=run_sport,args=("pallamano",cid),daemon=True).start()
      continue
  except:
   pass
  time.sleep(2)
_LOCK=acquire_single_instance()
if _LOCK:
 threading.Thread(target=poll,daemon=True).start()
 threading.Thread(target=live_loop,daemon=True).start()
 threading.Thread(target=cache_cleaner,daemon=True).start()
 threading.Thread(target=sport_alert_loop,daemon=True).start()
 threading.Thread(target=basket_total_loop,daemon=True).start()
 threading.Thread(target=handball_total_loop,daemon=True).start()
 threading.Thread(target=volley_total_loop,daemon=True).start()
if __name__=="__main__":
 app.run(host="0.0.0.0",port=int(os.environ.get("PORT",10000)),use_reloader=False)
