"""BINANCE Intelligence V2: read-only market monitoring, no trading endpoints."""
from __future__ import annotations
import argparse, json, logging, math, os, re, statistics as st, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from io import BytesIO

SPOT='https://data-api.binance.vision'
FUT='https://fapi.binance.com'
WS='wss://fstream.binance.com/market/ws/!forceOrder@arr'
VERSION='2.0'
MS15=900_000
DAYMS=86_400_000
KST=timezone(timedelta(hours=9))
EXCLUDED=set('USDC FDUSD TUSD USDP DAI EUR EURI USD1 USDE USDS PYUSD BUSD USDG XAUT PAXG SOXL SOXS NBIS ANTB INTC AAPL TSLA NVDA MSFT AMZN META GOOG GOOGL MSTR COIN SPY QQQ TQQQ SQQQ HOOD PLTR AMD NFLX BABA GLD SLV CRCL BMNR MARA RIOT IBIT ETHA KORU AVGO ORCL SMCI GME RBLX UBER SHOP ARM ASML TSM DIS NKE JPM V MA WMT COST XOM CVX BA PFE'.split())
# Known bStocks identifiers (Binance and market listing, 2026-12-30).
# Do not exclude every ticker ending in B: BNB and legitimate crypto assets would be lost.
BSTOCKS=set('SOXLB NVDAB SNDKB ANTB SOXSB KORUB MSTRB SPCXB CRCLB INTCB GOOGLB SNXXB SKHYB MUB NBISB EWYB IRENB BNCB QQQB BMNRB TSLAB AMATB GPROB INTWB COINB MINIMAXB CBRSB MUUB LITEB TQQQB CRWVB USARB AAOIB ASTSB DRAMB MRVLB AAPLB AMDB AVGOB MVLLB SPYB SKDDB ZHONGJIB ORCLB AXTIB METAB SHAZB MRNAB UVXYB HOODB ZHIPUB TSMB QNTB BEB BABAB SECZB CYPHB FLNCB RKLBB NFLXB SQQQB SOXXB ASMLB COHRB TTWOB DJTB XIAOMIB AMZNB QCOMB SKUUB NVDLB PLTRB MSFTB KSTRB BOTB CRWDB FWDIB IBMB FRHCB USDEB AMCB POPMARTB HPEB CRDOB TMFB GEVB SMHB ALABB AGPUB BRKBB BBB DELLB HIMSB BSPB ARMB GLWB SMCIB PENGB EWTB PDDB GIGADEVB WDCB BYDB COSTB TENCENTB GMEB WENB STXB NOKB VSTB ARTYB MEITUANB MELIB KUAISHOUB ADBEB MDBB PYPLB EWZSB RDDTB LLYB EWJB CRMB IWMB APPB NUB JPMB IBITB ZMB IGVB GSB EWZB'.split())
EXCLUDED.update(BSTOCKS)
EXCLUDED.update(s.strip().upper() for s in os.getenv('EXCLUDED_BASE_ASSETS','').split(',') if s.strip())
LOG=logging.getLogger('binance-intelligence')
MIN_VOLUME=5_000_000
ALERT=80
COOLDOWN=3600
SQUEEZE_ALERT=70

def num(x):
    try:
        n=float(x)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError,OverflowError): return None

def pct(a,b):
    a,b=num(a),num(b)
    return (a/b-1)*100 if a is not None and b is not None and b>0 else None

def ratio(a,b):
    a,b=num(a),num(b)
    return a/b if a is not None and b is not None and b>0 else None

def cap(x): return min(1,max(0,x))
def fm(x,d=2,suffix='%'): return 'N/A' if x is None else f'{x:+.{d}f}{suffix}'
def mult(x): return 'N/A' if x is None else f'{x:.2f}x'
def money(x):
    if x is None: return 'N/A'
    return f'${x/1e9:.2f}B' if x>=1e9 else f'${x/1e6:.2f}M' if x>=1e6 else f'${x:,.0f}'
def share(x): return 'N/A' if x is None else f'{x*100:.1f}%'
def stamp(ms): return datetime.fromtimestamp(ms/1000,KST).strftime('%Y-%m-%d %H:%M KST')
def clean_error(e): return f'HTTP {e.code}' if isinstance(e,HTTPError) else type(e).__name__

class Api:
    """Paced public GETs; stop a market on rate limit or regional block."""
    def __init__(self, pace=0.09):
        self.pace=pace; self.lock=threading.Lock(); self.next=0.; self.blocked=set(); self.calls=0; self.errors=0
    def get(self,market,path,**params):
        base=SPOT if market=='SPOT' else FUT
        url=base+path+('?' + urlencode(params) if params else '')
        for attempt in range(2):
            with self.lock:
                if market in self.blocked: raise RuntimeError('market circuit open')
                delay=max(0,self.next-time.monotonic()); self.next=time.monotonic()+delay+self.pace
            if delay: time.sleep(delay)
            with self.lock:
                if market in self.blocked: raise RuntimeError('market circuit open')
                self.calls+=1
            try:
                with urlopen(Request(url,headers={'User-Agent':'BinanceIntelligence/2.0'}),timeout=12) as r:
                    out=json.load(r)
                if isinstance(out,dict) and isinstance(out.get('code'),int) and out['code']<0: raise ValueError('API error')
                return out
            except HTTPError as e:
                with self.lock:
                    self.errors+=1
                    if e.code in (403,418,429,451): self.blocked.add(market)
                if e.code not in (500,502,503,504) or attempt: raise
            except (URLError,TimeoutError,ConnectionError,json.JSONDecodeError):
                with self.lock:self.errors+=1
                if attempt: raise
            time.sleep(.7)
    def klines(self,market,symbol,interval,limit,**kw):
        path='/api/v3/klines' if market=='SPOT' else '/fapi/v1/klines'
        return self.get(market,path,symbol=symbol,interval=interval,limit=limit,**kw)

def safe(fn,default=None):
    try:return fn()
    except Exception as e:
        LOG.debug('Unavailable: %s',clean_error(e))
        return default

def parallel(items,fn,workers=12):
    out={}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs={pool.submit(fn,x):x for x in items}
        for f in as_completed(jobs):
            try: out[jobs[f]]=f.result()
            except Exception as e: LOG.debug('%s: %s',jobs[f],clean_error(e))
    return out

def allowed_assets(rows,market):
    return {x['symbol'] for x in rows if x.get('status')=='TRADING' and x.get('quoteAsset')=='USDT'
            and x.get('baseAsset') not in EXCLUDED and
            (x.get('isSpotTradingAllowed') is True if market=='SPOT' else
             x.get('contractType')=='PERPETUAL' and x.get('underlyingType')=='COIN')}

def universe(api):
    result={}
    for market,prefix in [('SPOT','/api/v3'),('FUT','/fapi/v1')]:
        try:
            symbols=allowed_assets(api.get(market,prefix+'/exchangeInfo')['symbols'],market)
            tick=api.get(market,prefix+'/ticker/24hr')
            if not isinstance(tick,list):raise ValueError('ticker list')
            result[market]={'symbols':symbols,'ticks':{x['symbol']:x for x in tick if x.get('symbol') in symbols and (num(x.get('quoteVolume')) or 0)>=0}}
        except Exception as e:
            LOG.warning('%s discovery unavailable: %s',market,clean_error(e))
    if not result: raise RuntimeError('both markets unavailable')
    return result

def fresh_bars(rows,bar,interval=MS15,minimum=1):
    """Only consecutive closed candles ending exactly at the expected boundary."""
    if not isinstance(rows,list):raise ValueError('bars')
    valid={int(r[0]):r for r in rows if len(r)>=11 and int(r[6])<bar and int(r[6])==int(r[0])+interval-1}
    seq=[]; t=bar-interval
    while t in valid:
        seq.append(valid[t]);t-=interval
    if len(seq)<minimum:raise ValueError('missing/stale candles')
    return list(reversed(seq))

def technical(rows,bar):
    r=fresh_bars(rows,bar,minimum=29)
    c=[num(x[4]) for x in r]; v=[num(x[7]) for x in r]
    if any(x is None or x<=0 for x in c) or any(x is None or x<0 for x in v):raise ValueError('invalid price/volume')
    p=c[-1]; m15=pct(p,c[-2]); m60=pct(p,c[-5])
    vr=ratio(v[-1],st.mean(v[-5:-1])); buy=ratio(r[-1][10],v[-1])
    if buy is not None and not 0<=buy<=1:buy=None
    hi=max(float(x[2]) for x in r[-21:-1]); lo=min(float(x[3]) for x in r[-21:-1])
    breakout=p>hi or p<lo; direction='UP' if p>hi or (p>=lo and m60>=0) else 'DOWN'
    widths=[4*st.pstdev(c[i-19:i+1])/st.mean(c[i-19:i+1]) for i in range(19,len(c))]
    expansion=ratio(widths[-1],st.mean(widths[-9:-1]))
    gains=[c[i]-c[i-1] for i in range(1,len(c))]
    up=st.mean(max(0,x) for x in gains[-14:]); down=st.mean(max(0,-x) for x in gains[-14:])
    rsi=100-100/(1+up/down) if down else (100 if up else 50)
    trs=[max(float(r[i][2])-float(r[i][3]),abs(float(r[i][2])-c[i-1]),abs(float(r[i][3])-c[i-1])) for i in range(1,len(r))]
    atr=st.mean(trs[-14:])/p*100
    return dict(price=p,m15=m15,m60=m60,m4h=pct(p,c[-17]),vr=vr,buy=buy,expansion=expansion,breakout=breakout,direction=direction,rsi=rsi,atr=atr,bar=bar,volume15=v[-1])

def daily_data(api,key,now):
    market,symbol=key
    day=now//DAYMS*DAYMS
    rows=api.klines(market,symbol,'1d',8,endTime=now)
    by={int(r[0]):r for r in rows if len(r)>=8}
    today=by.get(day); yesterday=by.get(day-DAYMS)
    prior=[by.get(day-i*DAYMS) for i in range(1,8)]
    vols=[num(r[7]) if r is not None and int(r[6])<day else None for r in prior]
    return {'day':day,'open':num(today[1]) if today else None,'prev_change':pct(yesterday[4],yesterday[1]) if yesterday else None,
            'prev_volume':num(yesterday[7]) if yesterday else None,
            'avg7':st.mean(vols) if all(x is not None and x>=0 for x in vols) and sum(vols)>0 else None}

def period_metrics(rows,bar,field,factor=1):
    """Exactly aligned 15m history. No fabricated zero or latest stale fallback."""
    if not isinstance(rows,list): return None,None,None,None
    d={int(x['timestamp']):num(x.get(field)) for x in rows if 'timestamp' in x}
    def value(t):
        n=d.get(t)
        return n*factor if n is not None else None
    return value(bar),value(bar-MS15),value(bar-4*MS15),value(bar-5*MS15)

def funding_change(current,prior):
    if not current or not prior:return None
    a,b=num(current.get('rate')),num(prior.get('rate'))
    t0,t1=num(prior.get('time')),num(current.get('time'))
    if None in (a,b,t0,t1) or not 10*60_000<=t1-t0<=25*60_000:return None
    if not current.get('next') or current.get('next')!=prior.get('next'):return None
    return a-b

def market_metrics(api,symbol,bar,premium,previous,now):
    oi=safe(lambda:api.get('FUT','/futures/data/openInterestHist',symbol=symbol,period='15m',limit=8))
    ls=safe(lambda:api.get('FUT','/futures/data/globalLongShortAccountRatio',symbol=symbol,period='15m',limit=8))
    a,b,c,d=period_metrics(oi,bar,'sumOpenInterest')
    sh,sh15,sh60,sh75=period_metrics(ls,bar,'shortAccount')
    sh,sh15,sh60,sh75=[v if v is not None and 0<=v<=1 else None for v in (sh,sh15,sh60,sh75)]
    # Account shares, not net open-interest amounts.
    fr=premium.get(symbol)
    if fr and abs(now-fr['time'])>5*60_000:fr=None
    return {'oi15':pct(a,b),'oi60':pct(a,c),'oi_qty':a,
            'short':sh,'short15pp':(sh-sh15)*100 if sh is not None and sh15 is not None else None,
            'short60pp':(sh-sh60)*100 if sh is not None and sh60 is not None else None,
            'prior_short':max([v for v in (sh15,sh60,sh75) if v is not None],default=None),
            'funding':fr['rate'] if fr else None,'funding_delta':funding_change(fr,previous.get(symbol)),
            'funding_next':fr['next'] if fr else None}

def volatility_score(x,derivatives):
    vr=x.get('vr') or 0; m=max(abs(x['m15'])/3,abs(x['m60'])/5); exp=cap(((x.get('expansion') or 0)-1)/.5)
    buy=x.get('buy'); pressure=cap(((buy-.5) if x['direction']=='UP' else (.5-buy))/.15) if buy is not None else 0
    br=float(x['breakout'])
    if derivatives:
        oi=cap((x.get('oi60') or 0)/10)
        f=x.get('funding'); fund=float(f is not None and ((x['direction']=='UP' and f<=0) or (x['direction']=='DOWN' and f>=0)))
        return round(25*cap(vr/3)+20*cap(m)+15*exp+10*br+5*pressure+20*oi+5*fund,1)
    return round(30*cap(vr/3)+25*cap(m)+20*exp+15*br+10*pressure,1)

def squeeze(x):
    """Heuristic risk / evidence, not probability or trading signal."""
    sh=x.get('short'); prior=x.get('prior_short'); f=x.get('funding'); oi15=x.get('oi15'); oi60=x.get('oi60')
    vr=x.get('vr'); buy=x.get('buy'); v7=x.get('vol7'); fs=x.get('fs_ratio')
    if None in (sh,f,oi15,oi60,vr,buy):return {'setup':None,'active':None,'phase':None}
    # setup: negative funding, short crowding, increasing OI, positive pressure
    setup=25*cap((sh-.50)/.20)+20*cap(-f/.10)+20*cap(oi60/15)+15*cap(vr/3)+10*cap(max(x['m15']/3,x['m60']/5))+5*cap((buy-.5)/.15)+5*max(cap((v7 or 0)/4),cap((fs or 0)/10))
    # active: price rises while contracts close; previous crowding rather than assuming OI drop = liquidations.
    active=25*cap(max(-oi15/8,-oi60/12))+25*cap(max(x['m15']/5,x['m60']/10))+20*cap(((prior or 0)-.5)/.20)+15*cap(vr/3)+10*cap((buy-.5)/.15)+5*cap((x.get('short60pp') or 0)*-1/10)
    setup_gate=sh>=.65 and f<=-.02 and oi60>=5 and vr>=1.5 and buy>=.52 and (x['m15']>=.5 or x['m60']>=1.5)
    active_gate=prior is not None and prior>=.60 and (oi15<=-3 or oi60<=-5) and (x['m15']>=2 or x['m60']>=5) and vr>=1.5 and buy>=.52
    setup,active=round(setup,1),round(active,1)
    phase='ACTIVE' if active_gate and active>=SQUEEZE_ALERT else 'SETUP' if setup_gate and setup>=SQUEEZE_ALERT else None
    return {'setup':setup,'active':active,'phase':phase}

def liq_event(obj,allowed=None):
    """Snapshot executed quote notional, BUY closes shorts, SELL closes longs."""
    if not isinstance(obj,dict):return None
    obj=obj.get('data',obj)
    if not isinstance(obj,dict) or obj.get('e')!='forceOrder':return None
    o=obj.get('o',{}); symbol=o.get('s')
    if not isinstance(symbol,str) or not symbol.endswith('USDT') or obj.get('st',o.get('st',1)) not in (1,'1'):return None
    if allowed is not None and symbol not in allowed:return None
    side=o.get('S'); qty=num(o.get('z')); price=num(o.get('ap')); t=num(o.get('T'))
    if side not in ('BUY','SELL') or None in (qty,price,t) or qty<=0 or price<=0:return None
    return (symbol,'short' if side=='BUY' else 'long',qty*price,int(t),side,str(o.get('z')),str(o.get('ap')))

def liquidations(seconds,connect=None):
    """Short live sample only, never a historical market-wide liquidation total."""
    if seconds<=0:return {'ok':False,'seconds':0,'data':{},'reason':'disabled'}
    start=time.monotonic(); connected=None; totals={}; seen=set()
    try:
        if connect is None:
            from websockets.sync.client import connect
        with connect(WS,open_timeout=10,close_timeout=2) as ws:
            connected=time.monotonic(); deadline=connected+seconds
            while time.monotonic()<deadline:
                try: raw=ws.recv(timeout=min(1,max(.01,deadline-time.monotonic())))
                except TimeoutError:continue
                obj=json.loads(raw)
                for item in obj if isinstance(obj,list) else [obj]:
                    e=liq_event(item)
                    if e is None:continue
                    symbol,side,value,t,*_=e
                    key=(symbol,side,t,*_)
                    if key in seen:continue
                    seen.add(key); row=totals.setdefault(symbol,{'long':0.,'short':0.,'events':0})
                    row[side]+=value;row['events']+=1
            return {'ok':True,'seconds':round(time.monotonic()-connected,1),'data':totals}
    except Exception as e:
        return {'ok':False,'seconds':round(time.monotonic()-(connected or start),1),'data':totals,'reason':clean_error(e)}

def load_state(path):
    if path.exists():
        s=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(s,dict):raise ValueError('Invalid state; not overwritten')
    else:s={}
    for k,v in {'cooldown':{},'signals':[],'daily_cache':{},'funding_snapshots':{},'delivery':{},'ranks_v2':{},'daily_v2':None}.items():s.setdefault(k,v)
    return s

def save_state(path,s):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(s,ensure_ascii=False,allow_nan=False,indent=2),encoding='utf-8');tmp.replace(path)

def rank_markets(u,cache,day,minimum):
    result={}
    for market,info in u.items():
        cur=[];prev=[]
        for symbol in info['symbols']:
            d=cache.get(market+':'+symbol,{})
            if d.get('day')!=day:continue
            t=info['ticks'].get(symbol)
            q=num(t.get('quoteVolume')) if t else None
            ch=pct(t.get('lastPrice'),d.get('open')) if t else None
            if q is not None and q>=minimum and ch is not None:cur.append({'symbol':symbol,'change':ch})
            if d.get('prev_volume') is not None and d['prev_volume']>=minimum and d.get('prev_change') is not None:prev.append({'symbol':symbol,'change':d['prev_change']})
        result[market]={'current':sorted(cur,key=lambda x:x['change'],reverse=True)[:10],'previous':sorted(prev,key=lambda x:x['change'],reverse=True)[:10]}
    return result

def scan(api,state,now,minimum=MIN_VOLUME,probe=None,workers=12,sample_seconds=30):
    bar=now//MS15*MS15;day=now//DAYMS*DAYMS
    with ThreadPoolExecutor(max_workers=1) as background:
        liqjob=background.submit(liquidations,sample_seconds)
        u=universe(api)
        cache=state['daily_cache']
        allkeys={(market,s) for market,i in u.items() for s in i['symbols'] if probe is None or s in probe}
        if probe:
            # probe a requested symbol even if below normal turnover threshold.
            active={k for k in allkeys if k[1] in u[k[0]]['ticks']}
        else:
            active={k for k in allkeys if (num(u[k[0]]['ticks'].get(k[1],{}).get('quoteVolume')) or 0)>=minimum}
        # Daily cache: exact prior-day ranking for all currently trading symbols.
        need=sorted(k for k in allkeys if cache.get(':'.join(k),{}).get('day')!=day or cache.get(':'.join(k),{}).get('open') is None)
        updates=parallel(need,lambda key:daily_data(api,key,now),workers)
        for key,d in updates.items():cache[':'.join(key)]=d
        state['daily_cache']={k:v for k,v in cache.items() if v.get('day',0)>=day-DAYMS}
        cache=state['daily_cache']
        ranks=rank_markets(u,cache,day,minimum)
        LOG.info('daily cache %d/%d refreshed; eligible %d market-symbol pairs',len(updates),len(need),len(active))
        # Scan every eligible market, even before it reaches top 10.
        data=parallel(sorted(active),lambda k:technical(api.klines(*k,'15m',60,endTime=bar-1),bar),workers)
        futures_symbols=u.get('FUT',{}).get('symbols',set())
        raw=safe(lambda:api.get('FUT','/fapi/v1/premiumIndex'),[]) if 'FUT' in u else []
        premium={}
        for x in raw if isinstance(raw,list) else []:
            rate=num(x.get('lastFundingRate'));ts=num(x.get('time'));nx=num(x.get('nextFundingTime'))
            if rate is not None and ts is not None and nx is not None and x.get('symbol') in futures_symbols:
                premium[x['symbol']]={'rate':rate*100,'time':int(ts),'next':int(nx)}
        previous=state['funding_snapshots']
        # Only inspect derivatives in detail if initial indicators are interesting, ranked, or requested.
        ranked={x['symbol'] for v in ranks.values() for group in v.values() for x in group}
        candidates=set()
        for (m,s),x in data.items():
            if m=='FUT' and (probe or s in ranked or (x['vr'] or 0)>=1.5 or abs(x['m15'])>=1 or abs(x['m60'])>=2 or volatility_score(x,False)>=55):
                candidates.add(s)
        metric_now=int(time.time()*1000) if isinstance(api,Api) else now
        deriv=parallel(sorted(candidates),lambda s:market_metrics(api,s,bar,premium,previous,metric_now),workers)
        state['funding_snapshots']={**{k:v for k,v in previous.items() if now-v.get('time',0)<DAYMS},**premium}
        liq=liqjob.result()
    results=[]
    for (market,symbol),x in data.items():
        x={**x,'symbol':symbol,'market':market,'mode':'FUTURES' if market=='FUT' else 'SPOT'}
        ticks=u[market]['ticks'].get(symbol,{})
        vol=num(ticks.get('quoteVolume'));avg=cache.get(market+':'+symbol,{})
        avg=avg.get('avg7') if avg.get('day')==day else None
        x.update(volume24=vol,vol7=ratio(vol,avg),avg7=avg,
                 fs_ratio=ratio(u.get('FUT',{}).get('ticks',{}).get(symbol,{}).get('quoteVolume'),
                                u.get('SPOT',{}).get('ticks',{}).get(symbol,{}).get('quoteVolume')),
                 oi15=None,oi60=None,short=None,short15pp=None,short60pp=None,funding=None,funding_delta=None)
        if market=='FUT' and symbol in deriv:
            x.update(deriv[symbol])
        x.update(squeeze(x) if market=='FUT' else {'setup':None,'active':None,'phase':None})
        x['score']=volatility_score(x,market=='FUT') # no silent score boost if derivative API fails
        x['liq']=liq['data'].get(symbol) if market=='FUT' else None
        x['liq_ok']=liq['ok'] if market=='FUT' else False
        x['liq_seconds']=liq['seconds'] if market=='FUT' else 0
        results.append(x)
    meta={'eligible':len(active),'analyzed':len(data),'deriv_candidates':len(candidates),'deriv_valid':sum(v.get('oi60') is not None and v.get('short') is not None and v.get('funding') is not None for v in deriv.values()),
          'markets':list(u),'daily_total':len(allkeys),'daily_ready':sum(cache.get(':'.join(k),{}).get('day')==day and cache.get(':'.join(k),{}).get('open') is not None for k in allkeys),
          'liq_ok':liq['ok'],'liq_seconds':liq['seconds'],'api_calls':getattr(api,'calls',None),'api_errors':getattr(api,'errors',None)}
    LOG.info('coverage %s',meta)
    return results,ranks,meta

def chat_ids(env=os.environ):
    raw=' '.join(env.get(k,'') for k in ('TELEGRAM_CHAT_ID','TELEGRAM_CHAT_IDS','TELEGRAM_GROUP_CHAT_ID'))
    # Accept comma/space/newline, semicolon, JSON-style lists.
    ids=re.findall(r'(?<![\w@])-?\d+|@[A-Za-z0-9_]+',raw)
    return list(dict.fromkeys(ids))

def send_telegram(chat,caption,image=None,token=None):
    token=token or os.getenv('TELEGRAM_BOT_TOKEN')
    if not token:raise RuntimeError('missing Telegram token')
    try:
        if image is None:
            data=urlencode({'chat_id':chat,'text':caption[:4000],'disable_web_page_preview':'true'}).encode()
            req=Request('https://api.telegram.org/bot'+token+'/sendMessage',data=data)
        else:
            b='----BI'+uuid.uuid4().hex
            def field(key,value):return f'--{b}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            buf=BytesIO();image.save(buf,format='PNG')
            data=field('chat_id',chat)+field('caption',caption[:1000])+f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="dashboard.png"\r\nContent-Type: image/png\r\n\r\n'.encode()+buf.getvalue()+f'\r\n--{b}--\r\n'.encode()
            req=Request('https://api.telegram.org/bot'+token+'/sendPhoto',data=data,headers={'Content-Type':'multipart/form-data; boundary='+b})
        with urlopen(req,timeout=25) as r:
            if not json.load(r).get('ok'):raise RuntimeError('Telegram response failed')
    except Exception:
        raise RuntimeError('Telegram send failed (check bot privileges and secrets)') from None

def alert_lines(x):
    liq=x.get('liq')
    if x['market']=='SPOT': liquidation='N/A (현물)'
    elif liq:
        liquid='완료' if x['liq_ok'] else '중단·부분'
        liquidation=f"{x['liq_seconds']:.0f}초 표본 ({liquid}) / 숏 {money(liq['short'])} · 롱 {money(liq['long'])}"
    elif x['liq_ok']:liquidation=f"{x['liq_seconds']:.0f}초 표본: 관측 없음 (총액 아님)"
    else:liquidation='N/A (스트림 연결 실패 또는 비활성화)'
    return [
      ('MARKET STRUCTURE',[
        ('방향 / 변동성 점수',f"{x['direction']} / {x['score']:.1f}/100"),
        ('숏 쏠림 / 스퀴즈 진행 점수',f"{x['setup'] if x['setup'] is not None else 'N/A'} / {x['active'] if x['active'] is not None else 'N/A'}"),
        ('확정 15분 종가',f"${x['price']:.8g}"),
        ('15분 / 1시간',f"{fm(x['m15'])} / {fm(x['m60'])}"),
        ('15분 거래대금 / 직전 4봉 평균',mult(x['vr'])),
        ('24시간 거래대금',money(x['volume24'])),
        ('24시간 / 직전 7개 UTC 일봉 평균',mult(x['vol7'])),
        ('선물 / 현물 24시간 거래대금',mult(x['fs_ratio']))]),
      ('DERIVATIVES',[
        ('OI 수량 15분 / 1시간',f"{fm(x['oi15'])} / {fm(x['oi60'])}"),
        ('롱 / 숏 계정 비중',f"{share(1-x['short'] if x['short'] is not None else None)} / {share(x['short'])}"),
        ('숏 계정 변화 15분 / 1시간',f"{fm(x['short15pp'],2,'pp')} / {fm(x['short60pp'],2,'pp')}"),
        ('최신 펀딩 / 직전 실행 변화',f"{fm(x['funding'],4)} / {fm(x['funding_delta'],4,'pp')}"),
        ('실행 시작 청산 스냅샷',liquidation),
        ('공격적 매수체결 비중',share(x['buy'])),
        ('RSI(14) / ATR(14)',f"{x['rsi']:.1f} / {x['atr']:.2f}%"),
        ('볼린저 밴드 폭 확장',mult(x['expansion']))])]

def report_payload(ranks,results,meta,now,state):
    sections=[]
    for market in ('SPOT','FUT'):
        if market not in ranks:sections.append((market+' / 연결 불가',[('상태','N/A')]));continue
        for key,label in [('previous','전일 TOP 10'),('current','당일 TOP 10')]:
            rows=ranks[market][key]
            sections.append((market+'  '+label+(' (부분)' if meta['daily_ready']<meta['daily_total'] else ''),[(f"{i+1:02d}  {r['symbol']}",fm(r['change'])) for i,r in enumerate(rows)] or [('상태','데이터 없음')]))
    top=sorted(results,key=lambda x:x['score'],reverse=True)[:5]
    sections.append(('VOLATILITY RADAR',[(x['symbol']+' '+x['market'],f"{x['score']:.1f}/100  {x['direction']}") for x in top] or [('상태','분석 없음')]))
    sq=sorted([x for x in results if x['phase']],key=lambda x:max(x['setup'],x['active']),reverse=True)[:5]
    sections.append(('SQUEEZE RADAR',[(x['symbol'],f"{'진행 추정' if x['phase']=='ACTIVE' else '숏 쏠림'}  {x['active'] if x['phase']=='ACTIVE' else x['setup']:.1f}") for x in sq] or [('상태','조건 충족 없음')]))
    btc=next((x for x in results if x['symbol']=='BTCUSDT' and x['market']=='SPOT'),None) or next((x for x in results if x['symbol']=='BTCUSDT'),None)
    sections.append(('BTC MARKET', [('BTC 가격',f"${btc['price']:,.2f}"),('BTC 1H / 4H',fm(btc['m60'])+' / '+fm(btc['m4h']))] if btc else [('상태','N/A')]))
    sections.append(('SIGNAL PERFORMANCE / 최근 7일',performance_rows(state,now)))
    sections.append(('DATA COVERAGE',[
        ('15분봉 분석 성공 / 대상',f"{meta['analyzed']} / {meta['eligible']}"),
        ('일봉 캐시 / 전체',f"{meta['daily_ready']} / {meta['daily_total']}"),
        ('선물 상세 데이터 성공 / 후보',f"{meta['deriv_valid']} / {meta['deriv_candidates']}"),
        ('청산 스트림',f"{meta['liq_seconds']:.0f}초 표본" if meta['liq_ok'] else '연결 실패·부분 또는 비활성')]))
    return {'title':'DAILY MARKET BRIEFING','subtitle':'UTC 일자 / KST 09:00 변경 · 시장별 순위','time':stamp(now),'sections':sections}

def payload(x,now,kind):
    title={'ACTIVE':'SHORT SQUEEZE / 진행 추정','SETUP':'SHORT CROWDING / 후보','VOL':'VOLATILITY ALERT'}[kind]
    return {'title':title,'subtitle':x['symbol']+'  •  '+x['market'],'time':stamp(now)+' · 확정봉 '+stamp(x['bar']),'sections':alert_lines(x)}

def text_payload(p):
    return '\n'.join(['BINANCE INTELLIGENCE V2.0',p['title'],p['subtitle'],p['time']]+[line for h,rows in p['sections'] for line in [h]+[f'{k}: {v}' for k,v in rows]]+['경험적 탐지 점수 / 상승 확률 아님 / 자동매매 없음'])

def render(p):
    from PIL import Image,ImageDraw,ImageFont
    W=1080; M=40; BG='#10151E'; PANEL='#1A2330'; GOLD='#F4BD48'; WHITE='#F1F4F7'; MUTED='#A7B5C8'
    font_path='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
    bold_path='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
    def font(size,bold=False):
        path=bold_path if bold else font_path
        if not Path(path).exists():raise RuntimeError('Noto CJK font required')
        return ImageFont.truetype(path,size,index=1)
    f26=font(26); f29=font(29); f30=font(30,True);f36=font(36,True);f44=font(44,True)
    dummy=ImageDraw.Draw(Image.new('RGB',(1,1)))
    def wrap(text,ft,maxwidth):
        parts=[];line=''
        for ch in str(text):
            if line and dummy.textlength(line+ch,font=ft)>maxwidth:parts.append(line);line=ch
            else:line+=ch
        return parts+[line]
    sections=[]; height=234
    for title,rows in p['sections']:
        packed=[]
        for k,v in rows:
            kl=wrap(k,f26,490)
            vl=wrap(v,f29,450)
            rowheight=max(len(kl),len(vl))*45+14
            packed.append((kl,vl,rowheight))
        ph=66+sum(q[2] for q in packed)+12
        sections.append((title,packed,ph));height+=ph+18
    height+=115
    image=Image.new('RGB',(W,height),BG);d=ImageDraw.Draw(image)
    d.rectangle((0,0,W,7),fill=GOLD)
    d.text((M,25),'BINANCE INTELLIGENCE',font=f30,fill=GOLD)
    d.text((W-M,30),'V2.0',font=f26,fill=MUTED,anchor='ra')
    d.text((M,73),p['title'],font=f44,fill=WHITE)
    d.text((M,137),p['subtitle'],font=f36,fill=WHITE)
    d.text((M,188),p['time'],font=f26,fill=MUTED)
    y=234
    for title,rows,ph in sections:
        d.rounded_rectangle((M,y,W-M,y+ph),radius=18,fill=PANEL,outline='#304052',width=2)
        d.text((M+23,y+12),title,font=f30,fill=GOLD)
        yy=y+58
        for kl,vl,rh in rows:
            for i,s in enumerate(kl):d.text((M+23,yy+i*45),s,font=f26,fill=MUTED)
            for i,s in enumerate(vl):d.text((W-M-23,yy+i*45),s,font=f29,fill=WHITE,anchor='ra')
            yy+=rh
        y+=ph+18
    d.text((M,y+10),'15분 감시 · 경험적 점수 · 자동매매 없음',font=f26,fill=MUTED)
    d.text((M,y+50),'청산은 관측 표본, 전체 시장 청산액이 아닙니다.',font=f26,fill=MUTED)
    if sum(image.size)>9900:
        scale=9900/sum(image.size);image=image.resize(tuple(max(1,int(v*scale)) for v in image.size),Image.Resampling.LANCZOS)
    return image

def queue(state,event_id,p,now,ttl=3600_000):
    state['delivery'].setdefault(event_id,{'payload':p,'at':now,'expires':now+ttl,'done':[]})

def dispatch(state,path,chats,now,send=send_telegram,image_only=True):
    import hashlib
    for key,event in list(state['delivery'].items()):
        if now>=event['expires']:
            del state['delivery'][key];continue
        p=event['payload']
        image=None
        if image_only:
            try:image=render(p)
            except Exception:LOG.warning('Image failed; sending text fallback')
        for chat in chats:
            digest=hashlib.sha256(chat.encode()).hexdigest()[:24]
            if digest in event['done']:continue
            try:
                send(chat,p['title']+'\n'+p['subtitle'] if image is not None else text_payload(p),image)
                event['done'].append(digest);save_state(path,state)
            except Exception:LOG.error('Telegram delivery failed; pending for retry')
        if chats and len(event['done'])>=len(chats) and all(hashlib.sha256(c.encode()).hexdigest()[:24] in event['done'] for c in chats):
            del state['delivery'][key]
    save_state(path,state)

def rank_changes(state,ranks,now):
    day=now//DAYMS; sections=[]
    for market,v in ranks.items():
        old=state['ranks_v2'].get(market,{})
        if old.get('day')!=day:continue
        oldrank={x['symbol']:i+1 for i,x in enumerate(old.get('current',[]))}
        if not oldrank:continue
        rows=[]
        for i,x in enumerate(v['current'],1):
            sym=x['symbol'];change='신규 진입' if sym not in oldrank else f'{oldrank[sym]-i}계단 상승' if oldrank[sym]-i>=3 else None
            key=f'RANK:{market}:{sym}'
            if change and now//1000-state['cooldown'].get(key,0)>=COOLDOWN:
                rows.append((f'{sym}  {i}위',change+' / '+fm(x['change'])));state['cooldown'][key]=now//1000
        if rows:sections.append((market+'  TOP 10 순위 변화',rows))
    return sections

def make_events(state,ranks,results,meta,now,force=False):
    day=now//DAYMS
    # Prevent incomplete ranking snapshots from replacing successful ranking state.
    full=meta['daily_ready']==meta['daily_total'] and len(meta['markets'])==2
    if force or state['daily_v2']!=day:
        # Daily message only marked delivered/scheduled once complete enough; partial is transparently labelled.
        if meta['daily_ready']>0 or force:
            queue(state,f'DAILY:{day}',report_payload(ranks,results,meta,now,state),now,DAYMS)
            state['daily_v2']=day
    if full:
        changes=rank_changes(state,ranks,now)
        if changes:queue(state,f'RANK:{now//MS15}',{'title':'RANKING UPDATE','subtitle':'당일 TOP 10 변화','time':stamp(now),'sections':changes},now)
        for market,v in ranks.items(): state['ranks_v2'][market]={'day':day,'current':v['current']}
    for x in sorted(results,key=lambda r:(r['phase']=='ACTIVE',r['phase']=='SETUP',r['score']),reverse=True):
        kinds=([x['phase']] if x['phase'] else [])+(['VOL'] if x['score']>=ALERT else [])
        if not kinds:continue
        # Same-symbol spot/futures simultaneous alert: use market-specific keys for distinct prices.
        for kind in kinds:
            # One alert if both thresholds fire. New phase can bypass volatility cooldown.
            key=f"{x['market']}:{x['symbol']}:{kind}:{x['direction'] if kind=='VOL' else 'UP'}"
            eid=f"{key}:{x['bar']}"
            # preserve legacy 60m directional cooldown for spot signals
            legacy=state['cooldown'].get(x['symbol']+':'+x['direction'],0) if x['market']=='SPOT' and kind=='VOL' else 0
            last=max(state['cooldown'].get(key,0),legacy)
            duplicate=any(s.get('event_id')==eid or (s.get('bar')==x['bar'] and s.get('symbol')==x['symbol'] and s.get('market','SPOT')==x['market'] and s.get('kind','VOL')==kind and s.get('direction')==x['direction']) for s in state['signals'])
            if duplicate or now//1000-last<COOLDOWN:continue
            queue(state,eid,payload(x,now,kind),now)
            state['cooldown'][key]=now//1000
            if kind!='VOL' and x['score']>=ALERT:
                state['cooldown'][f"{x['market']}:{x['symbol']}:VOL:{x['direction']}"]=now//1000
            state['signals'].append({'event_id':eid,'kind':kind,'market':x['market'],'symbol':x['symbol'],'price':x['price'],'bar':x['bar'],'direction':'UP' if kind!='VOL' else x['direction'],'score':x['score'],'results':{}})
            break
    state['cooldown']={k:v for k,v in state['cooldown'].items() if now//1000-v<7*86400}
    state['signals']=[s for s in state['signals'] if now-s.get('bar',0)<30*DAYMS]

def performance(api,state,now,workers=8):
    pending=[]
    for i,s in enumerate(state['signals']):
        if not all(k in s for k in ('symbol','bar','price')) or not isinstance(s.get('results'),dict):continue
        for h in (1,4,24):
            if str(h) not in s['results'] and now>=s['bar']+h*3600_000 and now-s['bar']<30*DAYMS:
                pending.append((i,h))
    def one(ih):
        i,h=ih;s=state['signals'][i]; end=s['bar']+h*3600_000
        rows=fresh_bars(api.klines(s.get('market','SPOT'),s['symbol'],'15m',h*4,startTime=s['bar'],endTime=end-1),end,minimum=h*4)
        return {'return':pct(rows[-1][4],s['price']),'high':pct(max(float(r[2]) for r in rows),s['price']),'low':pct(min(float(r[3]) for r in rows),s['price'])}
    for (i,h),r in parallel(pending,one,workers).items():state['signals'][i]['results'][str(h)]=r

def performance_rows(state,now):
    out=[]
    for kind in ('VOL','SETUP','ACTIVE'):
        for h in ('1','4','24'):
            rr=[]
            for s in state['signals']:
                if s.get('kind','VOL')!=kind or now-s.get('bar',0)>=7*DAYMS:continue
                r=s.get('results',{}).get(h,{}).get('return')
                if r is not None:rr.append(r*(1 if s.get('direction')=='UP' else -1))
            if rr:out.append((f'{kind} {h}H / {len(rr)}건',f'방향 일치 {sum(v>0 for v in rr)/len(rr):.0%} · 평균 {st.mean(rr):+.2f}%'))
    return out or [('상태','성과 데이터 축적 중')]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe',nargs='+',help='live read-only symbol test (no Telegram/state write)')
    parser.add_argument('--dry-run',action='store_true',help='live scan, no delivery or state write')
    parser.add_argument('--state',default='state.json')
    parser.add_argument('--preview-dir',default=None)
    parser.add_argument('--sample-seconds',type=int,default=int(os.getenv('LIQ_SAMPLE_SECONDS','30')))
    parser.add_argument('--workers',type=int,default=12)
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    if not 0<=args.sample_seconds<=120 or not 1<=args.workers<=20:parser.error('sample 0-120; workers 1-20')
    path=Path(args.state);state=load_state(path);api=Api()
    now=int(time.time()*1000);dry=args.dry_run or bool(args.probe)
    # Server environment clock is used for UTC bins; GitHub syncs system time.
    chats=chat_ids()
    if not dry and (not chats or not os.getenv('TELEGRAM_BOT_TOKEN')):raise RuntimeError('set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID(S)')
    if not dry:dispatch(state,path,chats,now,image_only=os.getenv('IMAGE_ONLY','true').lower()!='false')
    results,ranks,meta=scan(api,state,now,probe=set(s.upper() for s in args.probe) if args.probe else None,workers=args.workers,sample_seconds=args.sample_seconds)
    if not args.probe:performance(api,state,now,args.workers)
    if dry:
        p=Path(args.preview_dir) if args.preview_dir else None
        if p:p.mkdir(parents=True,exist_ok=True)
        if args.probe:
            for x in results:
                kind=x['phase'] or 'VOL'; pp=payload(x,now,kind); pp['title']='LIVE DATA CHECK'; print(text_payload(pp))
                if p:render(pp).save(p/(x['market']+'-'+x['symbol']+'.png'))
            if not results:raise RuntimeError('no fresh probe candles')
        else:
            pp=report_payload(ranks,results,meta,now,state); print(text_payload(pp))
            if p:render(pp).save(p/'daily.png')
        print(json.dumps({'meta':meta,'results':results if args.probe else len(results)},ensure_ascii=False,allow_nan=False))
        return
    if int(time.time()*1000)-now>=MS15:
        save_state(path,state)
        raise RuntimeError('scan exceeded 15 minutes; cached data saved, stale alerts suppressed')
    make_events(state,ranks,results,meta,now,force=os.getenv('FORCE_REPORT','').lower()=='true')
    save_state(path,state);dispatch(state,path,chats,now,image_only=os.getenv('IMAGE_ONLY','true').lower()!='false')
    if state['delivery']:raise RuntimeError('some Telegram deliveries pending; retry later')
    if meta['analyzed']==0:raise RuntimeError('no fresh market data')

if __name__=='__main__':main()
