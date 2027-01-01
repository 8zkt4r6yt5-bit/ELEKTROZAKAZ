# Статус загрузки 1.1.0-b2 в ветку release/1.1.0-b2

## На ветке (GitHub)
- CHANGELOG.md, TEST_REPORT.md, README.md
- app/config.py (version 1.1.0-b2, login_max_attempts=30, login_lockout_minutes=2)
- app/auth.py (lockout_retry_after_seconds, format_retry_message)
- SHA256SUMS_1.1.0-b2.txt

## Полный код (обязательный для аудита)
Полная сборка в архиве **ELEKTROZAKAZ_1.1.0-b2.zip** (передаётся пользователем / Grok chat):

```
SHA256: aa9b817f20089a5a5f6fd98f5c41183723d94fcbfc1ba69571eb87b74e42c9ef
```

В ZIP есть: app/main.py (POST /accept), static/js/app.js (кнопка «Принять заказ»),
tests/test_b2_accept_lockout.py, docs/AUDIT_TZ_STAGE_A.md, все остальные модули.

## Почему не весь код через API
Лимит payload GitHub connector для push_files (~50KB/файл, main.py ≈47KB + остальное).
Догрузка main/js/tests продолжается по мере возможности; ZIP — канонический источник полной сборки.

## Тесты (перезапуск на полном локальном коде, Linux/Python 3.12)
```
test_b2_accept_lockout.py  11 PASS
test_b1_auth_lockout.py    13 PASS
test_sessions_lockout.py   17 PASS
test_api.py                32 PASS
compileall + node --check  OK
```

## PR
https://github.com/8zkt4r6yt5-bit/ELEKTROZAKAZ/pull/4  (Draft, не merge)
