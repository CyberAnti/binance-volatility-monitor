import os
import json
import uuid
from io import BytesIO
from datetime import datetime, timezone, timedelta
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont


# ==========================================
# BINANCE INTELLIGENCE V1.2
# PREMIUM DASHBOARD ENGINE
# ==========================================

BG = '#0B1018'
PANEL = '#131C29'
BORDER = '#283548'
GOLD = '#F0B90B'
WHITE = '#F8FAFC'
MUTED = '#94A3B8'
GREEN = '#22C55E'
RED = '#F87171'
BLUE = '#60A5FA'
TRACK = '#263345'

WIDTH = 1080

KST = timezone(timedelta(hours=9))

FONT_REGULAR = (
    '/usr/share/fonts/truetype/'
    'dejavu/DejaVuSans.ttf'
)

FONT_BOLD = (
    '/usr/share/fonts/truetype/'
    'dejavu/DejaVuSans-Bold.ttf'
)

FONT_CACHE = {}


def font(size, bold=False):

    key = (size, bold)

    if key not in FONT_CACHE:

        path = FONT_BOLD if bold else FONT_REGULAR

        FONT_CACHE[key] = ImageFont.truetype(
            path, size
        )

    return FONT_CACHE[key]


def text(draw, xy, value, size=24,
         color=WHITE, bold=False,
         anchor=None):

    draw.text(
        xy,
        str(value),
        font=font(size, bold),
        fill=color,
        anchor=anchor
    )


def panel(draw, xy, radius=22):

    draw.rounded_rectangle(
        xy,
        radius=radius,
        fill=PANEL,
        outline=BORDER,
        width=2
    )


def line(draw, y):

    draw.line(
        (42, y, WIDTH - 42, y),
        fill=BORDER,
        width=2
    )


def percent(value, digits=2):

    if value is None:
        return 'N/A'

    return f'{value:+.{digits}f}%'


def change_color(value):

    if value is None or value == 0:
        return MUTED

    return GREEN if value > 0 else RED


def coin(symbol):

    if symbol.endswith('USDT'):
        return symbol[:-4]

    return symbol


def date_text():

    return datetime.now(KST).strftime(
        '%Y-%m-%d  %H:%M KST'
    )


def header(draw, title, subtitle):

    draw.polygon(
        [
            (42, 44),
            (56, 30),
            (70, 44),
            (56, 58)
        ],
        fill=GOLD
    )

    text(
        draw, (84, 30),
        'BINANCE INTELLIGENCE',
        28, GOLD, True
    )

    text(
        draw, (1038, 44),
        'V1.2',
        23, MUTED, True,
        anchor='rm'
    )

    text(
        draw, (42, 86),
        title, 47, WHITE, True
    )

    text(
        draw, (42, 151),
        subtitle, 23, MUTED
    )

    line(draw, 194)


def progress(draw, x, y, width,
             height, value, color=GOLD):

    value = max(0, min(100, value))

    draw.rounded_rectangle(
        (x, y, x + width, y + height),
        radius=height // 2,
        fill=TRACK
    )

    filled = int(width * value / 100)

    if filled > 0:

        draw.rounded_rectangle(
            (x, y, x + filled, y + height),
            radius=height // 2,
            fill=color
        )


def gauge(draw, cx, cy, radius, score):

    bounds = (
        cx - radius,
        cy - radius,
        cx + radius,
        cy + radius
    )

    draw.arc(
        bounds, 0, 360,
        fill=TRACK, width=15
    )

    draw.arc(
        bounds,
        -90,
        -90 + max(0, min(100, score)) * 3.6,
        fill=GOLD,
        width=15
    )

    text(
        draw, (cx, cy - 9),
        f'{score:.1f}',
        42, WHITE, True,
        anchor='mm'
    )

    text(
        draw, (cx, cy + 29),
        '/ 100',
        19, MUTED,
        anchor='mm'
    )


def market_panel(draw, btc, futures):

    panel(draw, (42, 218, 1038, 430))

    text(
        draw, (70, 242),
        'BITCOIN / USDT',
        22, MUTED, True
    )

    if btc:

        price = f'${btc["price"]:,.2f}'

        text(
            draw, (70, 282),
            price, 43, WHITE, True
        )

        text(
            draw, (70, 353),
            '1H ' + percent(btc['m60']),
            24, change_color(btc['m60']),
            True
        )

        text(
            draw, (300, 353),
            '4H ' + percent(btc['m4h']),
            24, change_color(btc['m4h']),
            True
        )

        if btc['m60'] >= 1.5:
            regime = 'BULLISH'
            color = GREEN

        elif btc['m60'] <= -1.5:
            regime = 'BEARISH'
            color = RED

        else:
            regime = 'NEUTRAL'
            color = MUTED

    else:

        text(
            draw, (70, 292),
            'DATA UNAVAILABLE',
            30, MUTED
        )

        regime = 'UNKNOWN'
        color = MUTED

    draw.line(
        (590, 248, 590, 398),
        fill=BORDER,
        width=2
    )

    text(
        draw, (624, 242),
        'MARKET REGIME',
        22, MUTED, True
    )

    text(
        draw, (624, 291),
        regime, 35, color, True
    )

    mode = (
        'FUTURES ACCESS OK'
        if futures
        else 'SPOT FALLBACK'
    )

    text(
        draw, (624, 355),
        mode, 21, GOLD
    )


def ranking_panel(draw, x, y,
                  width, title, rows):

    height = 710

    panel(
        draw,
        (x, y, x + width, y + height)
    )

    text(
        draw, (x + 22, y + 24),
        title, 23, GOLD, True
    )

    maximum = max(
        [abs(r['change']) for r in rows]
        + [0.01]
    )

    for i, row in enumerate(rows[:10]):

        yy = y + 76 + i * 61

        symbol = coin(row['symbol'])
        value = row['change']
        color = change_color(value)

        text(
            draw, (x + 22, yy),
            f'{i + 1:02d}',
            21, MUTED
        )

        text(
            draw, (x + 72, yy - 2),
            symbol, 24, WHITE, True
        )

        text(
            draw,
            (x + width - 22, yy + 12),
            percent(value),
            24, color, True,
            anchor='rm'
        )

        progress(
            draw,
            x + 72,
            yy + 33,
            width - 94,
            8,
            abs(value) / maximum * 100,
            color
        )

    if not rows:

        text(
            draw, (x + 22, y + 90),
            'NO DATA',
            24, MUTED
        )


def radar_panel(draw, y, results):

    text(
        draw, (42, y),
        '03 / VOLATILITY RADAR',
        29, GOLD, True
    )

    groups = []

    for mode in ('COMBINED', 'SPOT'):

        group = sorted(
            [
                r for r in results
                if r['mode'] == mode
            ],
            key=lambda r: r['score'],
            reverse=True
        )[:3]

        if group:
            groups.append((mode, group))

    yy = y + 58

    if not groups:

        panel(
            draw,
            (42, yy, 1038, yy + 120)
        )

        text(
            draw, (70, yy + 40),
            'NO ANALYSIS DATA',
            28, MUTED
        )

        return yy + 140

    for mode, group in groups:

        text(
            draw, (42, yy),
            mode + ' MODE',
            23, MUTED, True
        )

        yy += 42

        for r in group:

            panel(
                draw,
                (42, yy, 1038, yy + 176)
            )

            gauge(
                draw,
                140, yy + 88,
                66, r['score']
            )

            symbol = coin(r['symbol'])

            text(
                draw, (242, yy + 22),
                symbol + ' / USDT',
                32, WHITE, True
            )

            direction = r['direction']

            color = (
                GREEN if direction == 'UP'
                else RED
            )

            text(
                draw,
                (1008, yy + 40),
                direction + ' BIAS',
                23, color, True,
                anchor='rm'
            )

            text(
                draw, (242, yy + 83),
                '15M CHANGE',
                18, MUTED
            )

            text(
                draw, (242, yy + 111),
                percent(r['m15']),
                29,
                change_color(r['m15']),
                True
            )

            text(
                draw, (510, yy + 83),
                'VOLUME RATIO',
                18, MUTED
            )

            text(
                draw, (510, yy + 111),
                f'{r["vr"]:.2f}x',
                29, WHITE, True
            )

            text(
                draw, (785, yy + 83),
                'RSI (14)',
                18, MUTED
            )

            rsi = r.get('rsi')

            text(
                draw, (785, yy + 111),
                f'{rsi:.1f}'
                if rsi is not None
                else 'N/A',
                29, WHITE, True
            )

            yy += 192

        yy += 12

    return yy


def footer(draw, y, message):

    line(draw, y)

    text(
        draw, (42, y + 24),
        message,
        20, MUTED
    )

    text(
        draw, (42, y + 59),
        'RULE-BASED ANALYSIS / NO AUTO TRADING',
        18, MUTED
    )


def daily_image(previous, current,
                results, btc, futures):

    image = Image.new(
        'RGB', (WIDTH, 3100), BG
    )

    draw = ImageDraw.Draw(image)

    header(
        draw,
        'DAILY MARKET BRIEF',
        date_text()
    )

    market_panel(draw, btc, futures)

    ranking_panel(
        draw, 42, 460, 486,
        '01 / PREVIOUS DAY',
        previous
    )

    ranking_panel(
        draw, 552, 460, 486,
        '02 / TODAY',
        current
    )

    bottom = radar_panel(
        draw, 1200, results
    )

    footer(
        draw, bottom + 10,
        f'ANALYZED: {len(results)}  |  '
        'SCAN: 15M  |  ALERT: 80'
    )

    return image.crop(
        (0, 0, WIDTH, bottom + 115)
    )


def metric(draw, x, y, width,
           title, value, color=WHITE):

    panel(
        draw,
        (x, y, x + width, y + 132),
        radius=16
    )

    text(
        draw, (x + 20, y + 19),
        title, 20, MUTED
    )

    text(
        draw, (x + 20, y + 61),
        value, 32, color, True
    )


def alert_image(result, btc):

    image = Image.new(
        'RGB', (WIDTH, 1350), BG
    )

    draw = ImageDraw.Draw(image)

    header(
        draw,
        'VOLATILITY ALERT',
        date_text()
    )

    panel(
        draw, (42, 218, 1038, 510)
    )

    symbol = coin(result['symbol'])

    text(
        draw, (70, 245),
        symbol + ' / USDT',
        43, WHITE, True
    )

    direction = result['direction']

    color = (
        GREEN if direction == 'UP'
        else RED
    )

    text(
        draw, (70, 318),
        direction + 'WARD BIAS',
        28, color, True
    )

    text(
        draw, (70, 365),
        result['mode'] + ' MODE',
        24, MUTED
    )

    text(
        draw, (70, 427),
        f'PRICE  ${result["price"]:.8g}',
        27, WHITE, True
    )

    gauge(
        draw, 854, 364,
        106, result['score']
    )

    rsi = result.get('rsi')
    atr = result.get('atr')

    metrics = [
        (
            '15M CHANGE',
            percent(result['m15']),
            change_color(result['m15'])
        ),
        (
            '1H CHANGE',
            percent(result['m60']),
            change_color(result['m60'])
        ),
        (
            'VOLUME RATIO',
            f'{result["vr"]:.2f}x',
            GOLD
        ),
        (
            'OPEN INTEREST',
            percent(result.get('oi')),
            change_color(result.get('oi'))
        ),
        (
            'FUNDING RATE',
            percent(result.get('funding'), 4),
            change_color(result.get('funding'))
        ),
        (
            'BUY PRESSURE',
            f'{result["buy"]:.1%}',
            WHITE
        ),
        (
            'RSI (14)',
            f'{rsi:.1f}'
            if rsi is not None else 'N/A',
            WHITE
        ),
        (
            'ATR (14)',
            f'{atr:.2f}%'
            if atr is not None else 'N/A',
            WHITE
        ),
        (
            'VOL EXPANSION',
            f'{result["expansion"]:.2f}x',
            GOLD
        )
    ]

    for i, (title, value, color) in enumerate(metrics):

        x = 42 + (i % 3) * 338
        y = 540 + (i // 3) * 148

        metric(
            draw, x, y, 320,
            title, value, color
        )

    panel(
        draw, (42, 995, 1038, 1185)
    )

    text(
        draw, (70, 1020),
        'MARKET CONTEXT',
        24, GOLD, True
    )

    if btc:

        text(
            draw, (70, 1068),
            f'BTC 1H  {percent(btc["m60"])}',
            29,
            change_color(btc['m60']),
            True
        )

    else:

        text(
            draw, (70, 1068),
            'BTC DATA UNAVAILABLE',
            26, MUTED
        )

    text(
        draw, (70, 1127),
        'PERFORMANCE TRACKING: 1H / 4H / 24H',
        21, MUTED
    )

    footer(
        draw, 1215,
        'VOLATILITY SCORE IS NOT A PROBABILITY'
    )

    return image


# ==========================================
# TELEGRAM IMAGE SENDER
# ==========================================

def send_photo(image, caption=''):

    token = os.environ['TELEGRAM_BOT_TOKEN']
    chat = os.environ['TELEGRAM_CHAT_ID']

    buffer = BytesIO()

    image.save(
        buffer,
        format='PNG',
        optimize=True
    )

    photo = buffer.getvalue()

    boundary = uuid.uuid4().hex

    body = bytearray()

    fields = {
        'chat_id': chat,
        'caption': caption
    }

    for name, value in fields.items():

        body.extend(
            (
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; '
                f'name="{name}"\r\n\r\n'
                f'{value}\r\n'
            ).encode('utf-8')
        )

    body.extend(
        (
            f'--{boundary}\r\n'
            'Content-Disposition: form-data; '
            'name="photo"; '
            'filename="dashboard.png"\r\n'
            'Content-Type: image/png\r\n\r\n'
        ).encode('utf-8')
    )

    body.extend(photo)

    body.extend(
        f'\r\n--{boundary}--\r\n'.encode()
    )

    url = (
        'https://api.telegram.org/bot'
        + token
        + '/sendPhoto'
    )

    request = Request(
        url,
        data=bytes(body),
        headers={
            'Content-Type':
                'multipart/form-data; '
                f'boundary={boundary}'
        }
    )

    try:

        with urlopen(
            request, timeout=45
        ) as response:

            result = json.load(response)

            if not result.get('ok'):
                raise RuntimeError(
                    'Telegram image failed'
                )

    except Exception:

        raise RuntimeError(
            'Telegram image delivery failed'
        ) from None


def safe_photo(image, caption=''):

    try:

        send_photo(image, caption)

        print('Dashboard image delivered')

        return True

    except Exception:

        print(
            'Dashboard delivery unavailable. '
            'Text report remains enabled.'
        )

        return False
