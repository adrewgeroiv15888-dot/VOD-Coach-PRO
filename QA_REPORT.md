# QA_REPORT (архив до миграции на Go-парсер)

> Архивный отчёт от 2026-12-19. Все замеры и упоминания Awpy ниже относятся к предыдущей архитектуре. Они не подтверждают производительность или корректность текущего demoinfocs-golang v5 и CS2 Map Icons.

Дата: 2026-12-19. Версия: 0.1.0 + Stage A + Stage B1. Отчёт описывает только то, что реально запускалось.

## 1. Тесты (pytest)
| Набор | Тестов | Результат |
|---|---|---|
| test_core.py | 23 | passed |
| test_app_shell.py | 7 | passed |
| test_server.py | 2 | passed |
| test_stage_a_regressions.py (D1–D9) | 9 | passed |
| test_stage_b1_jobs.py (реальные процессы-воркеры) | 17 | passed |
| test_ui_jsdom.py (страница в jsdom + живой сервер) | 2 | passed |
| test_real_demo.py (реальная CS2-демка, НЕ FACEIT) | 9 | passed |
| **Итого** | **69** | **69 passed, 0 failed, 0 skipped** (22.6 с) |

Без файла демки: 60 passed, 9 skipped (пропуск по причине «real demo not available»; тесты не отключались). Без node/jsdom `test_ui_jsdom.py` пропускается.
Во время работы падали: 1 тест (утечка рабочей папки при закрытии приложения → исправлено, добавлены 2 теста), 1 jsdom-сценарий (кнопка не блокировалась → исправлено в UI), `report` на гипотезах (Этап A, исправлено).

## 2. Окружение измерений
Linux-6.18.44-fc-v3140-x86_64-with-glibc2.39; Python 3.12.3; CPU: 1 ядро (x86_64); RAM 3.9 ГБ (доступно 3.3 ГБ). Это среда разработки, не целевая машина игрока: цифры ниже нельзя переносить на другие компьютеры.

## 3. Производительность на реальной демке
Файл `real.dem` 57.8 МБ (de_mirage, 10 раундов, 10 игроков, 73 убийств; строки датасетов: {'rounds': 10, 'kills': 73, 'round_economy': 20, 'players': 11, 'shots': 1590, 'item_events': 452}). Путь: продакшн-воркер (отдельный процесс). Сырой JSON: `qa/perf/real-20261219-200359.json`.

| Режим | n | total_s (мин / медиана / макс) | пик RSS воркера, МБ |
|---|---|---|---|
| Холодный разбор + анализ | 5 | 1.68 / 1.97 / 2.93 | 142.8–143.9 |
| Повтор из кэша | 5 | 0.08 / 0.11 / 0.11 | 14.9–16.7 |

- Основное время — чтение датасетов Awpy (`awpy_read_s` 1.402–2.423 с); нормализация ≈ 0.01 с; аналитика одного игрока ≈ 0.002 с.
- Разброс холодных запусков (1.68–2.93 с) объясняется шумом одноядерной ВМ; причины не исследовались.
- RSS основного процесса после 12 задач: 25 МБ, без роста (парсинг идёт в воркере и память возвращается ОС).
- После серии: временных папок осталось 0; `PRAGMA integrity_check` = ['ok']; живых воркеров 0 (остаётся один служебный `resource_tracker` самого Python).
- Базовый замер СТАРОГО кода (парсинг в процессе приложения, 5 повторов): парсинг 1.9–2.7 с, RSS процесса приложения вырос до 85 МБ после gc (пик 144 МБ) — теперь эта память живёт в воркере.
- Файл `.dem.gz` (47 МБ): разбор через воркер 3.6 с, пик 137 МБ, временных файлов не остаётся (старый код оставлял 57 МБ на каждую загрузку).

## 4. Повреждённые и неполные файлы (реальная демка, воркер)
| Вариант | Результат | Время |
|---|---|---|
| 50 КБ нулей в середине (длина та же) | ошибка «Демка не читается…» (snappy corrupt input) | 6.8 с |
| 2000 случайных байтов | ошибка (snappy corrupt input) | 1.4 с |
| обрезка до 30 МБ | ошибка (file-info header outside command stream) | 1.2 с |
| пустой файл / 200 байт | ошибка «file too small» / «unexpected end of data» | 0.3 с |
Зависаний и аварийных завершений воркера в этих случаях не было. Эмуляция падения нативного кода (`os._exit(3)`) в тесте даёт ошибку «аварийно завершился (код 3)».

## 5. Что подтверждено автоматическими тестами
Отмена завершает процесс за < 10 с и не оставляет записей в БД; второй запуск → 409; повтор неудачной задачи; сторожевой таймер (2 с) убивает зависшую задачу; пик памяти реально измеряется (воркер, занявший ~220 МБ, даёт ≥ 200 МБ); API остаётся отзывчивым во время задачи; кэш (запись, порча, смена файла, лимит 5); очистка временных файлов; осиротевшие папки удаляются при старте; закрытие приложения останавливает воркер.

## 6. Windows build
**NOT VERIFIED.** Workflow/EXE/ZIP/установщик написаны, но результаты запуска на Windows-раннере мне неизвестны (ссылок на runs нет). Проверено только на Linux: PyInstaller-бинарник собирается, проходит самопроверку (`ok: true`), поднимает UI и реальный воркер через `spawn` внутри замороженного приложения. Чистая Windows 11 — NOT VERIFIED.

## 7. Не проверено / риски
- FACEIT-демки, полные матчи, овертайм, большие файлы (~300 МБ) — NOT VERIFIED (нет файлов).
- Отрисовка UI, 1920×1080 / 1366×768, настоящий браузер и WebView2 — NOT VERIFIED.
- GPU/Ollama — NOT VERIFIED.
- Риск: `multiprocessing.spawn` в Windows-EXE (onefile) может вести себя иначе, чем на Linux; самопроверка EXE в CI теперь включает запуск воркера, но она ещё не выполнялась.
- Риск: pickle-кэш при смене модели данных — защищён версией кэша и приложения, но не тестировался между реальными релизами.
- Полный список: `KNOWN_LIMITATIONS.md`.


## 8. Stage B1.1 hardening changes (source patch; rerun results required)
- Parsed-demo cache now uses JSON with a strict schema; cache files are never deserialized with pickle.
- Cache identity includes SHA-256 of demo contents, application version and Awpy version, in addition to path and filesystem metadata.
- Legacy `.pkl` cache files are discarded during cache save; corrupt or schema-mismatched JSON entries are treated as cache misses.
- Bundle export now obtains rows through `Store.export_rows()` under the store's shared lock instead of querying `store.db` directly.
- Windows CI installs Node 20 and runs `npm ci` before pytest so jsdom UI tests are not silently skipped due to missing dependencies.
- These source changes require a fresh CI/test run. Windows build and Windows 11 behavior remain NOT VERIFIED until a Windows runner succeeds.
