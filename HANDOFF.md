# Продолжение разработки

Репозиторий adrewgeroiv15888-dot/VOD-Coach-PRO, ветка `feature/full-commercial-release`, [черновик PR #21](https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO/pull/21). Не менять main, не выполнять merge, не трогать work. Перед работой проверить `git status -sb`, `git fetch origin` и `git log -3 --oneline --decorate`. При расхождении сохранить местные изменения.

Предыдущий код — ac5bd606b819df9b6248dc101da53f367c58c2f2. SHA самого документа показывает `git log -1 --format=%H -- HANDOFF.md`. Добавлены postplant, сравнение в библиотеке и защита PBR при загрузке. Локально 268 тестов, Windows 260 и 8 пропусков. Подробности в [PROJECT_STATUS.md](PROJECT_STATUS.md).

Последний сохранённый коммит разработки — f0f71aa9cdc6f5480d893ef95f9726671966a341. Исправлен выбор этажа в replayFloor. Последний коммит с кодом определяет `git log -1 --format=%H -- vodcoach/web/index.html`. Локально 5 passed в tests/test_ui_jsdom.py и tests/test_map_hud.py. Полная регрессия с Mirage — 268 passed за 207,70 с. [Windows Actions](https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO/actions/runs/51782560664) — 260 passed, 8 skipped, установка и проверка архива прошли. Следующий коммит фиксирует эти результаты в документации.

Следующий шаг — проверить на реальной DEM Nuke или Vertigo смену уровня при seek в обе стороны и выбор через HUD. Если DEM недоступна, продолжить этап 5 с проверкой текстур и каналов UV в tools/cs2-replay-viewer/src/lib/renderer/ReplayScene.ts. Статусы внешних проверок перечислены в PROJECT_STATUS.md.

## Работа в новой среде

1. Читать [полный исходный план](PROJECT_REQUIREMENTS.md) и статусы по порядку. SHA-256 исходника `1a0ec8aae8522c903eb206347c7ccea6dcf5fc4758d180142df375f237150dc1`.
2. В отдельном venv выполнить `python -m pip install -r requirements-dev.txt`. Версии Go, Node, сборка парсера и зависимости Windows описаны в .github/workflows/build.yml. Выполнить npm ci в tools/uitest и tools/cs2-replay-viewer/frontend. Во втором каталоге выполнить npm run typecheck и npm run build.
3. Из корня выполнить `python -m pytest -q` и `ruff check vodcoach run_app.py`. Для интеграции задать VODCOACH_TEST_DEMO полным путём к настоящей DEM, VODCOACH_HOME отдельным тестовым каталогом. Не рассчитывать на перенос временных файлов между аккаунтами. Для tools/uitest/visual_smoke.py нужен запущенный сервер с отчётом Mirage, Chromium и Playwright. Передать порт первым аргументом.
4. Для 3D нужны локальные ресурсы установленной CS2 и Source 2 Viewer. Для AI и Stripe нужны отдельные настройки провайдеров. Не коммитить DEM, БД, VPK или ключи. Без доступа фиксировать ограничения и продолжать независимые задачи.
5. После каждого блока обновлять PROJECT_STATUS.md и HANDOFF.md, коммитить и отправлять в рабочую ветку. Проверять Actions для соответствующего SHA. Не переносить результаты старой сборки на новый код.
