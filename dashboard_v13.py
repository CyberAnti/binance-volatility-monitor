from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser

from PIL import Image, ImageDraw, ImageFont

import dashboard as d


# ==========================================
# BINANCE INTELLIGENCE V1.3
# ALL-IN-ONE DASHBOARD
# ==========================================

BG = d.BG
PANEL = d.PANEL
BORDER = d.BORDER
GOLD = d.GOLD
WHITE = d.WHITE
MUTED = d.MUTED
GREEN = d.GREEN
RED = d.RED

WIDTH = 1080

KST = timezone(timedelta(hours=9))

FONT_REGULAR = (
    '/usr/share/fonts/opentype/noto/'
    'NotoSansCJK-Regular.ttc'
)

FONT_BOLD = (
    '/usr/share/fonts/opentype/noto/'
    'NotoSansCJK-Bold.ttc'
)

CACHE = {}


def font(size, bold=False):

    key = (size, bold)

    if key not in CACHE:

        CACHE[key] = ImageFont.truetype(
            FONT_BOLD if bold else FONT_REGULAR,
            size,
            index=1
        )

    return CACHE[key]


def text(draw, xy, value, size=25,
         color=WHITE, bold=False,
         anchor=None):

    draw.text(
        xy,
        str(value),
        font=font(size, bold),
        fill=color,
        anchor=anchor
    )


def wrap(draw, value, size=25,
         max_width=900, bold=False):

    result = []

    for paragraph in str(value).splitlines():

        line = ''

        for char in paragraph:

            candidate = line + char

            if (
                line
                and draw.textlength(
                    candidate,
                    font=font(size, bold)
                ) > max_width
            ):

                result.append(line)
                line = char

            else:

                line = candidate

        result.append(line)

    return result or ['']


def percent(value, digits=2):

    if value is None:
        return 'N/A'

    return f'{value:+.{digits}f}%'


def number(value, digits=2, suffix=''):

    if value is None:
        return 'N/A'

    return f'{value:.{digits}f}{suffix}'


def timestamp():

    return datetime.now(KST).strftime(
        '%Y-%m-%d %H:%M KST'
    )


def header(draw, title):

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
        draw, (84, 23),
        'BINANCE INTELLIGENCE',
        29, GOLD, True
    )

    text(
        draw, (1038, 44),
        'V1.3',
        24, MUTED, True,
        anchor='rm'
    )

    text(
        draw, (42, 82),
        title, 43, WHITE, True
    )

    text(
        draw, (42, 148),
        timestamp(), 24, MUTED
    )

    d.line(draw, 195)


def section(draw, y, title):

    text(
        draw, (42, y),
        title, 29, GOLD, True
    )

    return y + 57


def finish(image, draw, y):

    d.line(draw, y)

    text(
        draw, (42, y + 22),
        '15분 감시 / 80점 알림 / 자동매매 없음',
        22, MUTED
    )

    text(
        draw, (42, y + 60),
        '변동성 점수는 상승 확률이 아닙니다.',
        22, MUTED
    )

    return image.crop(
        (0, 0, WIDTH, y + 110)
    )


# ==========================================
# BTC MARKET PANEL
# ==========================================

def market(draw, y, btc, futures):

    d.panel(
        draw,
        (42, y, 1038, y + 220)
    )

    text(
        draw, (70, y + 20),
        'BITCOIN / USDT',
        24, MUTED, True
    )

    if btc:

        text(
            draw, (70, y + 63),
            f'${btc["price"]:,.2f}',
            44, WHITE, True
        )

        text(
            draw, (70, y + 140),
            '1H ' + percent(btc.get('m60')),
            26,
            d.change_color(btc.get('m60')),
            True
        )

        text(
            draw, (300, y + 140),
            '4H ' + percent(btc.get('m4h')),
            26,
            d.change_color(btc.get('m4h')),
            True
        )

        label = str(
            btc.get('label', '시장 상태 확인 불가')
        )

        # Remove emoji unsupported by CJK font.

        label = ''.join(
            c for c in label
            if ord(c) < 0x1F000
        ).strip(' ⚪🟢🔴')

    else:

        text(
            draw, (70, y + 75),
            '데이터 확인 불가',
            30, MUTED
        )

        label = '시장 상태 확인 불가'

    draw.line(
        (590, y + 28, 590, y + 192),
        fill=BORDER,
        width=2
    )

    text(
        draw, (620, y + 20),
        '시장 환경',
        24, MUTED, True
    )

    for i, line in enumerate(
        wrap(draw, label, 29, 390, True)[:2]
    ):

        text(
            draw,
            (620, y + 65 + i * 37),
            line, 29, WHITE, True
        )

    mode = (
        '현물 + 선물 데이터'
        if futures
        else '현물 모드 / 선물 연결 불가'
    )

    text(
        draw, (620, y + 160),
        mode, 21, GOLD
    )

    return y + 250


# ==========================================
# TOP 10 RANKING
# ==========================================

def ranking(draw, x, y, title, rows):

    width = 486
    height = 710

    d.panel(
        draw,
        (x, y, x + width, y + height)
    )

    text(
        draw, (x + 22, y + 20),
        title, 25, GOLD, True
    )

    maximum = max(
        [abs(r['change']) for r in rows]
        + [0.01]
    )

    for i, row in enumerate(rows[:10]):

        yy = y + 76 + i * 61

        symbol = d.coin(row['symbol'])
        value = row['change']
        color = d.change_color(value)

        text(
            draw, (x + 22, yy),
            f'{i + 1:02d}',
            22, MUTED
        )

        size = 25

        while (
            draw.textlength(
                symbol,
                font=font(size, True)
            ) > 240
            and size > 16
        ):
            size -= 1

        text(
            draw, (x + 70, yy - 2),
            symbol, size, WHITE, True
        )

        text(
            draw,
            (x + width - 22, yy + 14),
            percent(value),
            24, color, True,
            anchor='rm'
        )

        d.progress(
            draw,
            x + 70,
            yy + 35,
            width - 92,
            8,
            abs(value) / maximum * 100,
            color
        )

    if not rows:

        text(
            draw, (x + 22, y + 90),
            '데이터 확인 불가',
            25, MUTED
        )


# ==========================================
# SIGNAL ANALYSIS AND RISK
# ==========================================

def insights(result, btc=None):

    notes = []
    warnings = []

    m15 = result.get('m15')
    m60 = result.get('m60')
    vr = result.get('vr')
    rsi = result.get('rsi')
    buy = result.get('buy')
    expansion = result.get('expansion')

    if m15 is not None:

        if m15 >= 3:
            notes.append('15분 가격 급등 감지')

        elif m15 <= -3:
            notes.append('15분 가격 급락 감지')

    if vr is not None:

        if vr >= 3:
            notes.append(
                f'거래량 급증: 기준 대비 {vr:.2f}배'
            )

        elif vr >= 1.5:
            notes.append(
                f'거래량 증가: 기준 대비 {vr:.2f}배'
            )

        elif vr < 0.8:
            notes.append('거래량 동반 증가 미확인')

    if expansion is not None and expansion >= 1.5:

        notes.append(
            f'변동성 확장: {expansion:.2f}배'
        )

    if buy is not None:

        if buy >= 0.60:
            notes.append('공격적 매수 체결 우세')

        elif buy <= 0.40:
            notes.append('공격적 매도 체결 우세')

        else:
            notes.append('매수·매도 체결 우위 제한적')

    if (
        btc
        and m60 is not None
        and btc.get('m60') is not None
    ):

        relative = m60 - btc['m60']

        if relative >= 2:

            notes.append(
                f'BTC 대비 상대 강세 +{relative:.2f}%p'
            )

        elif relative <= -2:

            notes.append(
                f'BTC 대비 상대 약세 {relative:.2f}%p'
            )

    if rsi is not None:

        if rsi >= 70:

            warnings.append(
                f'RSI {rsi:.1f}: 과매수 구간'
            )

        elif rsi <= 30:

            warnings.append(
                f'RSI {rsi:.1f}: 과매도 구간'
            )

    if m15 is not None and m15 >= 5:

        warnings.append(
            '이미 급등한 상태: 추격매수 주의'
        )

    elif m15 is not None and m15 <= -5:

        warnings.append(
            '이미 급락한 상태: 추가 하락·반등 주의'
        )

    if result.get('mode') == 'SPOT':

        warnings.append(
            '선물 미결제약정·펀딩비 미반영'
        )

    if not notes:

        notes.append(
            '복합 지표 기반 변동성 관찰'
        )

    if not warnings:

        warnings.append(
            '방향 지속 여부는 확인되지 않음'
        )

    return notes, warnings


# ==========================================
# DETAILED SIGNAL CARD
# ==========================================

def metric(draw, x, y, title,
           value, color=WHITE):

    d.panel(
        draw,
        (x, y, x + 296, y + 110),
        radius=15
    )

    text(
        draw, (x + 18, y + 12),
        title, 21, MUTED
    )

    text(
        draw, (x + 18, y + 48),
        value, 31, color, True
    )


def signal_card(draw, y, r, btc):

    notes, warnings = insights(r, btc)

    note_lines = []

    for note in notes:

        note_lines.extend(
            wrap(draw, '• ' + note, 24, 910)
        )

    warning_lines = []

    for warning in warnings:

        warning_lines.extend(
            wrap(draw, '• ' + warning, 24, 910)
        )

    height = (
        720
        + len(note_lines) * 36
        + len(warning_lines) * 36
    )

    d.panel(
        draw,
        (42, y, 1038, y + height)
    )

    score = r['score']
    direction = r.get('direction')

    if direction == 'UP':
        label = '상승 방향 감지'
        color = GREEN

    elif direction == 'DOWN':
        label = '하락 방향 감지'
        color = RED

    else:
        label = '방향 불명확'
        color = MUTED

    text(
        draw, (70, y + 25),
        d.coin(r['symbol']) + ' / USDT',
        38, WHITE, True
    )

    text(
        draw, (70, y + 85),
        label, 28, color, True
    )

    text(
        draw, (70, y + 135),
        f'가격 ${r["price"]:.8g}',
        29, WHITE, True
    )

    mode = (
        '현물 + 선물'
        if r.get('mode') == 'COMBINED'
        else '현물 분석'
    )

    text(
        draw, (70, y + 182),
        mode, 23, MUTED
    )

    d.gauge(
        draw,
        875, y + 117,
        88, score
    )

    buy = r.get('buy')

    metrics = [
        (
            '15분 변동',
            percent(r.get('m15')),
            d.change_color(r.get('m15'))
        ),
        (
            '1시간 변동',
            percent(r.get('m60')),
            d.change_color(r.get('m60'))
        ),
        (
            '거래량 비율',
            number(r.get('vr'), 2, 'x'),
            GOLD
        ),
        (
            'OI 변화',
            percent(r.get('oi')),
            d.change_color(r.get('oi'))
        ),
        (
            '펀딩비',
            percent(r.get('funding'), 4),
            WHITE
        ),
        (
            '매수 체결 비율',
            number(
                buy * 100 if buy is not None else None,
                1, '%'
            ),
            WHITE
        ),
        (
            'RSI (14)',
            number(r.get('rsi'), 1),
            GOLD
        ),
        (
            'ATR (14)',
            number(r.get('atr'), 2, '%'),
            WHITE
        ),
        (
            '변동성 확장',
            number(r.get('expansion'), 2, 'x'),
            GOLD
        )
    ]

    for i, (title, value, color) in enumerate(metrics):

        xx = 70 + (i % 3) * 314
        yy = y + 245 + (i // 3) * 126

        metric(
            draw, xx, yy,
            title, value, color
        )

    yy = y + 638

    text(
        draw, (70, yy),
        '핵심 분석',
        26, GOLD, True
    )

    yy += 44

    for line in note_lines:

        text(
            draw, (70, yy),
            line, 24, WHITE
        )

        yy += 36

    text(
        draw, (70, yy + 5),
        '위험 및 제한 사항',
        26, GOLD, True
    )

    yy += 49

    for line in warning_lines:

        text(
            draw, (70, yy),
            line, 24, GOLD
        )

        yy += 36

    return max(
        y + height + 35,
        yy + 35
    )


# ==========================================
# COMPACT WATCHLIST
# ==========================================

def compact_card(draw, y, r):

    d.panel(
        draw,
        (42, y, 1038, y + 165)
    )

    direction = r.get('direction')

    if direction == 'UP':
        label = '상승 방향'
        color = GREEN

    elif direction == 'DOWN':
        label = '하락 방향'
        color = RED

    else:
        label = '방향 불명확'
        color = MUTED

    text(
        draw, (70, y + 18),
        d.coin(r['symbol']) + ' / USDT',
        30, WHITE, True
    )

    text(
        draw, (1008, y + 36),
        label, 24, color, True,
        anchor='rm'
    )

    d.progress(
        draw,
        70, y + 77,
        740, 12,
        r['score'],
        GOLD
    )

    text(
        draw, (1008, y + 83),
        f'{r["score"]:.1f}점',
        27, GOLD, True,
        anchor='rm'
    )

    mode = (
        'COMBINED'
        if r.get('mode') == 'COMBINED'
        else 'SPOT'
    )

    text(
        draw, (70, y + 115),
        '15분 ' + percent(r.get('m15'))
        + '  |  거래량 '
        + number(r.get('vr'), 2, 'x')
        + '  |  ' + mode,
        24, MUTED
    )

    return y + 183


# ==========================================
# PERFORMANCE AND SYSTEM INFORMATION
# ==========================================

def info_panel(draw, y, title, values):

    y = section(draw, y, title)

    lines = []

    for value in values:

        lines.extend(
            wrap(draw, value, 24, 930)
        )

    if not lines:

        lines = ['데이터 축적 중']

    height = 52 + len(lines) * 37

    d.panel(
        draw,
        (42, y, 1038, y + height)
    )

    yy = y + 23

    for line in lines:

        text(
            draw, (70, yy),
            line, 24, WHITE
        )

        yy += 37

    return y + height + 35


# ==========================================
# DAILY ALL-IN-ONE IMAGE
# ==========================================

def daily_image(previous, current,
                results, btc, futures,
                performance):

    image = Image.new(
        'RGB', (WIDTH, 10000), BG
    )

    draw = ImageDraw.Draw(image)

    header(
        draw,
        'DAILY MARKET BRIEF'
    )

    y = market(
        draw, 220, btc, futures
    )

    ranking(
        draw, 42, y,
        '01 / 전일 TOP 10',
        previous
    )

    ranking(
        draw, 552, y,
        '02 / 당일 TOP 10',
        current
    )

    y += 750

    y = section(
        draw, y,
        '03 / 변동성 집중 관찰'
    )

    selected = []

    for mode in ('COMBINED', 'SPOT'):

        group = sorted(
            [
                r for r in results
                if r.get('mode') == mode
            ],
            key=lambda r: r['score'],
            reverse=True
        )[:3]

        selected.extend(group)

    selected.sort(
        key=lambda r: r['score'],
        reverse=True
    )

    if selected:

        y = signal_card(
            draw, y,
            selected[0], btc
        )

        remaining = selected[1:]

        if remaining:

            y = section(
                draw, y,
                '04 / 추가 관찰 종목'
            )

            for result in remaining:

                y = compact_card(
                    draw, y, result
                )

    else:

        y = info_panel(
            draw, y,
            '분석 상태',
            ['분석 가능한 종목 없음']
        )

    y = info_panel(
        draw, y,
        '05 / 최근 7일 감지 성과',
        performance
    )

    y = info_panel(
        draw, y,
        '06 / SYSTEM STATUS',
        [
            f'분석 완료: {len(results)}개',
            '기준: UTC 00:00 / KST 09:00',
            '최소 거래대금: 5,000,000 USDT',
            (
                '선물 API: 연결 성공'
                if futures
                else '선물 API: 연결 불가 / 현물 모드'
            ),
            '성과 추적: 1시간 / 4시간 / 24시간'
        ]
    )

    return finish(
        image, draw, y
    )


# ==========================================
# INDIVIDUAL VOLATILITY ALERT
# ==========================================

def alert_image(result, btc):

    image = Image.new(
        'RGB', (WIDTH, 5000), BG
    )

    draw = ImageDraw.Draw(image)

    header(
        draw,
        'VOLATILITY ALERT'
    )

    y = signal_card(
        draw, 220,
        result, btc
    )

    context = [
        '성과 추적: 1시간 / 4시간 / 24시간',
        '확정 매수·매도 신호가 아닙니다.'
    ]

    if btc:

        context.insert(
            0,
            'BTC 1시간 변동 '
            + percent(btc.get('m60'))
        )

    y = info_panel(
        draw, y,
        'MARKET CONTEXT',
        context
    )

    return finish(
        image, draw, y
    )


# ==========================================
# OTHER MESSAGES AS IMAGE
# ==========================================

class PlainHTML(HTMLParser):

    def __init__(self):

        super().__init__()
        self.parts = []

    def handle_data(self, data):

        self.parts.append(data)

    def handle_starttag(self, tag, attrs):

        if tag in ('br', 'blockquote', 'p'):

            self.parts.append('\n')

    def handle_endtag(self, tag):

        if tag in ('blockquote', 'p'):

            self.parts.append('\n')


def plain(message):

    parser = PlainHTML()
    parser.feed(str(message))

    value = ''.join(parser.parts)

    return ''.join(
        c for c in value
        if ord(c) < 0x1F000
        and c not in ('\ufe0f', '\u200d')
    )


def message_image(message):

    image = Image.new(
        'RGB', (WIDTH, 10000), BG
    )

    draw = ImageDraw.Draw(image)

    header(
        draw,
        'MARKET UPDATE'
    )

    content = plain(message)

    content = content.replace(
        'V1.1', 'V1.3'
    ).replace(
        'V1.2', 'V1.3'
    )

    lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip()
    ]

    y = info_panel(
        draw, 220,
        'MARKET NOTIFICATION',
        lines
    )

    return finish(
        image, draw, y
    )


# ==========================================
# TELEGRAM IMAGE DELIVERY
# ==========================================

def send_image(image, caption=''):

    # Telegram photo dimension limits.
    # Long dashboards are resized if needed.

    width, height = image.size

    if width + height > 10000:

        ratio = 9900 / (width + height)

        image = image.resize(
            (
                int(width * ratio),
                int(height * ratio)
            ),
            Image.Resampling.LANCZOS
        )

    return d.safe_photo(
        image,
        caption[:1000]
    )
