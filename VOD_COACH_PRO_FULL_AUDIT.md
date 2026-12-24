# VOD COACH PRO — технический аудит и журнал исправлений

**Дата аудита:** 2026-12-22  
**Репозиторий:** https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO  
**Ветка:** `feature/local-dev-environment`  
**Pull Request:** https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO/pull/19  
**Проверенный commit:** `fe5a1bd334dd44d7c696fb07f2b46929142db6bb`  
**База PR:** `feature/tier1-micro-coach`  
**Состояние PR:** open / draft / не слит  
**main:** не изменялась

## 1. Результат Windows CI

Проверка GitHub Actions: [run #847](https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO/actions/runs/51145348660)

Окружение:
- Windows Server 2025 runner.
- Python 3.12.10.
- Node.js 24.
- Go 1.26.3 (из `go.mod`).
- PyInstaller 6.22.3.

Результаты:
- Python: **172 passed, 6 skipped**, 29.76 s.
- Go: parser tests passed; serializer tests passed; `go build` passed.
- TypeScript: `tsc --noEmit` passed.
- Embedded 3D viewer: production build passed.
- Source2Viewer: скачивание и SHA-256 verification passed.
- npm audit: **0 vulnerabilities** (29 packages).
- PyInstaller: EXE собран.
- PE validation: passed.
- EXE self-test без Python в PATH: passed.
- GUI smoke test с обязательным WebView2 (без browser fallback): passed.
- Portable ZIP: created.
- Inno Setup installer: compiled.
- Silent install / запуск установленного EXE / uninstall: passed.
- SHA-256 checksums: created and verified.
- Uploaded artifact: downloaded in a separate job; content/checksum verification passed.

**Общий результат run #847: success.**

### Пропущенные тесты

Шесть skipped — это интеграционные проверки из `tests/test_real_demo.py`, помеченные `skipif` при отсутствии реального CS2 DEM-файла. Это не ошибки тестов. Без реального DEM нельзя подтвердить end-to-end parsing, статистику и синхронизацию на настоящем матче.

## 2. Исправленные проблемы

| ID | Приоритет | Компонент | Проблема | Исправление |
|---|---|---|---|---|
| FIX-001 | P1 | CI / tests | Регрессионный тест проверял только старую строку cache v2 и давал ложный failure после изменения regex | Тест приведён в соответствие с v2/v3 cache routes |
| FIX-002 | P1 | Local Training / SQLite | Один SQLite connection использовался синхронными FastAPI endpoints из разных worker threads без сериализации транзакций | Добавлен общий reentrant lock; добавлен конкурентный тест на 60 записей |
| FIX-003 | P1 | DEM processing / security | GZIP/BZIP2/ZSTD распаковывались без верхнего предела размера; сжатый файл мог исчерпать диск | Общий streaming helper с лимитом 4 GiB, очисткой частичного файла и HTTP 413; добавлены тесты |
| FIX-004 | P1 | API / security | `/api/ollama/models` принимал произвольный URL из запроса и мог использоваться как SSRF proxy | Endpoint использует только URL из локальных настроек; добавлен regression test |
| FIX-005 | P1 | 3D diagnostics | Для сжатой DEM временный файл создавался до создания каталога `3d_replay`, что приводило к FileNotFoundError при первом diagnostics запросе | Каталог создаётся до распаковки; добавлен тест compressed DEM diagnostics |
| FIX-006 | P2 | Shared Knowledge | Значение URL в Settings указывало на устаревшую ветку корпуса | Default URL направлен на актуальный corpus ref; добавлен тест |
| FIX-007 | P2 | Source2 asset cache | Ключ cache использовал mtime с точностью до секунды; одинаковый размер файла и изменение в пределах секунды могли оставить устаревший cache | Введён cache v3 с `st_mtime_ns`; обратная совместимость маршрутов сохранена |
| FIX-008 | P1 | Import/export | Import bundle мог начать запись до проверки всех записей; некорректный поздний элемент оставлял частичный импорт. Export записывался непосредственно в целевой файл | Валидация всего bundle до записи, лимит 512 MiB / 100 000 записей, atomic export через временный файл; добавлены тесты |
| FIX-009 | P1 | Windows CI | PowerShell мог продолжить выполнение после ошибки native command; последующая успешная команда скрывала ошибку Go/TypeScript/frontend build | Явная проверка `$LASTEXITCODE` после Go tidy/test/build, npm install, TypeScript и Vite build |
| FIX-010 | P1 | Windows GUI smoke test | WebView failure мог маскироваться fallback запуском обычного браузера | Добавлен режим `VODCOACH_REQUIRE_WEBVIEW=1`; CI требует реального встроенного WebView |
| FIX-011 | P1 | npm dependencies | В UI test tree обнаружены 2 high vulnerabilities через старые jsdom/parse5 версии | jsdom обновлён до 31.3.0; package-lock обновлён; повторный npm audit показал 0 уязвимостей |
| FIX-012 | P2 | Go serializer | `ReplayDataToProto(nil)` приводил к panic вместо контролируемой ошибки; отсутствовали Go unit tests serializer/parser | Добавлен nil guard и Go round-trip tests для protobuf; добавлены тесты missing/invalid DEM |
| FIX-013 | P2 | Repository hygiene | Не было корневого `.gitignore` для локальных секретов, DEM, БД и build outputs | Добавлен `.gitignore` |

## 3. Дополнительные замечания по коду

### Backend и данные
- Local Training — локальный SQLite-набор примеров, retrieval/evaluation и JSONL export. Он **не изменяет веса LLM автоматически**.
- Cloud database selector сохраняет предпочтение, но полноценный cloud backend не реализован.
- Локальные API работают в контексте desktop-приложения; не следует выставлять сервер наружу в сеть.
- В Windows API keys шифруются DPAPI; не-Windows storage path требует отдельной проверки перед использованием на других ОС.
- Python dependency tree не проходил отдельный pip-audit в этом CI run; npm audit проверен и чистый.

### DEM parser и analysis
- Синтетические и unit/integration tests проходят.
- Реальные DEM-dependent tests пропущены из-за отсутствия fixture.
- DEM не содержит raw mouse input и полного crosshair command stream. Нельзя достоверно утверждать точную траекторию мыши, точное намерение игрока или последовательность input-команд только по DEM.
- Любые aim/movement выводы должны оставаться в пределах доступных телеметрических данных и обозначаться как эвристика, если нет прямого подтверждения.

### 3D Replay Viewer
- Go parser и protobuf serializer собираются и тестируются.
- PBR materials, lighting/shadows, CT/T GLB loading, tick-based events и clean/analysis modes реализованы в коде.
- Smoke/fire/HE/flash эффекты остаются реконструкциями/аппроксимациями, а не оригинальными Source 2 particle systems.
- Bullet tracers не должны синтезироваться, если точные траектории отсутствуют в DEM.
- Vite build предупреждает о крупном JS chunk: **716.22 kB minified / 189.97 kB gzip**. Сборка проходит, но дальнейшее code splitting/lazy loading улучшит начальную загрузку.
- В 3D frontend нет committed `package-lock.json`; CI использует `npm install`, поэтому транзитивные версии могут меняться в пределах semver ranges.

## 4. Что не подтверждено реальным игровым окружением

Это не объявляется исправленным или проверенным:

1. Экспорт реальной Mirage/Dust2/Ancient геометрии, материалов и текстур из установленного CS2 VPK/PAK.
2. Экспорт CT/T agent models и наличие корректных idle/walk/run clips на конкретной CS2 установке.
3. Синхронизация камеры, игроков, анимаций и эффектов на реальном DEM с реальными Source 2 assets.
4. Визуальная pixel-level проверка WebGL сцены в браузере с реальными картами.
5. Сравнение координат Source 2 ↔ Three.js на реальном игровом map asset.
6. Полный runtime тест с реальной DEM fixture.

CI проверяет установку Source2Viewer и целостность бинарного файла, но runner не содержит пользовательскую CS2 installation/VPK/PAK и реальный матч. Поэтому успешная Windows сборка не является доказательством полного CS2 visual fidelity.

## 5. Оставшиеся технические задачи аудита

| ID | Приоритет | Задача | Почему не подтверждена |
|---|---|---|---|
| AUDIT-001 | HIGH | Реальный DEM end-to-end regression suite | В CI нет разрешённой реальной DEM fixture; 6 tests skipped |
| AUDIT-002 | HIGH | Source2Viewer export against installed CS2 VPK/PAK | На GitHub runner нет пользовательской CS2 установки |
| AUDIT-003 | MEDIUM | Browser/WebGL visual regression tests | GUI smoke проверяет запуск приложения/WebView, но не pixel output сцены |
| AUDIT-004 | MEDIUM | Lazy loading / splitting 716 kB viewer bundle | Build warning не блокирует приложение, но initial bundle можно уменьшить |
| AUDIT-005 | MEDIUM | Lockfile для 3D viewer frontend | Сейчас CI использует semver resolution через npm install |
| AUDIT-006 | MEDIUM | pip-audit / Python dependency vulnerability report | В этом CI run проверен npm audit, отдельный Python advisory scan не запускался |

## 6. Текущее состояние GitHub

- Рабочая ветка: `feature/local-dev-environment`.
- Проверенный commit: `fe5a1bd334dd44d7c696fb07f2b46929142db6bb`.
- PR #19 остаётся open / draft.
- Base: `feature/tier1-micro-coach`.
- `main` не изменялась.
- Ничего не сливалось.
- Windows artifacts доступны в Actions run #847.

## 7. Итог

На проверенном commit полный доступный Windows CI pipeline завершился успешно: Python/Go tests, TypeScript, frontend build, EXE, standalone self-test, embedded WebView, ZIP, installer, silent install/uninstall и artifact verification.

Это подтверждает работоспособность Windows packaging pipeline и проверяемых автоматических тестов. Это **не** подтверждает полную визуальную точность CS2 Replay Viewer на реальной CS2 установке и DEM — эти проверки требуют соответствующих локальных игровых ресурсов и fixture.
