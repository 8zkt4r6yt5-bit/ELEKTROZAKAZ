# TEST_REPORT — 1.1.0-b2 (reassign + IP lockout)

**Среда:** Linux, Python 3.12, FastAPI TestClient  
**Дата перезапуска:** 2027-01-01  

## Команды

```bash
python tests/test_b2_reassign_and_lockout_ip.py
python tests/test_b2_accept_lockout.py
python tests/test_b1_auth_lockout.py
python tests/test_sessions_lockout.py
python tests/test_api.py
python -m compileall -q app tests
node --check static/js/app.js
node --check static/sw.js
```

## Результаты (фактический прогон)

| Набор | Результат |
|-------|-----------|
| test_b2_reassign_and_lockout_ip.py | **12 PASS**, 0 FAIL |
| test_b2_accept_lockout.py | **11 PASS**, 0 FAIL |
| test_b1_auth_lockout.py | **13 PASS**, 0 FAIL |
| test_sessions_lockout.py | **17 PASS**, 0 FAIL |
| test_api.py | **32 PASS**, 0 FAIL |
| compileall / node --check | **OK** |

## Что покрыто новыми тестами

- Переназначение после self-accept (`reassign=true`)
- История `reassigned`, права бывшего/нового исполнителя
- Lockout по паре (login, IP): чужой IP не блокирует жертву
- 429 + `retry_after_seconds` для того же IP
- Другой логин не затрагивается

## NOT TESTED

- Windows UI / start.bat
- Реальный браузер / инкогнито
- Восстановление входа после истечения окна (симуляция временем в БД частично в b1)
- GitHub Release Asset upload
