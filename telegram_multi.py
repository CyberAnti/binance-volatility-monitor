
import os
import runpy
import dashboard
import upgrade_v15 as v15

primary_id = os.environ['TELEGRAM_CHAT_ID']

group_id = os.environ.get(
    'TELEGRAM_GROUP_CHAT_ID', ''
).strip()

chat_ids = list(dict.fromkeys(
    x for x in [primary_id, group_id] if x
))

original_photo = dashboard.safe_photo
original_text = v15.original_send


def multi_send_photo(image, caption=''):

    primary_success = False

    try:

        for index, chat_id in enumerate(chat_ids):

            os.environ['TELEGRAM_CHAT_ID'] = chat_id

            try:

                success = original_photo(image, caption)

                if not success and index > 0:
                    original_text(caption)

                if index == 0:
                    primary_success = bool(success)

                print(
                    f'Chat {index + 1} photo: '
                    f'{"OK" if success else "FAILED"}'
                )

            except Exception as e:

                print(
                    f'Chat {index + 1} error: '
                    f'{type(e).__name__}'
                )

    finally:

        os.environ['TELEGRAM_CHAT_ID'] = primary_id

    return primary_success


def multi_send_text(message):

    try:

        for index, chat_id in enumerate(chat_ids):

            os.environ['TELEGRAM_CHAT_ID'] = chat_id

            try:

                original_text(message)

                print(f'Chat {index + 1} text sent')

            except Exception as e:

                print(
                    f'Chat {index + 1} error: '
                    f'{type(e).__name__}'
                )

    finally:

        os.environ['TELEGRAM_CHAT_ID'] = primary_id


dashboard.safe_photo = multi_send_photo
v15.v12.safe_photo = multi_send_photo
v15.original_send = multi_send_text
v15.v13.original_send = multi_send_text

print(f'Telegram destinations: {len(chat_ids)}')

if (
    os.environ.get('FORCE_REPORT', '').lower() == 'true'
    or v15.core.state.get('v15_installed') != v15.VERSION
):

    v15.core.state['report_version'] = None

v15.core.main()

v15.core.state['v15_installed'] = v15.VERSION
v15.core.save()

print('BINANCE Intelligence V1.5 Multi Chat complete')
