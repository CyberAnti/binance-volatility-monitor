"""Historical read-only replay. Uses settled funding as-of bar (not live rate snapshot).
No liquidation snapshots or reconstructed funding delta. No execution simulation.
"""
import argparse,json
from datetime import datetime,timezone
import monitor as m

def ms(s):return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()*1000)

def run(symbol,start,end):
    api=m.Api(); start,end=ms(start),ms(end)
    if end<=start or end-start>4*m.DAYMS:raise ValueError('Replay interval must be 1 bar to 4 days UTC')
    # Prior 96 bars for rolling turnover, 7 days of completed daily volume.
    first=start-96*m.MS15
    bars=api.klines('FUT',symbol,'15m',500,startTime=first,endTime=end-1)
    oi=api.get('FUT','/futures/data/openInterestHist',symbol=symbol,period='15m',limit=500,startTime=start-5*m.MS15,endTime=end)
    ls=api.get('FUT','/futures/data/globalLongShortAccountRatio',symbol=symbol,period='15m',limit=500,startTime=start-5*m.MS15,endTime=end)
    funding=api.get('FUT','/fapi/v1/fundingRate',symbol=symbol,limit=1000,startTime=start-48*3600_000,endTime=end)
    daily=api.klines('FUT',symbol,'1d',15,startTime=(start//m.DAYMS-7)*m.DAYMS,endTime=end)
    byday={int(x[0]):float(x[7]) for x in daily}
    output=[]
    for bar in range(start+m.MS15,end+1,m.MS15):
        try:x=m.technical(bars,bar)
        except ValueError:continue
        a,b,c,d=m.period_metrics(oi,bar,'sumOpenInterest');sh,sh15,sh60,sh75=m.period_metrics(ls,bar,'shortAccount')
        prior=[v for v in (sh15,sh60,sh75) if v is not None]
        frs=[r for r in funding if int(r['fundingTime'])<=bar]
        rate=float(max(frs,key=lambda r:int(r['fundingTime']))['fundingRate'])*100 if frs else None
        day=bar//m.DAYMS*m.DAYMS; vols=[byday.get(day-i*m.DAYMS) for i in range(1,8)]
        closed=m.fresh_bars(bars,bar,minimum=1); v24=sum(float(r[7]) for r in closed[-96:]) if len(closed)>=96 else None
        v7=m.ratio(v24,sum(vols)/7) if None not in vols else None
        x.update(oi15=m.pct(a,b),oi60=m.pct(a,c),short=sh,prior_short=max(prior) if prior else None,
                 short60pp=(sh-sh60)*100 if sh is not None and sh60 is not None else None,
                 funding=rate,vol7=v7,fs_ratio=None)
        x.update(m.squeeze(x));x['score']=m.volatility_score(x,True)
        output.append({'bar':m.stamp(bar),'price':x['price'],'volatility':x['score'],'setup':x['setup'],'active':x['active'],'phase':x['phase'],'oi60':x['oi60'],'short':x['short'],'funding_settled':rate})
    return {'symbol':symbol,'start_utc':datetime.fromtimestamp(start/1000,timezone.utc).isoformat(),'end_utc':datetime.fromtimestamp(end/1000,timezone.utc).isoformat(),
            'method':'Historical candles, OI, account ratio; settled funding as-of bar proxy. No historical force-order snapshot, no funding delta, no spot ratio. Not identical to live scanner.',
            'bars':len(output),'phase_counts':{phase:sum(x['phase']==phase for x in output) for phase in ('SETUP','ACTIVE')},
            'volatility_80_count':sum(x['volatility']>=80 for x in output),
            'first_phase':next((x for x in output if x['phase']),None),'signals':[x for x in output if x['phase'] or x['volatility']>=80]}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('symbol');p.add_argument('start_utc');p.add_argument('end_utc')
    args=p.parse_args();print(json.dumps(run(args.symbol.upper(),args.start_utc,args.end_utc),ensure_ascii=False,indent=2,allow_nan=False))
