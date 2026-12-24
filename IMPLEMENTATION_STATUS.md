# Commercial release · 476c1f7
Проверки включают tests/test_release.py накопительно. Статус относится к указанной части этапа.
| Этап | Изменение и границы | Дополнительные тесты | Результат |
|---|---|---|---|
| 1 | Аудит. Store изолирует повреждённый JSON истории. Основной путь jobs → parser → engine → Store → server → web и AI | tests/test_store_telemetry.py | 5 passed in 0.32s |
| 2 | Версия 1 временной шкалы и происхождение событий. Совместимое чтение старых отчётов | tests/test_go_parser.py tests/test_core.py | 48 passed in 0.72s |
| 3 | WinReason из Go и накопительный счёт. Метрики personal и rounds | tests/test_personal.py tests/test_core.py | 51 passed in 0.64s |
