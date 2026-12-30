import tempfile, unittest, time, json
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import monitor as m

BAR=1_798_596_900_000
NOW=BAR+240_000
DAY=NOW//m.DAYMS*m.DAYMS

def bars(price=1.0,shock=1.06,vr=4.0,missing=False):
    out=[]
    for i in range(60):
        t=BAR-(60-i)*m.MS15
        p=price*(1+i*.0001) if i<59 else price*shock
        v=100_000 if i<59 else 100_000*vr
        out.append([t,str(p*.99),str(p*1.001),str(p*.98),str(p),'100',t+m.MS15-1,str(v),100,'50',str(v*.68),'0'])
    if missing:out.pop(-4)
    return out

def event(side='BUY',st=1,qty='12',price='3'):
    return {'e':'forceOrder','st':st,'o':{'s':'MAGMAUSDT','S':side,'q':'100','z':qty,'ap':price,'T':NOW,'X':'FILLED'}}

def setup_row(**kw):
    x={'symbol':'MAGMAUSDT','market':'FUT','price':1.2,'direction':'UP','score':95.,'m15':3.,'m60':6.,'m4h':8.,
       'vr':4.,'buy':.72,'expansion':2.,'breakout':True,'rsi':80.,'atr':3.,'bar':BAR,
       'oi15':7.,'oi60':20.,'short':.81,'short15pp':4.,'short60pp':12.,'prior_short':.72,
       'funding':-.15,'funding_delta':-.05,'vol7':20.,'fs_ratio':12.,'volume24':600_000_000,'liq':None,'liq_ok':True,'liq_seconds':30}
    x.update(kw);x.update(m.squeeze(x));return x

class Metrics(unittest.TestCase):
    def test_closed_candles(self):
        r=bars();r.append([BAR,'1','1','1','99','0',BAR+m.MS15-1,'0',0,'0','0'])
        x=m.technical(r,BAR)
        self.assertAlmostEqual(x['price'],1.06);self.assertEqual(x['vr'],4);self.assertEqual(x['bar'],BAR)
    def test_missing_candles_rejected(self):
        with self.assertRaises(ValueError):m.technical(bars(missing=True),BAR)
        with self.assertRaises(ValueError):m.technical(bars()[:-1],BAR)
    def test_missing_not_zero(self):
        self.assertIsNone(m.ratio(12,0)); self.assertIsNone(m.pct(5,None));self.assertIsNone(m.num('nan'))
    def test_setup_and_active(self):
        x=setup_row();self.assertEqual(x['phase'],'SETUP');self.assertGreaterEqual(x['setup'],70)
        y=setup_row(oi15=-8,oi60=-12,prior_short=.84,short=.65,short60pp=-19,funding=.05,m15=6,m60=12)
        self.assertEqual(y['phase'],'ACTIVE');self.assertGreaterEqual(y['active'],70)
    def test_ordinary_pump_not_squeeze(self):
        self.assertIsNone(setup_row(short=.47,prior_short=.49,funding=.15)['phase'])
    def test_falling_market_not_active(self):
        self.assertIsNone(setup_row(m15=-8,m60=-12,oi15=-10,oi60=-15)['phase'])
    def test_missing_derivatives_no_squeeze(self):
        self.assertIsNone(setup_row(oi60=None)['phase'])
    def test_scores_bounds(self):
        for x in (setup_row(),setup_row(vr=100,oi60=100,expansion=10,buy=1)):
            self.assertTrue(0<=m.volatility_score(x,True)<=100)
            self.assertTrue(0<=m.volatility_score(x,False)<=100)
            self.assertTrue(0<=x['setup']<=100)
    def test_exact_oi_timestamps(self):
        rows=[{'timestamp':BAR-i*m.MS15,'sumOpenInterest':100-i} for i in range(6)]
        a,b,c,d=m.period_metrics(rows,BAR,'sumOpenInterest')
        self.assertEqual((a,b,c,d),(100,99,96,95))
        self.assertIsNone(m.period_metrics(rows[1:],BAR,'sumOpenInterest')[0])
    def test_funding_pp(self):
        p={'rate':-.02,'time':NOW-m.MS15,'next':NOW+999999};c={'rate':-.08,'time':NOW,'next':p['next']}
        self.assertAlmostEqual(m.funding_change(c,p),-.06)
        self.assertIsNone(m.funding_change({**c,'next':1},p))
        self.assertIsNone(m.funding_change(c,{**p,'time':NOW-4*m.MS15}))
    def test_liquidation_semantics(self):
        self.assertEqual(m.liq_event(event())[:3],('MAGMAUSDT','short',36))
        self.assertEqual(m.liq_event(event('SELL'))[1],'long')
        self.assertIsNone(m.liq_event(event(st=2)));self.assertIsNone(m.liq_event(event(qty='0')))
        self.assertEqual(m.liq_event({'data':event()})[2],36)
    def test_liq_dedup(self):
        class Socket:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def recv(self,timeout):
                if not hasattr(self,'done'):
                    self.done=True;return json.dumps([event(),event(),event('SELL')])
                time.sleep(timeout);raise TimeoutError
        o=m.liquidations(.01,connect=lambda *a,**k:Socket())
        self.assertTrue(o['ok']);self.assertEqual(o['data']['MAGMAUSDT']['short'],36);self.assertEqual(o['data']['MAGMAUSDT']['long'],36)
    def test_liq_failure(self):
        def broken(*a,**k):raise OSError()
        o=m.liquidations(1,connect=broken);self.assertFalse(o['ok']);self.assertEqual(o['data'],{})
    def test_chat_ids(self):
        self.assertEqual(m.chat_ids({'TELEGRAM_CHAT_ID':'-10012','TELEGRAM_CHAT_IDS':'[-10012, 1234]; @group'}),['-10012','1234','@group'])
    def test_futures_crypto_only(self):
        a={'status':'TRADING','quoteAsset':'USDT','baseAsset':'MAGMA','symbol':'MAGMAUSDT','contractType':'PERPETUAL','underlyingType':'COIN'}
        self.assertEqual(m.allowed_assets([a,{**a,'symbol':'STOCKUSDT','underlyingType':'EQUITY'}],'FUT'),{'MAGMAUSDT'})

class StateAndDelivery(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'state.json';self.s=m.load_state(self.path)
        self.meta={'eligible':1,'analyzed':1,'deriv_candidates':1,'deriv_valid':1,'markets':['SPOT','FUT'],'daily_total':2,'daily_ready':2,'liq_ok':True,'liq_seconds':30}
        self.s['daily_v2']=NOW//m.DAYMS
    def tearDown(self):self.temp.cleanup()
    def test_legacy_migration(self):
        self.path.write_text('{"cooldown":{"old":123},"signals":[],"daily":1}')
        s=m.load_state(self.path);self.assertEqual(s['cooldown']['old'],123);self.assertIn('daily_cache',s)
    def test_corrupt_state_not_overwritten(self):
        self.path.write_text('invalid')
        with self.assertRaises(ValueError):m.load_state(self.path)
        self.assertEqual(self.path.read_text(),'invalid')
    def test_dedupe_and_upgrade(self):
        x=setup_row();m.make_events(self.s,{},[x],self.meta,NOW);self.assertEqual(len(self.s['signals']),1)
        m.make_events(self.s,{},[x],self.meta,NOW+1000);self.assertEqual(len(self.s['signals']),1)
        y=setup_row(oi15=-8,oi60=-12,prior_short=.84,short=.65,short60pp=-19,funding=.05,m15=6,m60=12,bar=BAR+m.MS15)
        m.make_events(self.s,{},[y],self.meta,NOW+m.MS15)
        self.assertEqual([s['kind'] for s in self.s['signals']],['SETUP','ACTIVE'])
    def test_partial_delivery_retry(self):
        m.queue(self.s,'id',m.payload(setup_row(),NOW,'SETUP'),NOW);calls=[]
        def send(chat,*_):
            calls.append(chat)
            if chat=='2':raise RuntimeError('failed')
        m.dispatch(self.s,self.path,['1','2'],NOW,send,image_only=False)
        self.assertEqual(calls,['1','2']);self.assertIn('id',self.s['delivery'])
        s=m.load_state(self.path);m.dispatch(s,self.path,['1','2'],NOW+1000,lambda chat,*_:calls.append(chat),image_only=False)
        self.assertEqual(calls,['1','2','2']);self.assertEqual(s['delivery'],{})
        self.assertNotIn('token',self.path.read_text())
    def test_rank_partial_does_not_replace(self):
        self.s['ranks_v2']={'SPOT':{'day':NOW//m.DAYMS,'current':[{'symbol':'ABC','change':1}]}}
        m.make_events(self.s,{'SPOT':{'current':[],'previous':[]}},[],{**self.meta,'daily_ready':1},NOW)
        self.assertEqual(self.s['ranks_v2']['SPOT']['current'][0]['symbol'],'ABC')
    def test_image_dimensions(self):
        p=m.payload(setup_row(),NOW,'SETUP');im=m.render(p)
        self.assertEqual(im.mode,'RGB');self.assertLessEqual(sum(im.size),9900);self.assertGreater(im.height,1000)

class FakeApi:
    calls=0;errors=0
    def get(self,market,path,**params):
        sym='MAGMAUSDT' if market=='FUT' else 'BTCUSDT'
        if path.endswith('exchangeInfo'):
            return {'symbols':[{'symbol':sym,'baseAsset':sym[:-4],'quoteAsset':'USDT','status':'TRADING','isSpotTradingAllowed':True,'contractType':'PERPETUAL','underlyingType':'COIN'}]}
        if path.endswith('ticker/24hr'):return [{'symbol':sym,'lastPrice':'1.2','quoteVolume':'100000000'}]
        if path.endswith('premiumIndex'):return [{'symbol':'MAGMAUSDT','lastFundingRate':'-0.002','time':NOW,'nextFundingTime':NOW+3600000}]
        if path.endswith('openInterestHist'):return [{'timestamp':BAR-i*m.MS15,'sumOpenInterest':str(120-5*i)} for i in range(8)]
        if path.endswith('globalLongShortAccountRatio'):return [{'timestamp':BAR-i*m.MS15,'shortAccount':'.81'} for i in range(8)]
        raise AssertionError(path)
    def klines(self,market,symbol,interval,limit,**kw):
        if interval=='15m':return bars()
        return [[DAY-i*m.DAYMS,'1','2','.5','1.1','0',DAY-(i-1)*m.DAYMS-1,'10000000',0,'0','0'] for i in range(8)]

class Integration(unittest.TestCase):
    @patch.object(m,'liquidations',return_value={'ok':True,'seconds':30,'data':{'MAGMAUSDT':{'short':123456,'long':50,'events':2}}})
    def test_full_mock_scan(self,liq):
        with tempfile.TemporaryDirectory() as td:
            s=m.load_state(Path(td)/'state.json')
            result,ranks,meta=m.scan(FakeApi(),s,NOW,workers=2)
            self.assertEqual(len(result),2);self.assertEqual(meta['daily_ready'],2)
            x=next(x for x in result if x['market']=='FUT')
            self.assertEqual(x['phase'],'SETUP');self.assertEqual(x['liq']['short'],123456)
            self.assertIsNone(x['fs_ratio']);self.assertEqual(x['vol7'],10)
            self.assertEqual(ranks['FUT']['previous'][0]['symbol'],'MAGMAUSDT')
            m.make_events(s,ranks,result,meta,NOW)
            self.assertTrue(any('SETUP' in k for k in s['delivery']))
            self.assertTrue(any('DAILY' in k for k in s['delivery']))
    def test_independent_metric_failure(self):
        class Broken(FakeApi):
            def get(self,market,path,**params):
                if path.endswith('openInterestHist'):raise OSError()
                return super().get(market,path,**params)
        x=m.market_metrics(Broken(),'MAGMAUSDT',BAR,{'MAGMAUSDT':{'rate':-.15,'time':NOW,'next':NOW+300000}}, {},NOW)
        self.assertIsNone(x['oi60']);self.assertEqual(x['short'],.81);self.assertEqual(x['funding'],-.15)
    @patch.object(m,'urlopen',side_effect=HTTPError('https://example.com',429,'rate limit',{},None))
    def test_rate_limit_circuit(self,request):
        api=m.Api(pace=0)
        with self.assertRaises(HTTPError):api.get('FUT','/fapi/v1/time')
        with self.assertRaises(RuntimeError):api.get('FUT','/fapi/v1/time')
        self.assertEqual(request.call_count,1)


class ExtraTests(unittest.TestCase):
    def test_daily_missing_baseline(self):
        class Missing(FakeApi):
            def klines(self,*args,**kwargs):
                return super().klines(*args,**kwargs)[:-1]
        d=m.daily_data(Missing(),('FUT','MAGMAUSDT'),NOW)
        self.assertIsNone(d['avg7'])
        self.assertIsNotNone(d['prev_change'])
    def test_performance_closed_horizon(self):
        class Perf:
            def klines(self,market,symbol,interval,limit,**kw):
                self.market=market
                start=kw['startTime']
                return [[start+i*m.MS15,'1','1.25','.9','1.1','10',start+(i+1)*m.MS15-1,'100',1,'5','50'] for i in range(limit)]
        api=Perf();state={'signals':[{'symbol':'MAGMAUSDT','market':'FUT','bar':BAR,'price':1,'direction':'UP','results':{}}]}
        m.performance(api,state,BAR+3600_000,workers=1)
        self.assertAlmostEqual(state['signals'][0]['results']['1']['return'],10)
        self.assertNotIn('4',state['signals'][0]['results']);self.assertEqual(api.market,'FUT')
    def test_previous_day_own_turnover_filter(self):
        u={'FUT':{'symbols':{'ABCUSDT'},'ticks':{'ABCUSDT':{'lastPrice':'2','quoteVolume':'1000'}}}}
        cache={'FUT:ABCUSDT':{'day':DAY,'open':1,'prev_change':25,'prev_volume':6_000_000}}
        r=m.rank_markets(u,cache,DAY,5_000_000)
        self.assertEqual(r['FUT']['current'],[])
        self.assertEqual(r['FUT']['previous'][0]['symbol'],'ABCUSDT')
    def test_60min_cooldown_across_bars(self):
        with tempfile.TemporaryDirectory() as td:
            s=m.load_state(Path(td)/'state.json');s['daily_v2']=NOW//m.DAYMS
            meta={'daily_ready':0,'daily_total':1,'markets':['FUT']}
            x=setup_row()
            m.make_events(s,{},[x],meta,NOW)
            m.make_events(s,{},[setup_row(bar=BAR+m.MS15)],meta,NOW+m.MS15)
            self.assertEqual(len(s['signals']),1)
            m.make_events(s,{},[setup_row(bar=BAR+4*m.MS15)],meta,NOW+4*m.MS15)
            self.assertEqual(len(s['signals']),2)
    def test_bstocks_filter_does_not_exclude_bnb(self):
        make=lambda base:{'symbol':base+'USDT','status':'TRADING','quoteAsset':'USDT','baseAsset':base,'isSpotTradingAllowed':True}
        self.assertEqual(m.allowed_assets([make('SOXLB'),make('SOXSB'),make('NVDAB'),make('BNB')],'SPOT'),{'BNBUSDT'})
    def test_delivery_expiration(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'state.json';s=m.load_state(path)
            m.queue(s,'id',m.payload(setup_row(),NOW,'SETUP'),NOW,ttl=1)
            m.dispatch(s,path,['1'],NOW+100,send=lambda *a: self.fail('expired message'),image_only=False)
            self.assertEqual(s['delivery'],{})

if __name__=='__main__':unittest.main()
