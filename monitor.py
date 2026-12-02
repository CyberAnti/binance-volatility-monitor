import os
import json
import time
import math
import statistics as st
from datetime import datetime, timezone, timedelta
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from urllib.error import HTTPError
from pathlib import Path

# ==========================================
# BINANCE INTELLIGENCE V1.1
# ==========================================

SPOT = 'https://data-api.binance.vision'
FUT = 'https://fapi.binance.com'

STATE = Path('state.json')

MIN_VOLUME = 5_000_000
ALERT = 80
COOLDOWN = 3600
TOP_N = 10

NOW = int(time.time())
DAY = NOW // 86400
MIDNIGHT = DAY * 86400000

KST = timezone(timedelta(hours=9))

EXCLUDED = {
    'USDC', 'FDUSD', 'TUSD', 'USDP',
    'DAI', 'EUR', 'EURI', 'USD1',
    'USDE', 'USDS', 'PYUSD', 'BUSD',
    'SOXL', 'SOXS', 'NBIS', 'ANTB',
    'INTC', 'AAPL', 'TSLA', 'NVDA',
    'MSFT', 'AMZN', 'META', 'GOOG',
    'GOOGL', 'MSTR', 'COIN', 'SPY',
    'QQQ', 'TQQQ', 'SQQQ', 'HOOD',
    'PLTR', 'AMD', 'NFLX', 'BABA',
    'GLD', 'SLV', 'CRCL', 'BMNR',
    'MARA', 'RIOT', 'IBIT', 'ETHA',
    'KORU', 'XAUT', 'PAXG'
}

state = (
    json.loads(STATE.read_text())
    if STATE.exists()
    else {}
)

defaults = {
    'day': None,
    'previous': [],
    'current': [],
    'current_day': None,
    'cooldown': {},
    'signals': [],
    'daily': None,
    'version': None
}

for key, value in defaults.items():
    state.setdefault(key, value)


# ==========================================
# BASIC FUNCTIONS
# ==========================================

def api(base, path, **params):
    url = base + path

    if params:
        url += '?' + urlencode(params)

    req = Request(
        url,
        headers={
            'User-Agent': 'BinanceIntelligence/1.1'
        }
    )

    try:
        with urlopen(req, timeout=20) as r:
            return json.load(r)

    except HTTPError as e:
        detail = e.read().decode(
            'utf-8', errors='replace'
        )

        print(
            f'API ERROR {e.code}: '
            f'{path} {detail[:300]}'
        )

        raise


def send(message):
    token = os.environ['TELEGRAM_BOT_TOKEN']
    chat = os.environ['TELEGRAM_CHAT_ID']

    data = urlencode({
        'chat_id': chat,
        'text': message,
        'parse_mode': 'HTML',
        'disable_web_page_preview': 'true'
    }).encode()

    url = (
        'https://api.telegram.org/bot'
        + token
        + '/sendMessage'
    )

    try:
        with urlopen(
            Request(url, data=data),
            timeout=20
        ) as r:

            if not json.load(r).get('ok'):
                raise RuntimeError(
                    'Telegram send failed'
                )

    except Exception:
        raise RuntimeError(
            'Telegram send failed. Check secrets.'
        ) from None


def save():
    temp = STATE.with_suffix('.tmp')

    temp.write_text(
        json.dumps(
            state,
            ensure_ascii=False,
            indent=2
        )
    )

    temp.replace(STATE)


def pct(a, b):
    return (a / b - 1) * 100 if b else 0


def clamp(value, maximum):
    return max(0, min(maximum, value))


def fmt(value):
    if value is None:
        return 'N/A'

    return f'{value:+.2f}%'


def timestamp():
    return datetime.now(KST).strftime(
        '%Y-%m-%d %H:%M KST'
    )


def bar(score):
    filled = min(10, int(score / 10))
    return '■' * filled + '□' * (10 - filled)


def coin_name(symbol):
    if symbol.endswith('USDT'):
        return symbol[:-4]

    return symbol


def candles(
    symbol,
    interval='15m',
    limit=100,
    **kwargs
):
    return api(
        SPOT,
        '/api/v3/klines',
        symbol=symbol,
        interval=interval,
        limit=limit,
        **kwargs
    )


def closed(rows):
    return [
        r for r in rows
        if int(r[6]) < NOW * 1000
    ]


def rank(rows):
    return sorted(
        rows,
        key=lambda x: x['change'],
        reverse=True
    )[:TOP_N]


# ==========================================
# MARKET SCANNER
# ==========================================

def scan():

    info = api(
        SPOT,
        '/api/v3/exchangeInfo'
    )['symbols']

    allowed = {
        x['symbol']
        for x in info
        if x['status'] == 'TRADING'
        and x['quoteAsset'] == 'USDT'
        and x.get('isSpotTradingAllowed')
        and x['baseAsset'] not in EXCLUDED
    }

    tick = api(
        SPOT,
        '/api/v3/ticker/24hr'
    )

    eligible = [
        x for x in tick
        if x['symbol'] in allowed
        and float(x['quoteVolume']) >= MIN_VOLUME
    ]

    daily = []

    for i in range(0, len(eligible), 20):

        symbols = [
            x['symbol']
            for x in eligible[i:i + 20]
        ]

        daily += api(
            SPOT,
            '/api/v3/ticker/tradingDay',
            symbols=json.dumps(
                symbols,
                separators=(',', ':')
            ),
            timeZone='0'
        )

        time.sleep(0.2)

    current = rank([
        {
            'symbol': x['symbol'],
            'change': float(
                x['priceChangePercent']
            )
        }
        for x in daily
    ])

    # Refresh yesterday's ranking once daily.
    # Also refresh once after upgrading.

    if (
        state['day'] != DAY
        or state['version'] != '1.1'
    ):

        previous = []

        for symbol in sorted(allowed):

            rows = candles(
                symbol,
                '1d',
                1,
                startTime=MIDNIGHT - 86400000,
                endTime=MIDNIGHT - 1
            )

            if (
                rows
                and int(rows[0][0])
                == MIDNIGHT - 86400000
                and float(rows[0][7])
                >= MIN_VOLUME
            ):

                r = rows[0]

                previous.append({
                    'symbol': symbol,
                    'change': pct(
                        float(r[4]),
                        float(r[1])
                    )
                })

            time.sleep(0.08)

        state['previous'] = rank(previous)
        state['day'] = DAY
        state['version'] = '1.1'

        save()

    return current


# ==========================================
# TECHNICAL INDICATORS
# ==========================================

def rsi(values, period=14):

    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    if len(changes) < period:
        return None

    gains = [
        max(x, 0)
        for x in changes
    ]

    losses = [
        max(-x, 0)
        for x in changes
    ]

    avg_gain = st.mean(gains[:period])
    avg_loss = st.mean(losses[:period])

    for i in range(period, len(changes)):

        avg_gain = (
            avg_gain * (period - 1)
            + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1)
            + losses[i]
        ) / period

    if avg_loss == 0:
        return 100 if avg_gain > 0 else 50

    return 100 - 100 / (
        1 + avg_gain / avg_loss
    )


def atr(rows, period=14):

    tr = []

    for i in range(1, len(rows)):

        high = float(rows[i][2])
        low = float(rows[i][3])
        prev = float(rows[i - 1][4])

        tr.append(max(
            high - low,
            abs(high - prev),
            abs(low - prev)
        ))

    if len(tr) < period:
        return None

    value = st.mean(tr[:period])

    for x in tr[period:]:
        value = (
            value * (period - 1) + x
        ) / period

    return value


def btc_market():

    try:
        rows = closed(
            candles('BTCUSDT', '15m', 100)
        )

        c = [float(x[4]) for x in rows]

        m15 = pct(c[-1], c[-2])
        m60 = pct(c[-1], c[-5])
        m4h = pct(c[-1], c[-17])

        if m60 <= -1.5:
            label = '🔴 시장 하락 주의'

        elif m60 >= 1.5:
            label = '🟢 시장 상승 우세'

        else:
            label = '⚪ 시장 중립'

        return {
            'price': c[-1],
            'm15': m15,
            'm60': m60,
            'm4h': m4h,
            'label': label
        }

    except Exception as e:

        print(
            'BTC unavailable',
            type(e).__name__
        )

        return None


# ==========================================
# FUTURES DATA
# ==========================================

def futures_symbols():

    try:

        info = api(
            FUT,
            '/fapi/v1/exchangeInfo'
        )

        symbols = {
            x['symbol']
            for x in info['symbols']
            if x['contractType'] == 'PERPETUAL'
            and x['status'] == 'TRADING'
            and x['quoteAsset'] == 'USDT'
        }

        print(
            'Futures market connected:',
            len(symbols)
        )

        return symbols

    except Exception as e:

        print(
            'Futures unavailable:',
            type(e).__name__
        )

        return set()


def futures_data(symbol, futures):

    if symbol not in futures:
        return None, None

    oi = None
    funding = None

    try:

        rows = api(
            FUT,
            '/futures/data/openInterestHist',
            symbol=symbol,
            period='15m',
            limit=5
        )

        if len(rows) >= 5:

            rows = sorted(
                rows,
                key=lambda x: int(x['timestamp'])
            )

            age = (
                NOW * 1000
                - int(rows[-1]['timestamp'])
            )

            if 0 <= age <= 1800000:

                oi = pct(
                    float(
                        rows[-1]['sumOpenInterest']
                    ),
                    float(
                        rows[0]['sumOpenInterest']
                    )
                )

        data = api(
            FUT,
            '/fapi/v1/premiumIndex',
            symbol=symbol
        )

        funding = float(
            data['lastFundingRate']
        ) * 100

    except Exception as e:

        print(
            symbol,
            'Futures data unavailable',
            type(e).__name__
        )

    return oi, funding


# ==========================================
# VOLATILITY SCORING
# ==========================================

def analyze(symbol, futures):

    rows = closed(candles(symbol))

    if len(rows) < 45:
        raise ValueError(
            'Insufficient candle data'
        )

    c = [float(x[4]) for x in rows]
    v = [float(x[7]) for x in rows]

    price = c[-1]

    m15 = pct(price, c[-2])
    m60 = pct(price, c[-5])

    vr = v[-1] / max(
        st.mean(v[-5:-1]), 1
    )

    buy = float(rows[-1][10]) / max(
        v[-1], 1
    )

    high = max(
        float(x[2])
        for x in rows[-21:-1]
    )

    low = min(
        float(x[3])
        for x in rows[-21:-1]
    )

    direction = (
        'UP' if m60 >= 0 else 'DOWN'
    )

    if price > high:
        direction = 'UP'

    elif price < low:
        direction = 'DOWN'

    widths = [
        4 * st.pstdev(c[i - 19:i + 1])
        / max(
            st.mean(c[i - 19:i + 1]),
            1e-12
        )
        for i in range(19, len(c))
    ]

    expansion = widths[-1] / max(
        st.mean(widths[-9:-1]),
        1e-12
    )

    atr_value = atr(rows)

    atr_pct = (
        atr_value / price * 100
        if atr_value is not None
        else None
    )

    rsi_value = rsi(c)

    oi, funding = futures_data(
        symbol, futures
    )

    volume_factor = clamp(vr / 3, 1)

    momentum_factor = clamp(
        max(
            abs(m15) / 3,
            abs(m60) / 5
        ),
        1
    )

    volatility_factor = clamp(
        (expansion - 1) / 0.5,
        1
    )

    breakout_factor = (
        1 if price > high or price < low
        else 0
    )

    if direction == 'UP':
        pressure = clamp(
            (buy - 0.5) / 0.15, 1
        )

    else:
        pressure = clamp(
            (0.5 - buy) / 0.15, 1
        )

    if oi is not None and funding is not None:

        mode = 'COMBINED'

        oi_factor = clamp(oi / 10, 1)

        funding_factor = 1 if (
            direction == 'UP'
            and funding <= 0
        ) or (
            direction == 'DOWN'
            and funding >= 0
        ) else 0

        score = (
            volume_factor * 25
            + momentum_factor * 20
            + oi_factor * 20
            + volatility_factor * 15
            + breakout_factor * 10
            + pressure * 5
            + funding_factor * 5
        )

    else:

        mode = 'SPOT'

        score = (
            volume_factor * 30
            + momentum_factor * 25
            + volatility_factor * 20
            + breakout_factor * 15
            + pressure * 10
        )

    tags = []

    if vr >= 3:
        tags.append('거래량 급증')

    if price > high:
        tags.append('고점 돌파')

    elif price < low:
        tags.append('저점 이탈')

    if expansion >= 1.5:
        tags.append('변동성 확장')

    if rsi_value is not None:

        if rsi_value >= 75:
            tags.append('RSI 과열 주의')

        elif rsi_value <= 25:
            tags.append('RSI 과매도')

    if oi is not None and oi >= 10:
        tags.append('OI 급증')

    if (
        oi is not None
        and funding is not None
        and oi >= 10
        and funding < 0
        and m15 > 0
    ):
        tags.append('숏 스퀴즈 후보')

    if (
        funding is not None
        and funding >= 0.05
    ):
        tags.append('양의 펀딩 과열 주의')

    return {
        'symbol': symbol,
        'price': price,
        'score': round(score, 1),
        'mode': mode,
        'direction': direction,
        'm15': m15,
        'm60': m60,
        'vr': vr,
        'oi': oi,
        'funding': funding,
        'buy': buy,
        'expansion': expansion,
        'rsi': rsi_value,
        'atr': atr_pct,
        'tags': tags,
        'bar': int(rows[-1][6]) + 1
    }


# ==========================================
# SIGNAL PERFORMANCE
# ==========================================

def performance():

    for s in state['signals']:

        s.setdefault('results', {})
        s.setdefault('mode', 'LEGACY')

        for h in (1, 4, 24):

            key = str(h)

            end = s['bar'] + h * 3600000

            if key in s['results']:
                continue

            if NOW * 1000 < end:
                continue

            try:

                rows = closed(candles(
                    s['symbol'],
                    '15m',
                    h * 4,
                    startTime=s['bar'],
                    endTime=end - 1
                ))

                if (
                    len(rows) != h * 4
                    or int(rows[0][0]) != s['bar']
                    or int(rows[-1][6]) != end - 1
                ):
                    continue

                ret = pct(
                    float(rows[-1][4]),
                    s['price']
                )

                hi = pct(
                    max(
                        float(x[2])
                        for x in rows
                    ),
                    s['price']
                )

                lo = pct(
                    min(
                        float(x[3])
                        for x in rows
                    ),
                    s['price']
                )

                s['results'][key] = {
                    'return': ret,
                    'high': hi,
                    'low': lo
                }

                save()

            except Exception as e:

                print(
                    'Performance unavailable',
                    s['symbol'],
                    type(e).__name__
                )

    state['signals'] = [
        s for s in state['signals']
        if NOW * 1000 - s['bar']
        < 30 * 86400000
    ]


def performance_lines():

    lines = []

    for mode in (
        'COMBINED', 'SPOT', 'LEGACY'
    ):

        for h in ('1', '4', '24'):

            rr = [
                (s, s['results'][h])
                for s in state['signals']
                if h in s['results']
                and s.get('mode') == mode
                and NOW * 1000 - s['bar']
                < 7 * 86400000
            ]

            if not rr:
                continue

            signed = [
                r['return'] * (
                    1 if s['direction'] == 'UP'
                    else -1
                )
                for s, r in rr
            ]

            hit = sum(
                x > 0 for x in signed
            ) / len(signed)

            lines.append(
                f'{mode} {h}H | '
                f'{len(rr)}건 | '
                f'방향 일치 {hit:.0%} | '
                f'평균 {st.mean(signed):+.2f}%'
            )

    if not lines:
        lines.append(
            '성과 데이터 축적 중'
        )

    return lines


# ==========================================
# RANKING CHANGE
# ==========================================

def ranking_changes(current):

    old = state['current']

    if state['current_day'] != DAY:
        return []

    if not old:
        return []

    old_rank = {
        x['symbol']: i + 1
        for i, x in enumerate(old)
    }

    changes = []

    for i, x in enumerate(current):

        symbol = x['symbol']
        new_rank = i + 1

        if symbol not in old_rank:

            changes.append({
                'symbol': symbol,
                'rank': new_rank,
                'change': x['change'],
                'type': 'NEW',
                'label': '🆕 신규 진입'
            })

        else:

            move = old_rank[symbol] - new_rank

            if move >= 3:

                changes.append({
                    'symbol': symbol,
                    'rank': new_rank,
                    'change': x['change'],
                    'type': 'RANK_UP',
                    'label': (
                        f'⬆️ {move}계단 상승'
                    )
                })

    return changes


# ==========================================
# PREMIUM TELEGRAM REPORT
# ==========================================

def daily_report(
    current,
    results,
    btc,
    futures
):

    lines = [
        '<b>◆ BINANCE INTELLIGENCE V1.1</b>',
        '<i>DAILY MARKET BRIEFING</i>',
        timestamp(),
        '━━━━━━━━━━━━━━━━━━',
        '<b>01 ┃ PREVIOUS DAY TOP 10</b>'
    ]

    for i, x in enumerate(
        state['previous'], 1
    ):

        lines.append(
            f'{i:02d}. '
            f'<b>{coin_name(x["symbol"])}</b>'
            f'  {x["change"]:+.2f}%'
        )

    lines += [
        '',
        '<b>02 ┃ TODAY TOP 10</b>'
    ]

    old_rank = {
        x['symbol']: i + 1
        for i, x in enumerate(
            state['current']
        )
    } if state['current_day'] == DAY else {}

    for i, x in enumerate(current, 1):

        symbol = x['symbol']
        old = old_rank.get(symbol)

        arrow = ''

        if old is not None:

            diff = old - i

            if diff > 0:
                arrow = f' ↑{diff}'

            elif diff < 0:
                arrow = f' ↓{abs(diff)}'

        lines.append(
            f'{i:02d}. '
            f'<b>{coin_name(symbol)}</b>'
            f'  {x["change"]:+.2f}%'
            f'{arrow}'
        )

    lines += [
        '',
        '<b>03 ┃ VOLATILITY WATCHLIST</b>'
    ]

    for mode in ('COMBINED', 'SPOT'):

        group = sorted(
            [
                x for x in results
                if x['mode'] == mode
            ],
            key=lambda x: x['score'],
            reverse=True
        )[:3]

        if not group:
            continue

        lines.append(
            f'<i>{mode} MODE</i>'
        )

        for x in group:

            arrow = (
                '▲'
                if x['direction'] == 'UP'
                else '▼'
            )

            lines += [
                f'<b>{coin_name(x["symbol"])}'
                f' | {x["score"]:.1f}/100 '
                f'{arrow}</b>',
                bar(x['score']),
                f'15m {fmt(x["m15"])}'
                f' | Vol {x["vr"]:.2f}x'
            ]

    lines += [
        '',
        '<b>04 ┃ BTC MARKET REGIME</b>'
    ]

    if btc:

        lines += [
            btc['label'],
            f'BTC ${btc["price"]:,.2f}',
            f'15m {fmt(btc["m15"])}',
            f'1H {fmt(btc["m60"])}'
            f' | 4H {fmt(btc["m4h"])}'
        ]

    else:

        lines.append(
            'BTC 데이터 확인 불가'
        )

    lines += [
        '',
        '<b>05 ┃ 7D SIGNAL PERFORMANCE</b>'
    ]

    lines += performance_lines()

    lines += [
        '━━━━━━━━━━━━━━━━━━',
        f'분석 완료: {len(results)}개',
        '선물 연결: '
        + ('OK' if futures else 'N/A'),
        '최소 거래대금: 5M USDT',
        '15분 감시 | 80점 집중 알림',
        '<i>점수는 확률이 아니며 '
        '자동매매를 하지 않습니다.</i>'
    ]

    send('\n'.join(lines))


def volatility_alert(x, btc):

    symbol = x['symbol']

    direction = (
        '🟢 상승 방향'
        if x['direction'] == 'UP'
        else '🔴 하락 방향'
    )

    rsi_text = (
        f'{x["rsi"]:.1f}'
        if x['rsi'] is not None
        else 'N/A'
    )

    atr_text = (
        f'{x["atr"]:.2f}%'
        if x['atr'] is not None
        else 'N/A'
    )

    lines = [
        '<b>⚡ BINANCE VOLATILITY ALERT</b>',
        '<i>INTELLIGENCE V1.1</i>',
        timestamp(),
        '━━━━━━━━━━━━━━━━━━',
        f'<b>{coin_name(symbol)} / USDT</b>',
        direction,
        f'분석 모드: {x["mode"]}',
        '',
        '<b>VOLATILITY SCORE</b>',
        f'<b>{x["score"]:.1f} / 100</b>',
        bar(x['score']),
        '',
        '<b>MARKET DATA</b>',
        f'확정봉 종가: ${x["price"]:.8g}',
        f'15m 변동: {fmt(x["m15"])}',
        f'1H 변동: {fmt(x["m60"])}',
        f'거래량: {x["vr"]:.2f}배',
        f'OI 변화: {fmt(x["oi"])}',
        f'펀딩비: {fmt(x["funding"])}',
        f'매수 체결: {x["buy"]:.1%}',
        f'RSI(14): {rsi_text}',
        f'ATR(14): {atr_text}',
        f'변동성 확장: '
        f'{x["expansion"]:.2f}배',
        '',
        '<b>DETECTED SIGNALS</b>'
    ]

    lines += (
        x['tags']
        if x['tags']
        else ['복합 변동성 점수 상승']
    )

    if btc:

        lines += [
            '',
            '<b>BTC MARKET</b>',
            btc['label'],
            f'BTC 1H {fmt(btc["m60"])}'
        ]

    lines += [
        '',
        f'<a href="https://www.binance.com/'
        f'en/trade/{coin_name(symbol)}_USDT">'
        f'Binance 차트 확인</a>',
        '━━━━━━━━━━━━━━━━━━',
        '1H / 4H / 24H 성과 추적 시작',
        '<i>자동 감지 결과. '
        '확정 매수·매도 신호 아님.</i>'
    ]

    send('\n'.join(lines))


# ==========================================
# MAIN
# ==========================================

def main():

    upgraded = state['version'] != '1.1'

    current = scan()

    futures = futures_symbols()

    btc = btc_market()

    changes = ranking_changes(current)

    watchlist = sorted({
        x['symbol']
        for x in current + state['previous']
    })

    results = []

    for symbol in watchlist:

        try:

            result = analyze(
                symbol, futures
            )

            results.append(result)

        except Exception as e:

            print(
                'Analysis unavailable',
                symbol,
                type(e).__name__
            )

    performance()

    save()

    # Send daily report or upgrade report.

    if (
        state['daily'] != DAY
        or upgraded
        or state.get('report_version') != '1.1'
    ):

        daily_report(
            current,
            results,
            btc,
            futures
        )

        state['daily'] = DAY
        state['report_version'] = '1.1'

        save()

    # New ranking entries and rank jumps.

    fresh_changes = []

    for x in changes:

        key = (
            'RANK:'
            + x['symbol']
            + ':'
            + x['type']
        )

        if (
            NOW - state['cooldown'].get(key, 0)
            >= COOLDOWN
        ):

            fresh_changes.append((key, x))

    if fresh_changes:

        lines = [
            '<b>◆ BINANCE RANKING UPDATE</b>',
            timestamp(),
            '━━━━━━━━━━━━━━━━━━'
        ]

        for key, x in fresh_changes:

            lines += [
                '',
                f'{x["label"]}',
                f'<b>{coin_name(x["symbol"])}'
                f' | {x["rank"]}위</b>',
                f'당일 상승률 '
                f'{x["change"]:+.2f}%'
            ]

        lines += [
            '━━━━━━━━━━━━━━━━━━',
            '당일 TOP 10 순위 변동 감지'
        ]

        send('\n'.join(lines))

        for key, x in fresh_changes:
            state['cooldown'][key] = NOW

        save()

    # High volatility alerts.

    for x in sorted(
        results,
        key=lambda x: x['score'],
        reverse=True
    ):

        key = (
            x['symbol']
            + ':'
            + x['direction']
        )

        if x['score'] < ALERT:
            continue

        if (
            NOW - state['cooldown'].get(key, 0)
            < COOLDOWN
        ):
            continue

        duplicate = any(
            s['symbol'] == x['symbol']
            and s['bar'] == x['bar']
            and s['direction'] == x['direction']
            for s in state['signals']
        )

        if duplicate:
            continue

        volatility_alert(x, btc)

        state['cooldown'][key] = NOW

        state['signals'].append({
            **x,
            'results': {},
            'alerted_at': NOW
        })

        save()

    state['current'] = current
    state['current_day'] = DAY

    state['cooldown'] = {
        k: v
        for k, v in state['cooldown'].items()
        if NOW - v < 7 * 86400
    }

    save()

    print(
        'BINANCE Intelligence V1.1 complete'
    )

    print(
        'Analyzed:',
        len(results),
        '/',
        len(watchlist)
    )

    print(
        'Combined mode:',
        sum(
            x['mode'] == 'COMBINED'
            for x in results
        )
    )

    print(
        'Spot mode:',
        sum(
            x['mode'] == 'SPOT'
            for x in results
        )
    )


if __name__ == '__main__':
    main()
