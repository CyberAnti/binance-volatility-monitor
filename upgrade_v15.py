
import os
import re
import time
import json

from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from PIL import Image, ImageDraw

import monitor as core
import upgrade_v13 as v13
import upgrade as v12
import dashboard_v14 as dash
import dashboard as d


VERSION = '1.5'

original_api = core.api
original_header = dash.header
original_send = v13.original_send

v12.VERSION = VERSION


# ==========================================
# API DIAGNOSTICS
# ==========================================

def api_v15(base, path, **params):

    try:

        return original_api(
            base, path, **params
        )

    except HTTPError as e:

        print(
            f'V1.5 API ERROR | '
            f'HTTP {e.code} | '
            f'{base}{path}'
        )

        if e.code == 451:
            print(
                'API unavailable due to '
                'regional or legal restrictions'
            )

        elif e.code == 429:
            print('API rate limit reached')

        raise

    except Exception as e:

        print(
            f'V1.5 API ERROR | '
            f'{type(e).__name__} | {path}'
        )

        raise


core.api = api_v15


# ==========================================
# STABLE DAILY RANKING
# ==========================================

def previous_row(symbol):

    rows = core.candles(
        symbol,
        '1d',
        1,
        startTime=core.MIDNIGHT - 86400000,
        endTime=core.MIDNIGHT - 1
    )

    if not rows:
        return None

    row = rows[0]

    if int(row[0]) != (
        core.MIDNIGHT - 86400000
    ):
        return None

    if float(row[7]) < core.MIN_VOLUME:
        return None

    return {
        'symbol': symbol,
        'change': core.pct(
            float(row[4]),
            float(row[1])
        )
    }


def scan_v15():

    started = time.monotonic()

    info = core.api(
        core.SPOT,
        '/api/v3/exchangeInfo'
    )['symbols']

    allowed = {
        x['symbol']
        for x in info
        if x['status'] == 'TRADING'
        and x['quoteAsset'] == 'USDT'
        and x.get('isSpotTradingAllowed')
        and x['baseAsset'] not in core.EXCLUDED
    }

    tick = core.api(
        core.SPOT,
        '/api/v3/ticker/24hr'
    )

    eligible = [
        x['symbol']
        for x in tick
        if x['symbol'] in allowed
        and float(x['quoteVolume'])
        >= core.MIN_VOLUME
    ]

    daily = []

    for i in range(0, len(eligible), 20):

        rows = core.api(
            core.SPOT,
            '/api/v3/ticker/tradingDay',
            symbols=json.dumps(
                eligible[i:i + 20],
                separators=(',', ':')
            ),
            timeZone='0'
        )

        daily.extend(rows)

        time.sleep(0.2)

    current = core.rank([
        {
            'symbol': x['symbol'],
            'change': float(
                x['priceChangePercent']
            )
        }
        for x in daily
    ])

    # Rebuild only when the UTC date changes.

    if core.state.get('day') != core.DAY:

        print('Rebuilding previous day ranking')

        previous = []

        symbols = sorted(allowed)

        # Limited parallel requests.

        with ThreadPoolExecutor(
            max_workers=4
        ) as executor:

            for i in range(
                0, len(symbols), 20
            ):

                batch = symbols[i:i + 20]

                for row in executor.map(
                    previous_row, batch
                ):

                    if row is not None:
                        previous.append(row)

                time.sleep(1.0)

        core.state['previous'] = (
            core.rank(previous)
        )

        core.state['day'] = core.DAY

    else:

        print(
            'Previous day ranking preserved'
        )

    # Keep compatibility with core.main().

    core.state['version'] = '1.1'
    core.state['upgrade_version'] = VERSION

    core.save()

    print(
        'Ranking scan completed:',
        round(time.monotonic() - started, 2),
        'seconds'
    )

    return current


core.scan = scan_v15


# ==========================================
# V1.5 DASHBOARD HEADER
# ==========================================

def header_v15(draw, title):

    original_header(draw, title)

    draw.rectangle(
        (900, 12, 1050, 58),
        fill=dash.BG
    )

    dash.text(
        draw,
        (1044, 38),
        'V1.5',
        24,
        dash.GOLD,
        True,
        anchor='rm'
    )


dash.header = header_v15


# ==========================================
# PREMIUM RANKING NOTIFICATION
# ==========================================

def ranking_image(message):

    content = dash.plain(message)

    lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip()
    ]

    cards = []

    for i, line in enumerate(lines):

        match = re.search(
            r'([A-Z0-9]+)\s*\|\s*(\d+)위',
            line
        )

        if not match:
            continue

        symbol = match.group(1)
        rank = match.group(2)

        label = (
            lines[i - 1]
            if i > 0
            else '순위 변동'
        )

        change = (
            lines[i + 1]
            if i + 1 < len(lines)
            else 'N/A'
        )

        cards.append(
            (symbol, rank, label, change)
        )

    if not cards:
        return dash.message_image(message)

    height = 250 + len(cards) * 230

    image = Image.new(
        'RGB',
        (1080, height),
        dash.BG
    )

    draw = ImageDraw.Draw(image)

    dash.header(
        draw, 'RANKING UPDATE'
    )

    y = 174

    for symbol, rank, label, change in cards:

        dash.panel(
            draw,
            (36, y, 1044, y + 210)
        )

        dash.text(
            draw,
            (60, y + 15),
            label,
            25,
            dash.GOLD,
            True
        )

        dash.text(
            draw,
            (60, y + 60),
            symbol + ' / USDT',
            40,
            dash.WHITE,
            True
        )

        color = (
            dash.RED
            if re.search(r'-\d', change)
            else dash.GREEN
            if re.search(r'\+\d', change)
            else dash.MUTED
        )

        dash.text(
            draw,
            (60, y + 132),
            change,
            30,
            color,
            True
        )

        draw.rounded_rectangle(
            (835, y + 22, 1018, y + 184),
            radius=18,
            fill=dash.BG,
            outline=dash.BORDER,
            width=2
        )

        dash.text(
            draw,
            (926, y + 53),
            '현재 순위',
            23,
            dash.MUTED,
            anchor='mm'
        )

        dash.text(
            draw,
            (926, y + 116),
            '#' + rank,
            52,
            dash.GOLD,
            True,
            anchor='mm'
        )

        y += 230

    return dash.footer(
        image, draw, y
    )


# ==========================================
# TELEGRAM DELIVERY
# ==========================================

def send_v15(message):

    message = str(message)

    for version in (
        'V1.1', 'V1.2', 'V1.3', 'V1.4'
    ):

        message = message.replace(
            version, 'V1.5'
        )

    try:

        if 'RANKING UPDATE' in message:

            image = ranking_image(message)

        else:

            image = dash.message_image(
                message
            )

        success = dash.send_image(
            image,
            'BINANCE INTELLIGENCE V1.5'
        )

        if success:

            print('V1.5 image delivered')
            return

    except Exception as e:

        print(
            'Image delivery error:',
            type(e).__name__
        )

    original_send(message)


def daily_report_v15(
    current, results, btc, futures
):

    try:

        performance = [
            dash.plain(str(line))
            for line in core.performance_lines()
        ]

        image = dash.daily_image(
            core.state.get('previous', []),
            current,
            results,
            btc,
            futures,
            performance
        )

        if dash.send_image(
            image,
            'BINANCE INTELLIGENCE V1.5\n'
            'Daily Market Brief'
        ):

            print('V1.5 daily report delivered')
            return

    except Exception as e:

        print(
            'Daily image error:',
            type(e).__name__
        )

    v13.daily_report_v13(
        current, results, btc, futures
    )


def volatility_alert_v15(result, btc):

    try:

        image = dash.alert_image(
            result, btc
        )

        symbol = core.coin_name(
            result['symbol']
        )

        score = result['score']

        caption = (
            f'{symbol} / USDT | '
            f'{score:.1f}/100\n'
            'https://www.binance.com/en/trade/'
            f'{symbol}_USDT'
        )

        if dash.send_image(image, caption):

            print(
                'V1.5 volatility alert delivered'
            )

            return

    except Exception as e:

        print(
            'Alert image error:',
            type(e).__name__
        )

    v13.volatility_alert_v13(result, btc)


# ==========================================
# INSTALL V1.5
# ==========================================

core.send = send_v15

core.daily_report = daily_report_v15

core.volatility_alert = volatility_alert_v15


# ==========================================
# START
# ==========================================

if __name__ == '__main__':

    started = time.monotonic()

    print(
        'BINANCE Intelligence V1.5 starting'
    )

    print('Existing performance state preserved')

    if (
        os.environ.get(
            'FORCE_REPORT', ''
        ).lower() == 'true'
        or core.state.get('v15_installed')
        != VERSION
    ):

        core.state['report_version'] = None

    core.main()

    core.state['v15_installed'] = VERSION

    core.save()

    print(
        'Total execution time:',
        round(time.monotonic() - started, 2),
        'seconds'
    )

    print(
        'BINANCE Intelligence V1.5 complete'
    )
