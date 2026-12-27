# Продолжение разработки

Репозиторий adrewgeroiv15888-dot/VOD-Coach-PRO, ветка `feature/full-commercial-release`, [черновик PR #21](https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO/pull/21). Не менять main, не выполнять merge, не трогать work. Перед работой проверить `git status -sb`, `git fetch origin` и `git log -3 --oneline --decorate`. При расхождении сохранить местные изменения.

Этап 6 · тактические эпизоды, PARTIAL. База ff37498, SHA блока показывает `git log -1 --format=%H -- vodcoach/analyzers/tactics.py`. Пересобрать Go-парсер, заново импортировать DEM для новых полей JSON v12. Старые отчёты сохраняются, неизвестные отметки нельзя считать отсутствием контакта. На Falcons vs 1win Mirage выбрать m0NESY → Тактика → Повторная отметка соперника → R9, тик 80952, окно 80616–81208. Сверить CI по SHA и конец PROJECT_STATUS.md. Следующий шаг — проверить подходы CT на второй карте с разными этажами и отделить расстояние по прямой от доступного пути. Не называть отметку прямой видимостью или подход опозданием без доказательств.

Предыдущий блок · Этап 5 · игровой HUD POV, последняя версия парсера v11 после d199cfa. SHA блока через git log -1 --format=%H -- tools/cs2-replay-viewer/frontend/src/pov.ts. Пересобрать Go-парсер и frontend вместе. Сверить на Mirage 883043f73088 игровой HUD, чистый кадр и командные панели, R1 TeSeS 3500 и 3580, R5 NiKo 37428, m0NESY 37707/37708. Следующий шаг — сверить источник материалов и освещение на Windows GPU, проверить отсутствующую модель Molotov в полной установке и анимацию магазина. См. конец PROJECT_STATUS.md.

Предыдущая версия · POV 171476e и следующий коммит парсера v10 (git log -1 --format=%H -- tools/cs2-replay-viewer/proto/replay.proto). Доказательства в конце PROJECT_STATUS.md. Обязательно пересобрать Go-парсер вместе с frontend. Контрольные точки Mirage SHA-256 883043f73088: TeSeS R1 выстрел 3495, перезарядка с 3532, m0NESY R5 AWP 37708 и 37728. Далее проверить и подключить вторичную анимацию магазина и затвора m_secondaryAnimations. На Windows проверить извлечение из VPK без распакованных файлов. Реальные ассеты не коммитить.

Предыдущая проверка семи карт · код 99d1156, исправление кэша ae5edd8. Последний коммит передачи см. git log -1 --format=%H. Windows CI 52045195129 прошёл. Linux pytest с Mirage — 276 passed. Семь DEM прошли проверку камеры, выбора, паузы и четырёх скоростей в Chromium. Тики и хеши в docs/replay-3d-audit.csv, команда в конце PROJECT_STATUS.md.

Следующее действие — повторить tools/uitest/replay_speed.py на установленной сборке с Windows GPU без --software, начиная с Inferno на тике 2467. Замерить интервалы кадров, отдельно проверить приседание, смерть, смену раунда и сравнить материалы с игрой. SwiftShader подтвердил синхронизацию, но работает медленно. Ресурсы и скриншоты в Git не включены.

Предыдущий блок — достоверность данных. Последний код приложения 1368f3c. Windows CI 52001789285 и Linux pytest с реальной демкой (276 passed) прошли. Исправленная изоляция теста gzip проверена отдельно. Результаты по 33 уникальным демкам в docs/data-audit.csv и PROJECT_STATUS.md. SHA документа — git log -1 --format=%H. Следующее действие — визуальная проверка синхронизации обеих сцен на Windows. Для старых отчётов повторить анализ оригинала. PR #21 остаётся черновиком.


Предыдущий код — ac5bd606b819df9b6248dc101da53f367c58c2f2. SHA самого документа показывает `git log -1 --format=%H -- HANDOFF.md`. Добавлены postplant, сравнение в библиотеке и защита PBR при загрузке. Локально 268 тестов, Windows 260 и 8 пропусков. Подробности в [PROJECT_STATUS.md](PROJECT_STATUS.md).

Предыдущий проверенный коммит — f0f71aa9cdc6f5480d893ef95f9726671966a341. Исправлен выбор этажа в replayFloor. Последний коммит с кодом определяет `git log -1 --format=%H -- vodcoach/web/index.html`. Локально 5 passed в tests/test_ui_jsdom.py и tests/test_map_hud.py. Полная регрессия с Mirage — 268 passed за 207,70 с. [Windows Actions](https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO/actions/runs/51782560664) — 260 passed, 8 skipped, установка и проверка архива прошли. Следующий коммит фиксирует эти результаты в документации.

После d74bf96 добавлен DEEPSEEK_API_KEY для локального сервера. Точный SHA кода показывает `git log -1 --format=%H -- vodcoach/server.py`. 22 целевых теста прошли. В этом окружении распакованные карты и DEM лежат в /tmp/vodassets33, сжатые DEM в /tmp/key33. В новой среде потребуется исходный архив от владельца. Не публиковать ссылки на частные материалы. Проверка Nuke и Cache описана в PROJECT_STATUS.md.

Следующий шаг — проверить зависимости SAS и Leet в экспортированных GLB или локальных частях VPK, затем загрузку материалов в ReplayScene.ts. Если исходников нет, проверить остальные DEM Cache и Nuke на смену сторон и повторный seek. Для платного теста использовать только новый ключ из секретов среды, ограничиться одним эпизодом и проверить расход. Не копировать ключи в документацию.

## Работа в новой среде

1. Читать [полный исходный план](PROJECT_REQUIREMENTS.md) и статусы по порядку. SHA-256 исходника `1a0ec8aae8522c903eb206347c7ccea6dcf5fc4758d180142df375f237150dc1`.
2. В отдельном venv выполнить `python -m pip install -r requirements-dev.txt`. Версии Go, Node, сборка парсера и зависимости Windows описаны в .github/workflows/build.yml. Выполнить npm ci в tools/uitest и tools/cs2-replay-viewer/frontend. Во втором каталоге выполнить npm run typecheck и npm run build.
3. Из корня выполнить `python -m pytest -q` и `ruff check vodcoach run_app.py`. Для интеграции задать VODCOACH_TEST_DEMO полным путём к настоящей DEM, VODCOACH_HOME отдельным тестовым каталогом. Не рассчитывать на перенос временных файлов между аккаунтами. Для tools/uitest/visual_smoke.py нужен запущенный сервер с отчётом Mirage, Chromium и Playwright. Передать порт первым аргументом.
4. Для 3D нужны локальные ресурсы установленной CS2 и Source 2 Viewer. Для AI и Stripe нужны отдельные настройки провайдеров. Не коммитить DEM, БД, VPK или ключи. Без доступа фиксировать ограничения и продолжать независимые задачи.
5. После каждого блока обновлять PROJECT_STATUS.md и HANDOFF.md, коммитить и отправлять в рабочую ветку. Проверять Actions для соответствующего SHA. Не переносить результаты старой сборки на новый код.

## Ресурсы для другого аккаунта

Исходный архив владельца называется gpt.rar (9 795 836 448 байт). Ссылка передаётся отдельно через VOD_PRIVATE_HANDOFF.txt или приватное сообщение. Этот файл не входит в публичный Git. Доступ к репозиторию не переносит файлы среды или права Google Drive. В прежней среде сначала проверить существующие копии.

После распаковки RAR5 вне репозитория выполнить на Python 3.11+ из корня проекта

```sh
python3 tools/check_resources.py /путь/к/распакованной/папке
```

В исходной среде использовать два аргумента `/tmp/vodassets33 /tmp/key33`. Эталон в tools/resource_manifest.json содержит SHA-256 и размеры. Имена DEM при проверке не важны. Код 1 означает неполное совпадение. При отсутствии ссылки запросить только приватную ссылку на gpt.rar и продолжить независимые задачи.

Части pak01_003.vpk, pak01_366.vpk, pak01_502.vpk и pak01_545.vpk отсутствуют в исходной поставке. При появлении положить рядом с pak01_dir.vpk той же версии CS2 в game/csgo. Для этих четырёх проверяется только наличие непустых файлов. Не считать наличие доказательством полноты текстур и анимаций.

## Текущая точка после 4ff3261

Выполнены 4.1, 4.2 и изменение 5.1 из журнала PROJECT_STATUS.md. Последний коммит исправления показывает `git log -1 --format=%H -- tools/uitest/job_flow.js`. Код c7e0c7ebec21945c6c7be39cf36b67affe3f6d54. Задачи 3.1, 4.3 и 5.2 проверены, см. журнал. Следующее действие — 5.3, проверить обработку отсутствующего winnerTeam в frontend/src/main.ts на неполной записи. Если такой DEM нет, добавить изолированный тест 3D HUD на неопределённый результат. Для реального повтора овертайма использовать Nuke в архиве .dem.zst размером 352981023 байта. Порядок переходов приведён в 5.2. 4.4 снят владельцем. Не запрашивать Vertigo, приёмка ограничена действующим пулом. После каждой завершённой задачи добавлять [x] с доказательством и отдельно [ ] для оставшихся проверок. Обновлять оба документа в том же коммите.

Windows CI для c7e0c7e прошёл, 261 passed и 8 skipped. Ссылка и результат проверки установщика в 14.1. Следующий коммит содержит только записи о проверках.

### DeepSeek · Mirage R4 · проверка после d893675

- [x] VERIFIED — один реальный вызов vodcoach.llm.explain_moment через deepseek-flash. Из сохранённого анализа взяты два выстрела AWP игрока T (тики 32998 и 33316, 64 Гц), координаты, углы и экономика. Модель вернула русский разбор. Проверено смещение по горизонтали около 57 единиц и по Z −40. Вход 778, выход 1081 токен. Баланс до и после 8,16 CNY с точностью API, точная стоимость неизвестна.
- [x] Проверка из «Ключевых эпизодов» через сервер и повторное открытие из кеша завершены для Mirage R4 в ea90cb2. Подробности ниже.

### После 1ed2fdf · реальный интерфейс AI Coach

- [x] Chromium на Linux, Mirage R4 32998, DeepSeek Flash и повторное открытие из кеша проверены. См. PROJECT_STATUS.md. Последний коммит проверки выводит git log -1 --format=%H -- tools/uitest/episode_cache.py.
- [x] Повторить на локальном тестовом сервере без ключа с прогретым кешем и анализом Mirage игрока 910 первым в истории командой python tools/uitest/episode_cache.py PORT. При переносе использовать Store.backup_to вместе с телеметрией, отдельно сохранить data/ai_cache.sqlite3 при остановленном сервере. Без кеша на отдельном тестовом сервере с DEEPSEEK_API_KEY параметр --live допускает платный вызов. Базы и ключи в Git не добавлять.
- [ ] Далее проверить смену игрока и матча на другом эпизоде и отсутствие переноса чужого разбора. Не считать Windows проверенной этим тестом.

### Этап 5 · дополнение VPK после 6ef050f

- [x] Получены 003, 366, 502, 545 и совпадающий pak01_dir. Предыдущая отметка об отсутствии этих четырёх частей устарела. RAR5 SHA-256 64260d13b1974e0114e7b0e4d5dac276b78542f39fe00efa42474bf8202149e7, ссылка в приватном VOD_PRIVATE_HANDOFF.txt вне Git. Локально /tmp/vpknew. Сверены CRC 3242 записей индекса.
- [x] tools/collect_agents.py проходит Ruff, на Linux из четырёх частей собрано 156 ресурсов SAS/Leet, ZIP прошёл unzip -t. Обход RERL выявил ещё 15 отсутствующих частей, код 1 для неполного набора ожидаем. Не запрашивать пакеты по одному.
- [x] Сборка ресурсов на Windows выполнена переносным сборщиком. См. результат ниже.

### Этап 10 · после ba4c5b5

- [x] Ветка feature/full-commercial-release. SHA изменений показывает git log -1 --format=%H -- tools/uitest/visual_smoke.py. Проверки и область охвата в конце PROJECT_STATUS.md. Повторить на локальном сервере с первой в истории реальной Mirage и телеметрией через python tools/uitest/visual_smoke.py PORT и отдельно с --scaling.
- [ ] Следующая проверка UX на Windows при 125% и 150% — переходы в историю и настройки, доступность всех кнопок HUD. Интерфейс 3D и графика сцены проверяются отдельно. Текущий активный пул, Vertigo исключена из приёмки. Не удалять поддержку архивных записей.

### Этап 5 · переносной сборщик Windows x64

- [x] Устанавливать Python пользователю не требуется. Распаковать VOD-Collector-Win64.zip вне CS2, запустить START.cmd, перетащить game/csgo/pak01_dir.vpk в окно и нажать Enter. VOD_agents.zip появится рядом с START.cmd. Подготовка пакета через python tools/build_portable_collector.py python-3.13.12-embed-amd64.zip VOD-Collector-Win64.zip с официальным дистрибутивом python.org. SHA кода через git log -1 --format=%H -- tools/build_portable_collector.py.
- [x] Ruff и проверка ZIP прошли. На Linux проверен ввод пути и идентичность 156 ресурсов и missing.txt с прежней сборкой на четырёх частях VPK.
- [x] Запуск START.cmd подтверждён снимком пользователя и полученным архивом.

### Этап 5 · SAS и Leet после 70efcf8

- [x] Архив VOD_agents.zip доступен по четвёртой ссылке из приватных VOD_CODEX_LINKS.txt и VOD_PRIVATE_HANDOFF.txt. Код проверки найти через git log -1 --format=%H -- tools/uitest/agent_assets.py. Не публиковать архивы, экспорт и ссылки.
- [x] В /tmp/agents5 архив agents.zip распакован в csgo, добавлен gameinfo.gi. Для воспроизведения на Linux Source 2 Viewer CLI 21.2 упаковал эту папку через --vpk_create в game/csgo/pak01_dir.vpk с --vpk_create_chunk_size 100. Карта в game/csgo/maps. Проверка на локальном сервере с CLI командой python tools/uitest/agent_assets.py PORT /tmp/agents5. В новой среде временные файлы восстановить из архивов.
- [ ] Проверить на полной Windows-установке CS2, включая экспорт самой карты. На неполном наборе Mirage 342 разных отсутствующих VMAT. Не просить повторно VOD_agents.zip. Отдельно проверить соответствие поз, масштаб и оружие.
- [x] Перекрытие камеры в R13 исправлено. Контрольные изображения в текущей среде находятся в /workspace/shared/Mirage-R13-before.png и Mirage-R13.png.

### Этап 5 · камера Mirage после d7d3b42

- [x] Chromium, реальный protobuf и экспорт Mirage. При подготовленных файлах в тесте адреса карты и моделей задавались через Playwright. nin9, раунды 1 и 13, +600 тиков. Обзор перекрывал n0_lr0_agg_merge_marble_01_0_fragment27. Камера проверяет близкие объединённые меши и односторонние грани с обеих сторон. Подтверждено скриншотом R13. 32 ответа по моделям и PNG без HTTP-ошибок.
- [x] Ключ кеша зависит от имён, размеров и mtime общих pak01_*.vpk. После добавления пакетов устаревшая геометрия без материалов не используется. 52 теста pytest, Ruff, node follow-camera.test.mjs, TypeScript, Vite прошли. Тест камеры включён в Windows workflow. SHA через git log -1 --format=%H -- tools/cs2-replay-viewer/frontend/follow-camera.test.mjs.
- [ ] Проверить материалы Mirage с полной библиотекой CS2. Пока 342 VMAT отсутствуют. Не считать сцену готовой по видимости игроков. Проверить плавность движения камеры у стен, удержание оружия и анимации на Windows.

### Этап 5 · материалы карт после e465b94

- [x] Сборщик карт без установки Python. Команда сборки python tools/build_portable_collector.py python-3.13.12-embed-amd64.zip VOD-Map-Collector-Win64.zip --maps. В новой папке ALL_7.cmd обходит Mirage, Nuke, Dust2, Inferno, Cache, Ancient и Anubis из имеющегося комплекта, START.cmd только Mirage. Выход VOD_map_materials.zip. Индекс core при наличии проверяется вторым. SHA через git log -1 --format=%H -- tools/collect_agents.py.
- [x] Проверка на Linux. Из 356 ссылок Mirage покрыты все 342 отсутствующие VMAT из журнала CLI. На семи картах 1806 ссылок, на неполной установке извлечён 61 ресурс, 182 записи в missing.txt (включая отсутствующие пакеты). CRC проверена, исходный режим агентов даёт те же 156 ресурсов.
- [ ] Дождаться одного VOD_map_materials.zip из полной установки. Проверить CRC, missing.txt, переэкспортировать Mirage из чистой папки и проверить материалы, UV и кадры R1/R13. На Windows новый режим не запускался.

### feature/full-commercial-release после 8a5822a — единый сбор ресурсов
Последняя точка — коммит с этим блоком (git log -1 -- tools/collect_universal.py). Выдан VOD-Universal-Win64-v1.zip. Сборка из корня через python -m tools.build_universal /tmp/vodportable/py.zip OUTPUT.zip /tmp/agents5/agents.zip /tmp/vpknew (локальные пути, приватные входы вне Git). 2 теста и Ruff прошли, подробности в PROJECT_STATUS.md. Windows ещё не проверена.
Следующее действие после получения VOD_resources.zip — проверить CRC, report.json и missing.txt, безопасно объединить дельту с ресурсами агентов, четырьмя частями и семью картами по SHA в отдельной папке. Проверить экспорт материалов и рендер всех карт. Не публиковать игровые файлы.

### feature/full-commercial-release — после e3a9f7e, получение ресурсов
Точка сохранения через git log -1 -- HANDOFF.md. См. PROJECT_STATUS.md и приватный VOD_CODEX_LINKS.txt в /workspace/shared. Новый сбор не требуется. В этой среде /tmp/vod9/csgo содержит извлечённые ресурсы, агентов и VMAT/VTEX из прежних частей. VCS проверены по CRC и не сохранены для экономии места. /tmp/vod9/tail — разреженный файл с концом ZIP, только для чтения индекса и отчётов. Проверка через PYTHONPATH корня репозитория и final.py из /tmp/vod9, результаты в results. Файлы /tmp могут не сохраниться в новой среде.
Далее проверить экспорт Mirage с объединённым game search path, сравнить ошибки с исходным /tmp/agents5/maplog и проверить материалы в реальном 3D Replay до обработки других карт. Следить за местом (4,8 ГБ свободно). Не коммитить закрытые ссылки и игровые ресурсы.

### feature/full-commercial-release после c423b06 — проверка кеша
Точка — git log -1 -- vodcoach/replay_cache.py. 19 тестов и Ruff прошли, /tmp/vod9/api.py проверил подготовку Mirage через API. Следующий шаг — сверить скриншоты из /tmp/vod9/test.py (подставлены только URL готовых ресурсов вместо двух вызовов подготовки, реальный PB и файлы) и журнал /tmp/vod9/alllog. Не выдавать Linux-проверку за тест установщика.

### После d00ef67 — семь экспортов завершены
Ветка feature/full-commercial-release, коммит отчёта через git log -1 -- HANDOFF.md. См. PROJECT_STATUS.md. В /tmp/vod9 есть map/maps/de_mirage.gltf, de_*/maps/de_*.gltf для остальных, test.py, api.py, stats.py и browserlog. Кадры в shared/Mirage-textured-R{1,13}.png. Следующее действие — проверить воспроизведение с движением на реальном матче для тяжёлой сцены Inferno и замерить память. Для нового окружения использовать приватные ссылки, не переносить игровые файлы в Git.

### После 6225272 — программный WebGL
Ветка feature/full-commercial-release, коммит через git log -1 -- tools/cs2-replay-viewer/src/lib/renderer/map-bitmaps.ts. Проверки в PROJECT_STATUS.md. В /tmp/run10 исходный i, промежуточный inferno.out, окончательный final-inferno.out, отдельные .rss (сумма RSS дочерних Chromium в КиБ, возможен двойной учёт общих страниц), optimized.py, suite.sh и шесть PB. Следующее действие — сверить ticks и кадры, отличать таймаут от успеха. Маршруты подготовки подставляют только ссылки локальных экспортов, для Windows требуется отдельный прогон.

### После b21b75b — вход в раунд
feature/full-commercial-release, коммит через git log -1 -- tools/cs2-replay-viewer/src/lib/replay/rounds.ts. Проверки в PROJECT_STATUS.md. Успешные логи /tmp/run10/round-nuke.out и final-inferno.out, снимки в /workspace/shared/*-optimized.png. Проверить оставшиеся четыре прогона, отдельно смотреть визуальную позицию камеры после паузы.

### После 692b63c — проверка семи карт и вода
feature/full-commercial-release, коммит через git log -1 -- tools/cs2-replay-viewer/src/lib/renderer/map-materials.ts. Кадры в shared, до исправления /tmp/run10/ancient-before.png. См. PROJECT_STATUS.md. В /tmp/run10/movement-nuke.out у Soldier последний кадр 4916, затем World 4917, HUD показывает устаревшие HP при тике 5900. Синхронизировать HUD с доступностью модели и проверить движение на активном игроке.

### После 40ff7cb — синхронизация HUD
Ветка feature/full-commercial-release, SHA через git log -1 -- tools/cs2-replay-viewer/src/lib/replay/index.ts. Прогон /tmp/run10/active-nuke.out и shared/active-{before,after}-play.png. Проверки в PROJECT_STATUS.md. Следующее действие — профилировать скорость реального воспроизведения 1/2/4/8× на GPU Windows, проверить пропуски клипов и неизвестные модели гранат Dust2. На SwiftShader подтверждены движение и пауза, не плавность. Облачные тесты использовали прямые ссылки на локальную карту и модели вместо вызовов подготовки.

### После 4c070ac — обработка классов гранат
feature/full-commercial-release, коммит через git log -1 -- tools/cs2-replay-viewer/backend/parser/projectile_class_test.go. Результаты в PROJECT_STATUS.md, /tmp/run10/dust11.pb и /tmp/nades11log. Для старых временных проверок с ручным подключением кеша учитывать v8 и поддержку чтения v7. Следующий шаг — сверить частоту тиков при переключении скоростей и перемотке.

### После fd08916 — часы Replay
feature/full-commercial-release, коммит через git log -1 -- tools/cs2-replay-viewer/src/lib/replay/clock.ts. Подробности в PROJECT_STATUS.md. Замеры /tmp/run10/speed-nuke.out и speed.py. Следующее действие — сверить /tmp/run10/full12 с VODCOACH_TEST_DEMO=/tmp/vodmatch.dem и GitHub Actions для нового HEAD, затем проверить производительность на GPU и звук ×8.

### После 7283667 — сквозная проверка скоростей
Ветка feature/full-commercial-release, коммит через git log -1 -- tools/uitest/replay_speed.py. Подробные результаты в PROJECT_STATUS.md. В /tmp/e2e12/log холодный запуск, warm.log и results — повторный. Запуск на работающем локальном сервере в отдельном профиле с установленным Python Playwright и Chromium — python tools/uitest/replay_speed.py --port PORT --demo PATH_TO_DEM --game CS2_ROOT. Для теста программного WebGL добавить --software. Не требует перехвата маршрутов. Дальше — проверить CI последнего SHA, настоящий GPU и голос на демо с доступными треками. Не объединять PR при неполной приёмке.
