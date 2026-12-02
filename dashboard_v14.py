from PIL import Image, ImageDraw

import dashboard_v13 as old
import dashboard as d

# BINANCE INTELLIGENCE V1.4
# COMPACT MOBILE DASHBOARD

BG = old.BG
PANEL = old.PANEL
BORDER = old.BORDER
GOLD = old.GOLD
WHITE = old.WHITE
MUTED = old.MUTED
GREEN = old.GREEN
RED = old.RED

WIDTH = 1080

text = old.text
font = old.font
percent = old.percent
number = old.number
wrap = old.wrap
plain = old.plain


def panel(draw, xy):
    d.panel(draw, xy, radius=18)


def header(draw, title):

    draw.polygon(
        [(36, 38), (48, 26),
         (60, 38), (48, 50)],
        fill=GOLD
    )

    text(
        draw, (74, 18),
        'BINANCE INTELLIGENCE',
        29, GOLD, True
    )

    text(
        draw, (1044, 38),
        'V1.4', 24, MUTED, True,
        anchor='rm'
    )

    text(
        draw, (36, 66),
        title, 40, WHITE, True
    )

    text(
        draw, (36, 119),
        old.timestamp(), 23, MUTED
    )

    d.line(draw, 157)


def section(draw, y, title):

    text(
        draw, (36, y),
        title, 27, GOLD, True
    )

    return y + 43


def market(draw, y, btc, futures):

    panel(
        draw,
        (36, y, 1044, y + 116)
    )

    text(
        draw, (56, y + 10),
        'BTC / USDT',
        22, MUTED, True
    )

    if btc:

        text(
            draw, (56, y + 42),
            f'${btc["price"]:,.2f}',
            36, WHITE, True
        )

        text(
            draw, (435, y + 15),
            '1H ' + percent(btc.get('m60')),
            26,
            d.change_color(btc.get('m60')),
            True
        )

        text(
            draw, (435, y + 60),
            '4H ' + percent(btc.get('m4h')),
            26,
            d.change_color(btc.get('m4h')),
            True
        )

        label = str(
            btc.get('label', '확인 불가')
        )

        label = ''.join(
            c for c in label
            if ord(c) < 0x1F000
        ).strip(' ⚪')

    else:

        label = '확인 불가'

        text(
            draw, (56, y + 48),
            'N/A', 34, MUTED, True
        )

    text(
        draw, (1024, y + 30),
        label, 25, WHITE, True,
        anchor='rm'
    )

    text(
        draw, (1024, y + 78),
        'SPOT + FUTURES' if futures
        else 'SPOT MODE',
        21, GOLD, True,
        anchor='rm'
    )

    return y + 132


# ==========================================
# COMPACT TOP 10
# ==========================================

def ranking(draw, x, y, title, rows):

    w = 496
    h = 414

    panel(
        draw,
        (x, y, x + w, y + h)
    )

    text(
        draw, (x + 18, y + 10),
        title, 25, GOLD, True
    )

    draw.line(
        (x + 18, y + 51,
         x + w - 18, y + 51),
        fill=BORDER,
        width=2
    )

    for i, row in enumerate(rows[:10]):

        yy = y + 58 + i * 34

        symbol = d.coin(row['symbol'])
        value = row['change']

        text(
            draw, (x + 18, yy),
            f'{i + 1:02d}',
            23, MUTED
        )

        size = 27

        while (
            draw.textlength(
                symbol,
                font=font(size, True)
            ) > 245
            and size > 16
        ):
            size -= 1

        text(
            draw, (x + 65, yy - 3),
            symbol, size, WHITE, True
        )

        text(
            draw,
            (x + w - 18, yy + 14),
            percent(value),
            25,
            d.change_color(value),
            True,
            anchor='rm'
        )

    if not rows:

        text(
            draw, (x + 18, y + 80),
            '데이터 확인 불가',
            25, MUTED
        )


# ==========================================
# DIRECTION
# ==========================================

def direction(result):

    value = result.get('direction')

    if value == 'UP':
        return '상승 방향', GREEN

    if value == 'DOWN':
        return '하락 방향', RED

    return '방향 불명확', MUTED


# ==========================================
# COMPACT SIGNAL METRICS
# ==========================================

def metric(draw, x, y, label,
           value, color=WHITE):

    text(
        draw, (x, y),
        label, 22, MUTED
    )

    text(
        draw, (x, y + 30),
        value, 32, color, True
    )


def signal_metrics(result):

    buy = result.get('buy')

    return [

        (
            '15분 변동',
            percent(result.get('m15')),
            d.change_color(result.get('m15'))
        ),

        (
            '1시간 변동',
            percent(result.get('m60')),
            d.change_color(result.get('m60'))
        ),

        (
            '거래량 비율',
            number(result.get('vr'), 2, 'x'),
            GOLD
        ),

        (
            'RSI (14)',
            number(result.get('rsi'), 1),
            WHITE
        ),

        (
            'ATR (14)',
            number(result.get('atr'), 2, '%'),
            WHITE
        ),

        (
            '변동성 확장',
            number(
                result.get('expansion'), 2, 'x'
            ),
            GOLD
        ),

        (
            '매수 체결',
            number(
                buy * 100 if buy is not None
                else None,
                1, '%'
            ),
            WHITE
        ),

        (
            'OI 변화',
            percent(result.get('oi')),
            MUTED if result.get('oi') is None
            else WHITE
        ),

        (
            '펀딩비',
            percent(result.get('funding'), 4),
            MUTED if result.get('funding') is None
            else WHITE
        )
    ]


# ==========================================
# SHORT ANALYSIS
# ==========================================

def compact_insights(result, btc):

    notes = []
    warnings = []

    m15 = result.get('m15')
    m60 = result.get('m60')
    vr = result.get('vr')
    rsi = result.get('rsi')
    expansion = result.get('expansion')
    buy = result.get('buy')

    if m15 is not None:

        if m15 >= 3:
            notes.append('15분 급등')

        elif m15 <= -3:
            notes.append('15분 급락')

    if vr is not None:

        if vr >= 1.5:
            notes.append(
                f'거래량 {vr:.2f}배 증가'
            )

        elif vr < 0.8:
            notes.append('거래량 증가 제한적')

    if expansion is not None:

        if expansion >= 1.5:
            notes.append(
                f'변동성 {expansion:.2f}배 확장'
            )

    if btc and m60 is not None:

        btc60 = btc.get('m60')

        if btc60 is not None:

            relative = m60 - btc60

            if abs(relative) >= 2:
                notes.append(
                    f'BTC 대비 {relative:+.2f}%p'
                )

    if buy is not None:

        if buy >= 0.60:
            notes.append('매수 체결 우세')

        elif buy <= 0.40:
            notes.append('매도 체결 우세')

        else:
            notes.append('체결 우위 제한적')

    if rsi is not None:

        if rsi >= 70:
            warnings.append('RSI 과매수')

        elif rsi <= 30:
            warnings.append('RSI 과매도')

    if m15 is not None:

        if m15 >= 5:
            warnings.append('추격매수 주의')

        elif m15 <= -5:
            warnings.append('추가 하락·급반등 주의')

    if not notes:
        notes.append('복합 지표 기반 관찰')

    if not warnings:
        warnings.append('방향 지속 여부 미확인')

    return (
        ' / '.join(notes),
        ' / '.join(warnings)
    )


# ==========================================
# MAIN SIGNAL CARD
# ==========================================

def signal_card(draw, y, result, btc):

    label, color = direction(result)
    score = result['score']

    analysis, risk = compact_insights(
        result, btc
    )

    analysis_lines = wrap(
        draw, analysis, 24, 960
    )

    risk_lines = wrap(
        draw, '주의: ' + risk, 23, 960
    )

    height = (
        404
        + len(analysis_lines) * 33
        + len(risk_lines) * 33
        + 22
    )

    panel(
        draw,
        (36, y, 1044, y + height)
    )

    symbol = d.coin(result['symbol'])

    text(
        draw, (56, y + 12),
        symbol + ' / USDT',
        36, WHITE, True
    )

    text(
        draw, (56, y + 60),
        f'${result["price"]:.8g}',
        31, WHITE, True
    )

    text(
        draw, (350, y + 64),
        label, 27, color, True
    )

    status = (
        '80점 이상 / 집중 감지'
        if score >= 80
        else '80점 미만 / 관찰 단계'
    )

    text(
        draw, (56, y + 103),
        status, 22,
        GOLD if score >= 80 else MUTED
    )

    d.gauge(
        draw,
        944, y + 76,
        60, score
    )

    draw.line(
        (56, y + 145, 1024, y + 145),
        fill=BORDER,
        width=2
    )

    for i, item in enumerate(
        signal_metrics(result)
    ):

        x = 56 + (i % 3) * 326
        yy = y + 158 + (i // 3) * 76

        metric(draw, x, yy, *item)

    draw.line(
        (56, y + 390, 1024, y + 390),
        fill=BORDER,
        width=2
    )

    yy = y + 404

    for line in analysis_lines:

        text(
            draw, (56, yy),
            line, 24, WHITE
        )

        yy += 33

    for line in risk_lines:

        text(
            draw, (56, yy),
            line, 23, GOLD
        )

        yy += 33

    return y + height + 16


# ==========================================
# WATCHLIST TABLE
# ==========================================

def watchlist(draw, y, results):

    if not results:
        return y

    y = section(
        draw, y,
        '04 / 추가 관찰 종목'
    )

    height = 54 + len(results) * 42 + 12

    panel(
        draw,
        (36, y, 1044, y + height)
    )

    headers = [
        (56, '종목'),
        (400, '방향'),
        (620, '15분'),
        (810, '거래량'),
        (970, '점수')
    ]

    for x, label in headers:

        text(
            draw, (x, y + 10),
            label, 21, MUTED
        )

    draw.line(
        (56, y + 46, 1024, y + 46),
        fill=BORDER,
        width=2
    )

    for i, result in enumerate(results):

        yy = y + 54 + i * 42

        label, color = direction(result)

        symbol = d.coin(result['symbol'])

        size = 27

        while (
            draw.textlength(
                symbol,
                font=font(size, True)
            ) > 325
            and size > 16
        ):
            size -= 1

        text(
            draw, (56, yy),
            symbol, size, WHITE, True
        )

        text(
            draw, (400, yy),
            label, 23, color
        )

        text(
            draw, (620, yy),
            percent(result.get('m15')),
            24,
            d.change_color(result.get('m15')),
            True
        )

        text(
            draw, (810, yy),
            number(result.get('vr'), 2, 'x'),
            24, WHITE
        )

        text(
            draw, (1024, yy + 15),
            f'{result["score"]:.1f}',
            27, GOLD, True,
            anchor='rm'
        )

    return y + height + 16


# ==========================================
# PERFORMANCE
# ==========================================

def performance_panel(draw, y, performance):

    y = section(
        draw, y,
        '05 / 최근 7일 감지 성과'
    )

    lines = []

    for item in performance:

        lines.extend(
            wrap(draw, plain(item), 24, 960)
        )

    if not lines:
        lines = ['성과 기록 축적 중']

    height = 24 + len(lines) * 34

    panel(
        draw,
        (36, y, 1044, y + height)
    )

    yy = y + 9

    for line in lines:

        text(
            draw, (56, yy),
            line, 24, WHITE
        )

        yy += 34

    return y + height + 16


# ==========================================
# COMPACT FOOTER
# ==========================================

def footer(image, draw, y, results=None,
           futures=None):

    d.line(draw, y)

    yy = y + 12

    if results is not None:

        text(
            draw, (36, yy),
            f'{len(results)}종목 분석 | '
            '15분 감시 | 80점 알림 | 5M USDT',
            22, MUTED
        )

        yy += 31

    if futures is not None:

        mode = (
            '선물 연결 성공'
            if futures
            else '선물 연결 불가'
        )

        text(
            draw, (36, yy),
            'KST 09:00 기준 | ' + mode
            + ' | 자동매매 없음',
            22, MUTED
        )

        yy += 31

    text(
        draw, (36, yy),
        '변동성 점수는 상승 확률이 아닙니다.',
        22, MUTED
    )

    return image.crop(
        (0, 0, WIDTH, yy + 48)
    )


# ==========================================
# DAILY DASHBOARD
# ==========================================

def daily_image(previous, current,
                results, btc, futures,
                performance):

    image = Image.new(
        'RGB', (WIDTH, 10000), BG
    )

    draw = ImageDraw.Draw(image)

    header(draw, 'DAILY MARKET BRIEF')

    y = market(draw, 174, btc, futures)

    ranking(
        draw, 36, y,
        '01 / 전일 TOP 10',
        previous
    )

    ranking(
        draw, 548, y,
        '02 / 당일 TOP 10',
        current
    )

    y += 432

    y = section(
        draw, y,
        '03 / VOLATILITY RADAR'
    )

    selected = sorted(
        results,
        key=lambda r: r['score'],
        reverse=True
    )[:3]

    if selected:

        y = signal_card(
            draw, y,
            selected[0], btc
        )

        y = watchlist(
            draw, y,
            selected[1:]
        )

    else:

        text(
            draw, (36, y),
            '분석 가능한 종목 없음',
            25, MUTED
        )

        y += 50

    y = performance_panel(
        draw, y, performance
    )

    return footer(
        image, draw, y,
        results, futures
    )


# ==========================================
# INDIVIDUAL ALERT
# ==========================================

def alert_image(result, btc):

    image = Image.new(
        'RGB', (WIDTH, 5000), BG
    )

    draw = ImageDraw.Draw(image)

    header(draw, 'VOLATILITY ALERT')

    y = signal_card(
        draw, 174,
        result, btc
    )

    panel(
        draw,
        (36, y, 1044, y + 105)
    )

    text(
        draw, (56, y + 10),
        'MARKET CONTEXT',
        24, GOLD, True
    )

    btc_change = (
        btc.get('m60') if btc else None
    )

    text(
        draw, (56, y + 47),
        'BTC 1H ' + percent(btc_change),
        28,
        d.change_color(btc_change),
        True
    )

    text(
        draw, (1024, y + 66),
        '성과 추적 1H / 4H / 24H',
        23, MUTED,
        anchor='rm'
    )

    return footer(
        image, draw, y + 123
    )


# ==========================================
# GENERIC IMAGE NOTIFICATION
# ==========================================

def message_image(message):

    image = Image.new(
        'RGB', (WIDTH, 10000), BG
    )

    draw = ImageDraw.Draw(image)

    header(draw, 'MARKET UPDATE')

    content = plain(message)

    for version in (
        'V1.0', 'V1.1', 'V1.2', 'V1.3'
    ):

        content = content.replace(
            version, 'V1.4'
        )

    lines = []

    for line in content.splitlines():

        if line.strip():

            lines.extend(
                wrap(
                    draw, line.strip(),
                    27, 960
                )
            )

    height = 36 + len(lines) * 40

    panel(
        draw,
        (36, 174, 1044, 174 + height)
    )

    yy = 190

    for line in lines:

        text(
            draw, (56, yy),
            line, 27, WHITE
        )

        yy += 40

    return footer(
        image, draw,
        174 + height + 16
    )


# ==========================================
# TELEGRAM DELIVERY
# ==========================================

def send_image(image, caption=''):

    caption = caption.replace(
        'V1.3', 'V1.4'
    )

    print(
        'V1.4 image dimensions:',
        image.size
    )

    return old.send_image(
        image, caption
    )
