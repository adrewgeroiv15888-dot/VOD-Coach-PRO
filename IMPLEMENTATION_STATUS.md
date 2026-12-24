# Commercial release · 476c1f7
Проверки включают tests/test_release.py накопительно. Статус относится к указанной части этапа.
| Этап | Изменение и границы | Дополнительные тесты | Результат |
|---|---|---|---|
| 1 | Аудит. Store изолирует повреждённый JSON истории. Основной путь jobs → parser → engine → Store → server → web и AI | tests/test_store_telemetry.py | 5 passed in 0.32s |
| 2 | Версия 1 временной шкалы и происхождение событий. Совместимое чтение старых отчётов | tests/test_go_parser.py tests/test_core.py | 48 passed in 0.72s |
| 3 | WinReason из Go и накопительный счёт. Метрики personal и rounds | tests/test_personal.py tests/test_core.py | 51 passed in 0.64s |
| 4 | 2D скорость, поиск событий, этаж и CT слева | tests/test_map_hud.py tests/test_ui_jsdom.py | 9 passed in 8.00s |
| 5 | Обмен состоянием 2D и 3D, повтор загрузки. Оригинальные VPK требуют CS2 | tests/test_replay_visual_pipeline.py tests/test_map_hud.py | 22 passed in 0.31s |
| 6 | Эпизоды первых дуэлей, размена и потери преимущества с фактами и интервалом. Видимость и намерения не выводятся | tests/test_micro_analysis.py tests/test_personal_situations.py | 12 passed in 0.17s |
| 7 | Роли, вопрос, структурированный разбор с проверкой ссылок и ключа кеша. Нет live AI | tests/test_cloud_ai.py tests/test_full_demo_ai_and_hltv_top30.py tests/test_deepseek_response.py | 27 passed in 0.24s |
| 8 | История, сортировка, повторный импорт, подтверждение удаления, средние по выборкам | tests/test_store_telemetry.py tests/test_store_telemetry_cleanup.py | 13 passed in 0.60s |
| 9 | Личные заметки отделены от фактов, подтверждение прав в UI. Юридическая проверка внешняя | tests/test_pro_knowledge.py tests/test_pro_knowledge_api.py | 15 passed in 0.79s |
| 10 | Экономика, фильтры сторон, компактная навигация | tests/test_ui_jsdom.py tests/test_app_shell.py | 18 passed in 7.98s |
| 11 | Локальный cloud API, учётные записи, профиль, изоляция, JobManager и загрузка результатов. Один процесс API | tests/test_service.py tests/test_sync.py | 13 passed in 0.99s |
| 12 | Stripe test checkout и портал, тарифные ограничения и учёт токенов. Sandbox и AI без ключей не вызваны | tests/test_service.py tests/test_cloud_ai.py | 24 passed in 1.27s |
| 13 | Группировка контактов за один проход. Медиана на Mirage из 500 прогонов 0.197 → 0.077 мс. Нет профиля RTX | tests/test_stage_b1_jobs.py | 28 passed in 11.61s |
| 14 | Windows проверка переустановки с пробелами и кириллицей, тест структуры артефактов. Runner через PR | tests/test_app_shell.py tests/test_replay_visual_pipeline.py | 32 passed in 0.72s |
| 15 | Реальная DEM и происхождение событий, E2E Chromium. Отдельная проверка API с двумя аккаунтами. | test_real_demo, test_release, test_service до расширения проверки Team | 20 passed и 1 real cloud passed |
| 16 | Документация, итоговые проверки и выпускной барьер | pytest, Ruff, tsc, Vite, Actions | см. PR и результаты запуска по SHA |

## Границы проверки

- Mirage, 23 раунда. DEM пользователя не включена в исходники. Запуск на других картах, специальных версиях протокола и сценариях с заменой игроков требует отдельного корпуса.
- Chromium проверял навигацию и управление реплеями. Для проверки 3D-перехода использовались реальные кадры и тестовая геометрия без оригинальных VPK. Исходная карта, анимации агентов и реальные линии видимости не подтверждены.
- У учётных записей есть отдельный сервис. Промышленное развёртывание, сквозной UX авторизации desktop, работающая оплата, реальные ответы AI, нагрузочный и независимый аудит безопасности не подтверждены.
- Неполные этапы и порядок проверки описаны в docs/COMMERCIAL.md. Прохождение CI не снимает ограничения выпуска.
