"""Cloud Function: модерация фото (SafeSearch). Заготовка для Роли 2.

Поток: загрузка в raw-uploads -> триггер -> Vision SafeSearch ->
результат в БД -> перенос файла в processed-data.
"""

import json


def handler(event, context):
    # TODO (Роль 2): прочитать объект из события, вызвать Vision, записать результат в БД
    log = {"level": "INFO", "message": "moderation triggered", "event": str(event)[:500]}
    print(json.dumps(log, ensure_ascii=False))
    return {"statusCode": 200, "body": "ok"}
