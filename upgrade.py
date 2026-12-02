import os
import html
import statistics as st

import monitor as core

from dashboard import (
    daily_image,
    alert_image,
    safe_photo
)


# ==========================================
# BINANCE INTELLIGENCE V1.2
# UPGRADE LAYER
# ==========================================

VERSION = '1.2'

EXTRA_EXCLUDED = {
    'XUSD', 'USDX', 'USDG', 'USDD',
    'USDJ', 'USDT', 'USDC', 'USDE',
    'USD1', 'USDS', 'USDP', 'TUSD',
    'FDUSD', 'PYUSD', 'DAI', 'FRAX',
    'GUSD', 'RLUSD', 'USYC', 'USDY',
    'BUIDL', 'EURC', 'EURT', 'EURI',
    'AEUR', 'EUR', 'XAUT', 'PAXG',

    'SOXLB', 'SOXSB', 'NBISB',
    'ANTBB', 'INTCB', 'KORUB',
    'MUB', 'AAPLX', 'TSLAX',
    'NVDAX', 'SPYX', 'QQQX'
}

STOCK_SYMBOLS = {
    'SOXL', 'SOXS', 'NBIS', 'ANTB',
    'INTC', 'KORU', 'MU', 'AAPL',
    'TSLA', 'NVDA', 'MSFT', 'AMZN',
    'META', 'GOOG', 'GOOGL', 'MSTR',
    'COIN', 'SPY', 'QQQ', 'TQQQ',
    'SQQQ', 'HOOD', 'PLTR', 'AMD',
    'NFLX', 'BABA', 'GLD', 'SLV',
    'CRCL', 'BMNR', 'MARA', 'RIOT',
    'IBIT', 'ETHA', 'AVGO', 'ORCL',
    'SMCI', 'GME', 'RBLX', 'UBER',
    'SHOP', 'ARM', 'ASML', 'TSM',
    'DIS', 'NKE', 'JPM', 'V',
    'MA', 'WMT', 'COST', 'XOM',
    'CVX', 'BA', 'BABA', 'PFE'
}

core.EXCLUDED.update(EXTRA_EXCLUDED)

for symbol in STOCK_SYMBOLS:

    core.EXCLUDED.add(symbol)
    core.EXCLUDED.add(symbol + 'B')
    core.EXCLUDED.add(symbol + 'X')


# Preserve existing functions.

original_send = core.send
original_scan = core.scan


def esc(value):

    return html.escape(str(value))


def fmt(value, digits=2):

    if value is None:
        return 'N/A'

    return f'{value:+.{digits}f}%'


def name(symbol):

    return esc(core.coin_name(symbol))


def trend(value):

    if value is None or value == 0:
        return '⚪'

    return '🟢' if value > 0 else '🔴'


def score_bar(score):

    count = max(
        0, min(10, int(score / 10))
    )

    return (
        '▰' * count
        + '▱' * (10 - count)
    )


def eligible_symbol(symbol):

    return (
        core.coin_name(symbol)
        not in core.EXCLUDED
    )


def send_v12(message):

    message = message.replace(
        'V1.1', 'V1.2'
    )

    message = message.replace(
        '◆ BINANCE RANKING UPDATE',
        '🏆 BINANCE RANKING UPDATE'
    )

    original_send(message)


def scan_v12():

    if (
        core.state.get('upgrade_version')
        != VERSION
    ):

        # Rebuild yesterday's ranking once
        # using the corrected exclusion list.

        core.state['day'] = None
        core.state['report_version'] = None
        core.state['current'] = []
        core.state['current_day'] = None

    current = original_scan()

    current = [
        x for x in current
        if eligible_symbol(x['symbol'])
    ]

    core.state['previous'] = [
        x for x in core.state['previous']
        if eligible_symbol(x['symbol'])
    ]

    core.state['upgrade_version'] = VERSION

    core.save()

    return current


# ==========================================
# DAILY HYBRID REPORT
# ==========================================

def daily_report_v12(
    current,
    results,
    btc,
    futures
):

    lines = [
        '<b>🟡 BINANCE INTELLIGENCE V1.2</b>',
        '<i>PREMIUM MARKET BRIEFING</i>',
        esc(core.timestamp()),
        '',
        '<b>🏆 전일 상승률 TOP 10</b>',
        '<blockquote>'
    ]

    for i, row in enumerate(
        core.state['previous'], 1
    ):

        value = row['change']

        lines.append(
            f'<code>{i:02d}</code> '
            f'<b>{name(row["symbol"])}</b> '
            f'{trend(value)} {fmt(value)}'
        )

    if not core.state['previous']:
        lines.append('확인 가능한 데이터 없음')

    lines += [
        '</blockquote>',
        '',
        '<b>📊 당일 상승률 TOP 10</b>',
        '<blockquote>'
    ]

    for i, row in enumerate(current, 1):

        value = row['change']

        lines.append(
            f'<code>{i:02d}</code> '
            f'<b>{name(row["symbol"])}</b> '
            f'{trend(value)} {fmt(value)}'
        )

    if not current:
        lines.append('확인 가능한 데이터 없음')

    lines += [
        '</blockquote>',
        '',
        '<b>🔥 변동성 집중 관찰</b>'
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

            direction = (
                '🟢 상승 방향'
                if x['direction'] == 'UP'
                else '🔴 하락 방향'
            )

            lines += [
                '<blockquote>',
                f'<b>{name(x["symbol"])} '
                f'| {x["score"]:.1f}점</b>',
                score_bar(x['score']),
                direction,
                f'15분 {fmt(x["m15"])} '
                f'| 거래량 {x["vr"]:.2f}배',
                '</blockquote>'
            ]

    if not results:
        lines.append('분석 데이터 확인 불가')

    lines += [
        '',
        '<b>🌐 BTC 시장 환경</b>',
        '<blockquote>'
    ]

    if btc:

        lines += [
            esc(btc['label']),
            f'<b>${btc["price"]:,.2f}</b>',
            f'15분 {fmt(btc["m15"])}',
            f'1시간 {fmt(btc["m60"])} '
            f'| 4시간 {fmt(btc["m4h"])}'
        ]

    else:
        lines.append('BTC 데이터 확인 불가')

    lines += [
        '</blockquote>',
        '',
        '<b>📈 최근 7일 감지 성과</b>',
        '<blockquote>'
    ]

    lines += [
        esc(x)
        for x in core.performance_lines()
    ]

    lines += [
        '</blockquote>',
        '',
        '<b>⚙️ SYSTEM STATUS</b>',
        f'분석 완료: {len(results)}개',
        '선물 API: '
        + ('연결 성공' if futures else '연결 불가'),
        '기준: UTC 00:00 / KST 09:00',
        '거래대금: 최근 24H 500만 USDT 이상'
        ' (당일 순위 필터)',
        '15분 감시 / 80점 집중 알림',
        '',
        '<i>규칙 기반 분석이며 '
        '자동매매를 하지 않습니다.</i>'
    ]

    message = '\n'.join(lines)

    try:

        image = daily_image(
            core.state['previous'],
            current,
            results,
            btc,
            futures
        )

        safe_photo(
            image,
            'BINANCE INTELLIGENCE V1.2\n'
            'Daily Market Dashboard'
        )

    except Exception as e:

        print(
            'Daily image unavailable:',
            type(e).__name__
        )

    original_send(message)


# ==========================================
# VOLATILITY HYBRID ALERT
# ==========================================

def volatility_alert_v12(x, btc):

    symbol = x['symbol']

    direction = (
        '🟢 상승 방향'
        if x['direction'] == 'UP'
        else '🔴 하락 방향'
    )

    rsi = x.get('rsi')
    atr = x.get('atr')

    rsi_text = (
        f'{rsi:.1f}'
        if rsi is not None
        else 'N/A'
    )

    atr_text = (
        f'{atr:.2f}%'
        if atr is not None
        else 'N/A'
    )

    lines = [
        '<b>⚡ VOLATILITY DETECTED</b>',
        '<i>BINANCE INTELLIGENCE V1.2</i>',
        esc(core.timestamp()),
        '',
        f'<b>{name(symbol)} / USDT</b>',
        direction,
        f'분석 모드: {esc(x["mode"])}',
        '',
        '<blockquote>',
        f'<b>🔥 SCORE {x["score"]:.1f}/100</b>',
        score_bar(x['score']),
        '</blockquote>',
        '',
        '<b>📊 시장 데이터</b>',
        '<blockquote>',
        f'확정봉 종가: ${x["price"]:.8g}',
        f'{trend(x["m15"])} 15분 {fmt(x["m15"])}',
        f'{trend(x["m60"])} 1시간 {fmt(x["m60"])}',
        f'거래량: {x["vr"]:.2f}배',
        f'OI 변화: {fmt(x.get("oi"))}',
        f'펀딩비: {fmt(x.get("funding"), 4)}',
        f'매수 체결: {x["buy"]:.1%}',
        f'RSI(14): {rsi_text}',
        f'ATR(14): {atr_text}',
        f'변동성 확장: {x["expansion"]:.2f}배',
        '</blockquote>',
        '',
        '<b>🎯 감지된 주요 신호</b>'
    ]

    tags = x.get('tags') or [
        '복합 변동성 점수 상승'
    ]

    for tag in tags:
        lines.append('• ' + esc(tag))

    if btc:

        lines += [
            '',
            '<b>🌐 BTC 시장 환경</b>',
            esc(btc['label']),
            f'BTC 1시간 {fmt(btc["m60"])}'
        ]

    lines += [
        '',
        '<b>📈 성과 추적 시작</b>',
        '1시간 / 4시간 / 24시간',
        '',
        '<a href="https://www.binance.com/'
        f'en/trade/{name(symbol)}_USDT">'
        '📊 바이낸스 차트 바로가기</a>',
        '',
        '<i>자동 감지 결과이며 '
        '확정 매수·매도 신호가 아닙니다.</i>'
    ]

    try:

        image = alert_image(x, btc)

        safe_photo(
            image,
            f'{core.coin_name(symbol)} / USDT\n'
            f'Volatility Score: {x["score"]:.1f}/100'
        )

    except Exception as e:

        print(
            'Alert image unavailable:',
            type(e).__name__
        )

    original_send('\n'.join(lines))


# ==========================================
# INSTALL V1.2 FUNCTIONS
# ==========================================

core.scan = scan_v12
core.send = send_v12
core.daily_report = daily_report_v12
core.volatility_alert = volatility_alert_v12


# ==========================================
# START MONITOR
# ==========================================

if __name__ == '__main__':

    print(
        'BINANCE Intelligence V1.2 starting'
    )

    print(
        'Excluded asset symbols:',
        len(core.EXCLUDED)
    )

    # Optional manual preview.
    # Normal scheduled runs are unaffected.

    if os.environ.get(
        'FORCE_REPORT', ''
    ).lower() == 'true':

        core.state['report_version'] = None

    core.main()

    print(
        'BINANCE Intelligence V1.2 complete'
    )
