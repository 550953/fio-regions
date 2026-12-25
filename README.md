# fio-regions

Статистика русских ФИО по регионам из открытых данных ФНС (реестр МСП, только ИП)
и синтетические ФИО с локальным распределением.

## Данные
Архив `data-*.zip`: https://www.nalog.gov.ru/opendata/7707329152-rsmp/
Данные и производные от них файлы в git не коммитить.

## Загрузка и статистика (Python 3.9+)

    python fio.py build data-XXXX.zip --test    # пробный прогон
    python fio.py build data-XXXX.zip           # fio.db
    python fio.py stat                          # частоты по регионам, CSV
    python fio.py ask "93 амвросиевский" ж 20   # синтетические ФИО по локации

`python fio.py uniq` делает список ФИО реальных людей: только для локального анализа.

## API статистики
Только счётчики от 5, без полных ФИО.

    pip install -r requirements.txt
    python fio_api.py                 # stats.db из fio.db
    set API_KEY=...                   # Linux: export; не короче 32 символов
    uvicorn fio_api:app --port 8000   # /docs, ключ в заголовке X-API-Key

## Очередь в Postgres / Supabase
Синтетические ФИО, каждое выдаётся один раз. Схема `fio_synth`.

    python pool.py
    set DATABASE_URL=postgresql://...
    python to_supabase.py
    python show.py

    SELECT * FROM fio_synth.take('93', 'АМВРОСИЕВСКИЙ', '', 10);

## Ограничения
- ИП это не всё население: выборка смещена по возрасту и полу.
- Синтетическое ФИО может случайно совпасть с ФИО какого-то человека.

## API очереди на Render

Render: New -> Blueprint -> этот репозиторий. Переменные:

| Переменная | Значение |
|---|---|
| `DATABASE_URL` | строка подключения к базе с `fio_synth` |
| `API_KEY` | своя случайная строка, от 32 символов |

Запросы (ключ в заголовке `X-API-Key`), проверить можно на `/docs`:

    GET  /places?reg=93&q=амврос
    POST /take?reg=93&rayon=амвросиевский&punkt=благодатное&n=5

## Ограничения
- ИП это не всё население: выборка смещена по возрасту и полу.
- Синтетическое ФИО может случайно совпасть с ФИО какого-то человека.

## API очереди

    uvicorn queue_api:app --port 8001   # нужны DATABASE_URL и API_KEY
    POST /take?reg=93&rayon=амвросиевский&punkt=благодатное&n=1

`level` в ответе: `punkt` (из самого села) или `rayon` (добрано по району).
