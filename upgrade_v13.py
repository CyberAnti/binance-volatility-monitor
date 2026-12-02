import os

import monitor as core
import upgrade as v12
import dashboard_v14 as dash


# ==========================================
# BINANCE INTELLIGENCE V1.3
# IMAGE ONLY DELIVERY
# ==========================================

VERSION = '1.3'

v12.VERSION = VERSION

# Preserve original Telegram text sender.
# Used only if image delivery fails.

original_send = v12.original_send


# ==========================================
# ASSET FILTER UPDATE
# ==========================================

EXTRA_EXCLUDED = {

    # Additional stablecoins

    'XUSD', 'USDX', 'USDG',
    'USDD', 'USDJ', 'USD1',
    'USDE', 'USDS', 'USDP',
    'PYUSD', 'FDUSD', 'RLUSD',
    'USYC', 'USDY', 'BUIDL',
    'SUSD', 'LUSD', 'DOLA',
    'GHO', 'CRVUSD', 'USDB',
    'USDF', 'USDA', 'USDTB',
    'USDM', 'USDL', 'USDO',
    'USDQ', 'USDR', 'USDK',
    'USDU', 'USDUC', 'EURS',
    'EURI', 'EURC', 'AEUR',

    # Tokenized equity candidates
    # Conservative exclusion policy

    'SKHYB', 'SNXXB',
    'SOXLB', 'SOXSB',
    'NBISB', 'ANTBB',
    'INTCB', 'KORUB',
    'MUB',

    'SKHY', 'SNXX',
    'SKHYNIX', 'SNDK',
    'TSM', 'TSMB',
    'ASML', 'ASMLB',
    'SNDKB', 'SNDKX',

    'AAPLB', 'NVDAB',
    'TSLAB', 'MSFTB',
    'AMZNB', 'METAB',
    'GOOGB', 'GOOGLB',
    'MSTRB', 'COINB',
    'PLTRB', 'AMDB',
    'SPYB', 'QQQB',
    'GLDB', 'SLVB',

    'AAPLX', 'NVDAX',
    'TSLAX', 'MSFTX',
    'AMZNX', 'METAX',
    'GOOGX', 'GOOGLX',
    'MSTRX', 'COINX',
    'PLTRX', 'AMDX',
    'SPYX', 'QQQX',
    'GLDX', 'SLVX'
}

core.EXCLUDED.update(EXTRA_EXCLUDED)


# ==========================================
# TEXT FALLBACK
# ==========================================

def fallback(message):

    message = str(message)

    message = message.replace(
        'V1.1', 'V1.3'
    ).replace(
        'V1.2', 'V1.3'
    )

    original_send(message)


# ==========================================
# GENERIC IMAGE NOTIFICATION
# ==========================================

def send_v13(message):

    try:

        image = dash.message_image(
            message
        )

        success = dash.send_image(
            image,
            'BINANCE INTELLIGENCE V1.3'
        )

        if success:

            print(
                'Market update image delivered'
            )

            return

    except Exception as e:

        print(
            'Market image error:',
            type(e).__name__
        )

    fallback(message)


# ==========================================
# DAILY REPORT - IMAGE ONLY
# ==========================================

def daily_report_v13(
    current,
    results,
    btc,
    futures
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

        success = dash.send_image(
            image,
            'BINANCE INTELLIGENCE V1.3\n'
            'Daily Market Brief'
        )

        if success:

            print(
                'V1.3 daily dashboard delivered'
            )

            return

    except Exception as e:

        print(
            'Daily dashboard error:',
            type(e).__name__
        )

    # Use existing V1.2 text report only
    # if V1.3 image delivery fails.

    print(
        'Daily dashboard text fallback'
    )

    saved_photo = v12.safe_photo
    saved_send = v12.original_send

    try:

        v12.safe_photo = (
            lambda *args, **kwargs: False
        )

        v12.original_send = fallback

        v12.daily_report_v12(
            current,
            results,
            btc,
            futures
        )

    finally:

        v12.safe_photo = saved_photo
        v12.original_send = saved_send


# ==========================================
# VOLATILITY ALERT - IMAGE ONLY
# ==========================================

def volatility_alert_v13(result, btc):

    try:

        image = dash.alert_image(
            result, btc
        )

        symbol = core.coin_name(
            result['symbol']
        )

        score = result['score']

        success = dash.send_image(
            image,
            f'{symbol} / USDT | {score:.1f}/100\n'
            'https://www.binance.com/en/trade/'
            f'{symbol}_USDT'
        )

        if success:

            print(
                'V1.3 volatility image delivered'
            )

            return

    except Exception as e:

        print(
            'Volatility dashboard error:',
            type(e).__name__
        )

    print(
        'Volatility alert text fallback'
    )

    saved_photo = v12.safe_photo
    saved_send = v12.original_send

    try:

        v12.safe_photo = (
            lambda *args, **kwargs: False
        )

        v12.original_send = fallback

        v12.volatility_alert_v12(
            result, btc
        )

    finally:

        v12.safe_photo = saved_photo
        v12.original_send = saved_send


# ==========================================
# INSTALL V1.3
# ==========================================

core.send = send_v13

core.daily_report = daily_report_v13

core.volatility_alert = volatility_alert_v13


# ==========================================
# START
# ==========================================

if __name__ == '__main__':

    print(
        'BINANCE Intelligence V1.3 starting'
    )

    print(
        'Excluded symbols:',
        len(core.EXCLUDED)
    )

    print(
        'Delivery mode: IMAGE ONLY'
    )

    if os.environ.get(
        'FORCE_REPORT', ''
    ).lower() == 'true':

        core.state['report_version'] = None

    core.main()

    print(
        'BINANCE Intelligence V1.3 complete'
    )
