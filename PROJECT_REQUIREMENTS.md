# VOD Coach PRO — Full Commercial Product Implementation

## Роль и цель
Ты — ведущий разработчик, архитектор, специалист по CS2 demos, frontend/backend, UI/UX и QA. Доведи VOD Coach PRO до коммерческого продукта: импорт demo, точная статистика, 2D/3D replay, тактический анализ, AI Coach, история, развитие, база знаний, современный интерфейс, локальный и облачный режимы, аккаунты и подписки. Ориентир — профессиональный инструмент уровня Scope.gg, Leetify и FACEIT Vision, с собственной визуальной идентичностью.

## Правила выполнения
Выполни ВСЕ этапы в одной задаче последовательно, без остановки после аудита или каждого этапа. Если внешняя зависимость блокирует часть работы, зафиксируй блокер и продолжай независимые задачи. Не выдавай план за реализацию. Не создавай фиктивные данные, заглушки, неработающие кнопки и бесконечные загрузки. Не объявляй непроверенное готовым. Не дублируй движки без обоснования. Не переписывай рабочие модули ради смены архитектуры. Не требуй Ollama, Python, Node.js или Rust для запуска готовой Windows-версии. Не меняй main напрямую, не выполняй merge без разрешения. Не удаляй пользовательские данные. Не утверждай, что Windows проверена без фактического запуска.

Репозиторий: adrewgeroiv15888-dot/VOD-Coach-PRO
Базовая ветка: main
Рабочая ветка: feature/full-commercial-release
Проверь актуальный main и исходный SHA, создай рабочую ветку. Изучи инструкции репозитория, документацию, CI и существующие реализации. Делай логические коммиты. Веди IMPLEMENTATION_STATUS.md: этап, задача, статус, компоненты, тесты, проблемы, блокеры. Тесты добавляй на каждом этапе.

Особое внимание: vodcoach/, server.py, local_training.py, web/, tools/cs2-replay-viewer/, frontend/, ReplayScene.ts, main.ts, SQLite, parser, AI provider, PyInstaller, Windows installer, GitHub Actions. Найди актуальные пути самостоятельно.

# ЭТАП 1. АУДИТ И СТАБИЛИЗАЦИЯ
Проследи весь путь Demo import → parsing → normalization → storage → analysis → replay → UI → AI → history. Для каждого дефекта найди первопричину, воспроизведение, исправление и регрессионный тест.
Проверь все вкладки, особенно:
- 2D не играет автоматически, игроки скачут, меняют размер и выбор, HUD меняет порядок;
- нижние этажи, смерть на карте, killfeed и расположение HUD;
- белая 3D-карта, материалы, модели, анимации, 404 при подготовке;
- локальный сервер, бесконечные проверки, зависания, сериализация, normalize_snapshots is not defined;
- ADR, utility, история раундов, вкладки под sidebar, AI без привязки к эпизодам и переходов в replay.

# ЭТАП 2. ЕДИНАЯ АРХИТЕКТУРА ДАННЫХ
Единая модель для frontend, AI, 2D, 3D и статистики: Match, Team, Player, Round, PlayerSnapshot, KillEvent, DamageEvent, WeaponEvent, GrenadeEvent, BombEvent, EconomySnapshot, Position, ReplayTimeline, TacticalEpisode, CoachingInsight. Стабильные ID, match_id, round_id, tick, timestamp, player_id, team_id, position, source, quality/provenance при наличии. Единые координаты и время. Отсутствующие данные — null/unavailable с причиной, а не ноль. Версионирование схемы и совместимые миграции.

Проверь parser pipeline и зависимости; заменяй парсер только при измеримом обосновании, при необходимости введи адаптеры. Обрабатывай обычные CS2, FACEIT, Premier при поддержке формата, неполные и повреждённые demo, версии, overtime, смену сторон, рестарты, отключения, переподключения, замены, tickrate. Стадии: проверка файла, события, snapshots, нормализация, статистика, replay, тактический анализ, сохранение. Реальный прогресс, отмена, retry, без блокировки UI. Fingerprint файла и версия анализатора для дедупликации и кеша.

# ЭТАП 3. СТАТИСТИКА И MATCH OVERVIEW
Единый расчёт K/D/A, K/D, ADR, KAST, HS%, opening kills/deaths, opening success, first duel won/attempts, trade kills, traded/untraded deaths, multi-kills, clutches, damage, utility damage, flash assists, enemies flashed, friendly flash impact, weapon/AWP performance, CT/T, economy, buy type, round contribution, impact. Для каждой метрики — формула, источник, применимость, ограничения, missing data. ADR: корректный урон и учитываемые раунды, явные правила friendly fire, overkill и неполных раундов. Не путай damage с попаданиями, utility usage с utility kills. Smoke, flash, HE, molotov/incendiary, decoy: количество, доступный эффект, урон, ослепление, командный эффект, оставшиеся гранаты. Unit tests с известными ожидаемыми значениями.
Match Overview: карта, счёт, команды, дата, длительность, результат, источник demo, повторный анализ, готовность replay; таблица игроков, K/D/A, ADR, KAST, opening duels, impact, события, динамика счёта и экономика. История раундов с итоговым счётом каждого, реальной причиной победы (elimination, explosion, defuse, time), открытием раунда, фильтрами CT/T и выбором игрока.

# ЭТАП 4. 2D REPLAY
Один playback clock для всех элементов. Play/pause, автоматическое воспроизведение, seek, смена раунда, предыдущие/следующие события, скорости 0.5x, 1x, 1.5x, 2x, 4x, 8x, timeline, время раунда, стабильный выбор и фиксация игрока, переходы к убийству, смерти, гранате и эпизоду. Пауза останавливает всё, seek детерминированно восстанавливает состояние. Интерполяция snapshots, стабильные player IDs, сортировка, постоянный размер маркеров, без скачков, телепортаций, самопереключений и перезапуска анимаций при обновлении UI. Смерть, наблюдение, отключение, пропуски snapshots.
Карты Mirage, Inferno, Nuke, Ancient, Anubis, Dust2 и остальные с имеющимися ресурсами: world-to-radar transform, масштаб, смещение, ориентация, этажи, границы. Nuke upper/lower, автоматический этаж выбранного игрока и ручной выбор. Не подставляй случайные изображения.
Единый HUD для 2D/3D: CT слева, T справа, счёт и таймер по центру, карта в основной области, управление снизу. Nickname, HP, armor, оружие, гранаты, kit, alive/dead, выбранный игрок; стабильный порядок в раунде. После смерти skull, отметка места смерти, killfeed, синхронное состояние. Клик по карте и HUD выбирает одного игрока. Не показывай Steam ID вместо доступного nickname.
Killfeed: attacker, victim, weapon, headshot и доступные признаки. Траектории гранат, smoke, molotov, HE, flash, plant, defuse, explosion с корректными временными интервалами; seek не накапливает старые эффекты.

# ЭТАП 5. 3D REPLAY
Исправь существующий pipeline: геометрия, координаты, материалы, текстуры, UV, normals, lighting, environment, модели, анимации, масштаб, камера, загрузка ресурсов и ошибки. Не маскируй белую карту однотонным материалом. Используй только разрешённые ресурсы; не распространяй игровые ассеты без прав. Если нужна локальная CS2, реализуй подготовку из доступных локальных ресурсов и объясни пользователю.
Lifecycle: не подготовлена → проверка → подготовка → готово / ошибка / повторить. Без бесконечных запросов и необъяснённых 404. Cache с версиями карты и движка, реальный прогресс, быстрая повторная загрузка.
Корректные пространственные модели игроков, idle/walk/run/crouch/jump/shoot/reload/switch/death при доступных данных; приближения обозначай честно. Плавность, направление, оружие, стабильная идентичность, смерть в нужный момент, без проваливания и изменения масштаба. Свободная spectator camera, follow player, выбор, переход к событию, общий обзор, мышь, zoom, ограничения геометрии где применимо. Общая timeline с 2D: сохраняй раунд, tick, игрока, play/pause и скорость. Единый HUD. Звуки событий только при наличии разрешённых ресурсов; не обещай восстановить отсутствующую голосовую связь.

# ЭТАП 6. ТАКТИЧЕСКИЙ АНАЛИЗ
Не список выигранных/проигранных раундов, а анализ решений: распределение игроков, пространство, opening, преимущество, trade, изоляция, ротации, utility, entry, lurk, удержание, execute, retake, post-plant, экономика, save, время, синхронизация. Каждый вывод: раунд, начало/конец, участники, факты, контекст, интерпретация, уверенность, ссылка replay. Разделяй Fact, Conclusion, Hypothesis. Не считай любую смерть ошибкой и отсутствие trade автоматически плохой игрой. Учитывай дистанции, доступные линии обзора, время, гранаты, численность, позиции, безопасный trade, экономику, роль, доступную информацию. AWPer может задержать атаку и создать преимущество; два opening kills при проигранном раунде не означают вину игрока. Не выдумывай коммуникацию и намерения.
TacticalEpisode: заголовок, раунд, интервал, тип, участники, описание, evidence, рекомендация, Watch in 2D/3D. Категории: successful opening, lost advantage, unnecessary re-peek, poor spacing, strong trade setup, utility opportunity, late rotation, post-plant mistake, clutch decision, defensive delay. Только реальные эпизоды.

# ЭТАП 7. AI COACH
Provider abstraction, основной DeepSeek с конфигурируемой моделью, возможность других провайдеров, Ollama опционально. Без AI работают импорт, статистика, 2D/3D, правила, история и базовые рекомендации. LLM интерпретирует структурированные данные, не выдумывает статистику.
Роли AWPer, Entry, Support, Lurker, IGL, Rifler, Anchor, Rotator; роль по сторонам/раундам, ручной выбор, не определять по одному оружию. AWPer: позиции, opening attempts, first duel success, repositioning, re-peek, save AWP, контроль пространства, экономика, пистолет/rifle без AWP. Rifler: movement, counter-strafe, остановка перед выстрелом, crosshair placement, дистанция, burst/tap/spray, peeking, positioning, trade spacing — только при достаточных данных. Не утверждай, что наблюдал то, чего demo не содержит.
Отчёт: Match verdict, What you did well, Main problems, Critical episodes, Role-specific analysis, Individual mistakes, Team context, Training plan, Next match focus (до 3 приоритетов). Evidence references для значимых замечаний, валидные переходы к раунду/времени в 2D/3D. Валидация структурированного ответа, контролируемый retry или ошибка. UI: игрок, роль, статус, вердикт, сильные/слабые стороны, приоритеты, эпизоды, рекомендации, план, Watch in 2D/3D, Open round, Compare episodes, вопросы по матчу и истории. При нехватке данных сообщай. Компактный контекст, выборка эпизодов, кеш, учёт токенов/стоимости, лимиты и защита от повторного запуска.

# ЭТАП 8. HISTORY И PLAYER DEVELOPMENT
Match History: карта, дата, счёт, результат, K/D, ADR, opening duels, игрок, роль, статус; поиск, фильтры, сортировка, открытие, повторный анализ, удаление с подтверждением. Персистентность после перезапуска.
Player Development: ADR, K/D, opening success, first duel, clutch, trade, utility, survival, CT/T, роль; размер выборки, сравнение последних и длительного периода. Повторяющиеся ненужные peeks, потеря opening advantage, post-plant, utility, isolated deaths, AWP repositioning — с подтверждающими матчами и эпизодами, без сильных выводов по одному матчу.
Training Plan: цель, причина, длительность, выполнение, критерий улучшения, связанные эпизоды, приоритет, отметка выполнения, история, повторная оценка по новым матчам. Не случайные упражнения на аим.

# ЭТАП 9. CAPTAIN KNOWLEDGE / COACHING KNOWLEDGE
Расширяемая база принципов, ролей, концепций, карт, позиций, ситуаций, рекомендаций, подтверждённых эпизодов, заметок. Локальный режим, архитектура будущей общей облачной базы. Разделяй общие знания, данные игрока/матча, гипотезы и проверенные выводы. Не называй сохранение данных обучением нейросети. Импорт профессиональных demos — отдельный pipeline с проверкой источника, прав и качества, без фиктивной базы.

# ЭТАП 10. UI/UX REDESIGN
Визуальная система Tactical Intelligence: fresh, premium, tactical, clean, dense but readable, professional esports, desktop-first. Глубокий графит, тёмные нейтральные поверхности, оранжевый акцент, холодный синий CT, тёплый оранжевый/золотой T, зелёный положительный, красный критический. Без кислотного неона, чрезмерных градиентов, свечения, стекла и рамок. Единые typography, spacing, colors, surfaces, borders, radii, icons, buttons, tabs, tables, charts, tooltips, loading/empty/error states.
Sidebar отдельная область, workspace занимает остаток, без вкладок под sidebar. Collapsible sidebar, компактная навигация, активная вкладка, заголовок, контекст матча, адаптивность. Не хаотичные absolute coordinates. Replay HUD без неудобной прокрутки. Проверка 1280x720, 1366x768, 1920x1080, 2560x1440 и Windows scaling.
Навигация: Match Overview, Tactical Analysis, 2D Replay, 3D Replay, AI Coach, Key Moments, Player Comparison, Weapons, Utility, Economy, Match History, Player Development, Training, Settings. Убери дублирующие Players и Rounds, если функциональность встроена. Оптимизируй число вкладок без потери функций.
Дизайн вкладок:
- Overview: счёт, карта, таблица, round timeline, показатели, переход к анализу.
- Tactical: эпизоды, фильтры, мини-карта, evidence, объяснение, replay.
- 2D/3D: максимальная сцена, одинаковые компактные HUD, killfeed, timeline, управление; камера для 3D.
- AI Coach: отчёт, выводы, приоритеты, эпизоды, чат.
- Key Moments: multi-kills, clutches, opening, ошибки, utility, переходы.
- Comparison: два игрока, шкалы, статистика, роли, CT/T, эпизоды.
- Weapons: kills, damage, accuracy если доступна, AWP/rifle/pistol.
- Utility: типы, количество, эффект, damage, flash, оставшиеся гранаты, траектории.
- Economy: раунды, buy types, equipment value, save, потери, влияние.
- History: список, поиск, фильтры, открытие.
- Development: динамика, паттерны, сильные стороны, выборка.
- Training: план, упражнения, прогресс, эпизоды.
- Settings: язык, тема, replay, пути, AI provider, хранение, диагностика, аккаунт.
Все элементы функциональны.

# ЭТАП 11. LOCAL-FIRST И CLOUD
Без аккаунта и интернета: импорт, статистика, 2D, подготовленный 3D, история, локальный тактический анализ. Абстракция Local Storage / Cloud Storage, единая бизнес-логика, возможность синхронизации.
Реальный cloud backend: аккаунты, профили, история, результаты, jobs, AI usage, тарифы, подписки, синхронизация, настройки. Не макеты endpoint. Отдельные worker jobs для тяжёлого анализа, status, progress, cancellation, retry, timeout, ошибки, идемпотентность. Локальная конфигурация разработки. Не утверждай, что production развёрнут без фактического развёртывания.

# ЭТАП 12. КОММЕРЧЕСКАЯ МОДЕЛЬ
Конфигурируемые тарифы и entitlements из единого источника:
Free: лимит анализов, базовая статистика, 2D, базовые рекомендации.
Pro: расширенная история, AI Coach, 3D, эпизоды, аналитика, персональный план.
Team: командные профили, несколько игроков, командная аналитика, совместные отчёты, инструменты тренера.
Не зашивай цены/лимиты в десятки компонентов. Платёжный provider integration: checkout, subscription status, renewal, cancellation, failed payment, восстановление доступа, управление подпиской. Sandbox/test mode. Не активируй реальные платежи без credentials и разрешения. Никакой кнопки, просто выставляющей Pro. При отсутствии ключей честное состояние недоступности.
Учёт AI requests, input/output tokens, стоимости, demo, времени обработки, хранения, повторных анализов. Кеш, лимиты тарифов, защита от повторов, ограничение контекста, бюджеты. Отчёт себестоимости анализа на основе конфигурации цен провайдера, не выдумывай актуальные цены.

# ЭТАП 13. PERFORMANCE
Измерь до/после: parsing, normalization, statistics, tactical analysis, 2D/3D preparation, AI request. UI не зависает, replay не блокирует UI, повторное открытие из кеша, плавное 2D, стабильное 3D, отсутствие утечек, освобождение ресурсов. Целевой ПК RTX 5070, Ryzen 7 7800X3D, 32 GB RAM, Windows 11. Цель подготовки replay до минуты в типичном случае, если достижимо. Lazy loading, кеширование, не загружай все карты и ресурсы на старте.

# ЭТАП 14. WINDOWS RELEASE
Артефакты VODCoachPRO.exe и VODCoachPRO_Setup.exe. PyInstaller, frontend assets, backend startup, parser dependencies, 3D viewer, bundled resources, local DB, пути с кириллицей и пробелами, первый запуск, restart, uninstall, upgrade. Без Ollama и без бесконечной проверки облака. Понятная диагностика вместо traceback. Пользовательские данные отдельно от установки, обновление сохраняет историю.
GitHub Actions: backend tests, frontend build, TypeScript, Windows build, packaging, artifact upload, smoke tests. Исправь exit code 1, не отключай тесты ради зелёного CI, не скрывай ошибки continue-on-error без обоснования. Проверяй артефакты. Если текущая среда не Windows, используй Windows runner и честно укажи результаты.

# ЭТАП 15. TESTING
Unit, integration, parser, statistics, replay timeline, coordinate transform, round state, frontend, AI validation, storage migrations, E2E, packaging smoke. Replay: play/pause/seek/speed/round/player/death/killfeed/grenades/floors/2D↔3D. Статистика: ADR, KAST, opening, trade, utility, overtime, sides, incomplete rounds. Реальные fixtures, test_demo.dem и другие доступные. Если FACEIT demo нет, укажи ограничение, не заявляй проверку FACEIT.
E2E: установка → запуск → импорт → анализ → Overview → счёт и статистика → 2D Play → выбор игрока → seek → 3D с сохранением времени → tactical episode → AI при настроенном provider → training → перезапуск → история → offline. Зафиксируй результат каждого шага.
Визуальное тестирование: если доступны browser automation/screenshots, проверь все основные вкладки, overlap, overflow, читаемость, HUD, layout, loading/error/empty. Sidebar не перекрывает workspace. 2D и 3D в динамике, не только скриншот. Не утверждай визуальную проверку без фактической проверки.

# ЭТАП 16. ЗАВЕРШЕНИЕ
Документация: README, architecture, local development, Windows build, demo pipeline, replay, AI setup, local/cloud, subscriptions, testing, limitations, release checklist. Соответствие фактическому коду.
Финальная регрессия всего проекта: parser→stats/replay, replay→episodes→AI→training, history→development, local→cloud, account→subscription, Windows build→resources. Устрани регрессии.

КРИТЕРИИ ГОТОВНОСТИ
Core: demo импортируется, анализ завершается, статистика корректна, результаты сохраняются, нет зависаний.
Replay: 2D автоматически играет, игроки не скачут, выбор стабилен, HUD/killfeed/этажи работают, 3D карта с материалами и событиями, синхронизация 2D/3D.
AI: выводы на данных, эпизоды, роль, конкретные рекомендации, без выдумок, не обязателен для базовой работы.
UX: все вкладки в workspace, нет перекрытий и пустых кнопок, единая современная система, без фиктивных данных.
Commercial: локальный режим, проверенный cloud backend, аккаунты, тарифы/entitlements, подписки в test mode, учёт расходов, отдельная production-конфигурация.
Release: тесты, Windows build, установщик, документация, известные ограничения. Если критерий не выполнен, не объявляй его выполненным.

ПОРЯДОК: аудит → данные → статистика → 2D → 3D → tactical → AI → history/development → knowledge → UI → local/cloud → commercial → performance → Windows → testing → final regression. Тесты на каждом этапе. При необходимости меняй порядок с обоснованием.

ФИНАЛЬНЫЙ ОТЧЁТ
- Implementation summary: что реально реализовано.
- Branch and commits: ветка и SHA.
- Completed stages: статус каждого этапа.
- Test results: команды, passed/failed/skipped.
- Windows artifacts: реально созданные файлы и где получить.
- Remaining blockers: что не завершено и почему.
- External configuration: ключи, серверы, лицензии, production settings.
- Known limitations: ограничения demo и ресурсов.
- Release readiness: local MVP, local production, cloud beta, commercial production отдельно, без необоснованных 100%.

Начинай с изучения актуального репозитория и сразу переходи к реализации. Выполни весь доступный объём, а не очередной roadmap. Если нужны внешние credentials, реальные платежи, лицензии или отсутствующие ресурсы, реализуй всё доступное и перечисли конкретные блокеры. Не проси вручную выполнять доступные тебе действия. Не меняй main и не выполняй merge без разрешения.
