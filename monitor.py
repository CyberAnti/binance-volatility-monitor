import os, json, time, math, html, statistics as st
from datetime import datetime, timezone
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from pathlib import Path

SPOT='https://data-api.binance.vision'
FUT='https://fapi.binance.com'
STATE=Path('state.json')
MIN_VOLUME=5_000_000
ALERT=80

now=int(time.time())
day=now//86400
midnight=day*86400000

state=json.loads(STATE.read_text()) if STATE.exists() else {
    'day':None,
    'previous':[],
    'cooldown':{},
    'signals':[],
    'daily':None
}

def api(base,path,**params):
    url=base+path+('?' + urlencode(params) if params else '')
    with urlopen(Request(url,headers={'User-Agent':'BinanceIntelligence/1.0'}),timeout=20) as r:
        return json.load(r)

def send(msg):
    token=os.environ['TELEGRAM_BOT_TOKEN']
    chat=os.environ['TELEGRAM_CHAT_ID']
    data=urlencode({
        'chat_id':chat,
        'text':msg,
        'parse_mode':'HTML',
        'disable_web_page_preview':'true'
    }).encode()

    with urlopen(Request('https://api.telegram.org/bot'+token+'/sendMessage',data=data),timeout=20) as r:
        if not json.load(r).get('ok'):
            raise RuntimeError('Telegram failed')

def save():
    p=STATE.with_suffix('.tmp')
    p.write_text(json.dumps(state,ensure_ascii=False,indent=2))
    p.replace(STATE)

def pct(a,b):
    return (a/b-1)*100 if b else 0

def candles(symbol,interval='15m',limit=100,**kw):
    return api(
        SPOT,
        '/api/v3/klines',
        symbol=symbol,
        interval=interval,
        limit=limit,
        **kw
    )

def closed(rows):
    return [r for r in rows if int(r[6])<now*1000]

def rank(rows):
    return sorted(rows,key=lambda x:x['change'],reverse=True)[:10]

def scan():
    info=api(SPOT,'/api/v3/exchangeInfo')['symbols']

    allowed={
        x['symbol'] for x in info
        if x['status']=='TRADING'
        and x['quoteAsset']=='USDT'
        and x.get('isSpotTradingAllowed')
        and x['baseAsset'] not in {
            'USDC','FDUSD','TUSD','USDP',
            'DAI','EUR','EURI','USD1','USDE'
        }
    }

    tick=api(SPOT,'/api/v3/ticker/24hr')

    eligible=[
        x for x in tick
        if x['symbol'] in allowed
        and float(x['quoteVolume'])>=MIN_VOLUME
    ]

    daily=[]

    for i in range(0,len(eligible),20):
        try:
            daily+=api(
                SPOT,
                '/api/v3/ticker/tradingDay',
                symbols=json.dumps([
                    x['symbol'] for x in eligible[i:i+20]
                ],separators=(',',':')),
                timeZone='0'
            )
        except Exception as e:
            if hasattr(e,'read'):
                print(e.read().decode('utf-8'))
            raise

        time.sleep(0.2)

        )

    current=rank([
        {
            'symbol':x['symbol'],
            'change':float(x['priceChangePercent'])
        }
        for x in daily
    ])

    if state['day']!=day:
        previous=[]

        for symbol in sorted(allowed):
            rows=candles(
                symbol,
                '1d',
                1,
                startTime=midnight-86400000,
                endTime=midnight-1
            )

            if (
                rows
                and int(rows[0][0])==midnight-86400000
                and float(rows[0][7])>=MIN_VOLUME
            ):
                r=rows[0]
                previous.append({
                    'symbol':symbol,
                    'change':pct(float(r[4]),float(r[1]))
                })

            time.sleep(.08)

        state['previous']=rank(previous)
        state['day']=day
        save()

    return current

def analyze(symbol,futures):
    r=closed(candles(symbol))
    c=[float(x[4]) for x in r]
    v=[float(x[7]) for x in r]

    if len(c)<45:
        raise ValueError('insufficient candles')

    p=c[-1]
    m15=pct(p,c[-2])
    m60=pct(p,c[-5])
    vr=v[-1]/max(st.mean(v[-5:-1]),1)

    buy=float(r[-1][10])/max(v[-1],1)
    high=max(float(x[2]) for x in r[-21:-1])
    low=min(float(x[3]) for x in r[-21:-1])

    direction='UP' if m60>=0 else 'DOWN'

    widths=[
        4*st.pstdev(c[i-19:i+1])
        /max(st.mean(c[i-19:i+1]),1e-12)
        for i in range(19,len(c))
    ]

    expansion=widths[-1]/max(
        st.mean(widths[-9:-1]),1e-12
    )

    oi=None
    funding=None

    if symbol in futures:
        try:
            o=api(
                FUT,
                '/futures/data/openInterestHist',
                symbol=symbol,
                period='15m',
                limit=5
            )

            if len(o)>=5:
                oi=pct(
                    float(o[-1]['sumOpenInterest']),
                    float(o[0]['sumOpenInterest'])
                )

            funding=float(api(
                FUT,
                '/fapi/v1/premiumIndex',
                symbol=symbol
            )['lastFundingRate'])*100

        except Exception as e:
            print(symbol,'futures unavailable',type(e).__name__)

    score=min(25,vr/3*25)
    score+=min(20,max(abs(m15)/3,abs(m60)/5)*20)
    score+=min(20,max(0,oi or 0)/10*20)
    score+=min(15,max(0,expansion-1)/.5*15)
    score+=10 if (p>high or p<low) else 0
    score+=5 if (buy>=.65 or buy<=.35) else 0

    score+=5 if funding is not None and (
        (direction=='UP' and funding<=0)
        or (direction=='DOWN' and funding>=0)
    ) else 0

    return dict(
        symbol=symbol,
        price=p,
        score=round(score,1),
        direction=direction,
        m15=m15,
        m60=m60,
        vr=vr,
        oi=oi,
        funding=funding,
        buy=buy,
        expansion=expansion,
        bar=int(r[-1][6])+1
    )

def fmt(x):
    return 'N/A' if x is None else f'{x:+.3f}%'

def performance():
    for s in state['signals']:
        for h in (1,4,24):
            key=str(h)
            end=s['bar']+h*3600000

            if key in s['results'] or now*1000<end:
                continue

            try:
                r=closed(candles(
                    s['symbol'],
                    '15m',
                    h*4,
                    startTime=s['bar'],
                    endTime=end-1
                ))

                if (
                    len(r)!=h*4
                    or int(r[0][0])!=s['bar']
                    or int(r[-1][6])!=end-1
                ):
                    continue

                ret=pct(float(r[-1][4]),s['price'])

                hi=pct(
                    max(float(x[2]) for x in r),
                    s['price']
                )

                lo=pct(
                    min(float(x[3]) for x in r),
                    s['price']
                )

                s['results'][key]={
                    'return':ret,
                    'high':hi,
                    'low':lo
                }

                save()

            except Exception as e:
                print(
                    'performance',
                    s['symbol'],
                    type(e).__name__
                )

    state['signals']=[
        s for s in state['signals']
        if now*1000-s['bar']<30*86400000
    ]

def main():
    current=scan()
    futures=set()

    try:
        futures={
            x['symbol']
            for x in api(
                FUT,
                '/fapi/v1/exchangeInfo'
            )['symbols']
            if x['contractType']=='PERPETUAL'
            and x['status']=='TRADING'
            and x['quoteAsset']=='USDT'
        }

    except Exception as e:
        print('futures unavailable',type(e).__name__)

    results=[]

    for symbol in sorted({
        x['symbol']
        for x in current+state['previous']
    }):
        try:
            results.append(analyze(symbol,futures))

        except Exception as e:
            print(
                'analysis unavailable',
                symbol,
                type(e).__name__
            )

    performance()
    save()

    if state['daily']!=day:

        msg=[
            '<b>◆ BINANCE INTELLIGENCE V1.0</b>',
            'UTC day / KST 09:00 기준',
            '<b>전일 TOP 10</b>'
        ]

        msg += [
            f"{i+1}. {x['symbol']} {x['change']:+.2f}%"
            for i,x in enumerate(state['previous'])
        ]

        msg += ['<b>당일 TOP 10 (실행 시점)</b>']

        msg += [
            f"{i+1}. {x['symbol']} {x['change']:+.2f}%"
            for i,x in enumerate(current)
        ]

        msg += ['<b>변동성 점수 TOP 3</b>']

        msg += [
            f"{x['symbol']} {x['score']}/100 {x['direction']}"
            for x in sorted(
                results,
                key=lambda x:x['score'],
                reverse=True
            )[:3]
        ]

        for h in ('1','4','24'):

            rr=[
                (s,s['results'][h])
                for s in state['signals']
                if h in s['results']
                and now*1000-s['bar']<7*86400000
            ]

            if rr:
                signed=[
                    r['return']*(
                        1 if s['direction']=='UP' else -1
                    )
                    for s,r in rr
                ]

                msg.append(
                    f'{h}H 최근 7일 성과: '
                    f'n={len(rr)}, '
                    f'방향 일치 '
                    f'{sum(x>0 for x in signed)/len(rr):.0%}, '
                    f'방향조정 평균 {st.mean(signed):+.2f}%'
                )

        msg += [
            f'분석 성공 {len(results)}개 / '
            f'선물 시장 접근 {"OK" if futures else "N/A"}',
            '점수는 확률이 아님. 자동매매 없음.'
        ]

        send('\n'.join(msg))
        state['daily']=day
        save()

    for x in results:

        key=x['symbol']+':'+x['direction']

        if (
            x['score']<ALERT
            or now-state['cooldown'].get(key,0)<3600
        ):
            continue

        send(
            f"<b>⚡ VOLATILITY ALERT</b>\n"
            f"<b>{x['symbol']} | {x['direction']}</b>\n"
            f"점수 {x['score']}/100\n"
            f"종가 {x['price']:.8g}\n"
            f"15m {fmt(x['m15'])} | "
            f"1H {fmt(x['m60'])}\n"
            f"거래량 {x['vr']:.2f}배 | "
            f"OI {fmt(x['oi'])}\n"
            f"펀딩 {fmt(x['funding'])} | "
            f"매수체결 {x['buy']:.1%}\n"
            f"변동성 확장 {x['expansion']:.2f}배\n"
            f"확정 15분봉 기준 / 매매 신호 아님"
        )

        state['cooldown'][key]=now

        state['signals'].append({
            **x,
            'results':{}
        })

        save()

    state['cooldown']={
        k:v for k,v in state['cooldown'].items()
        if now-v<86400*7
    }

    save()

if __name__=='__main__':
    main()
