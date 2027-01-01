# TEST_REPORT 1.1.0-rc1

**Среда:** Linux, Python 3.12, FastAPI TestClient  
**Дата:** 2027-01-01  

## Команды
```bash
python tests/test_b2_reassign_and_lockout_ip.py
python tests/test_b2_accept_lockout.py
python tests/test_b1_auth_lockout.py
python tests/test_sessions_lockout.py
python tests/test_api.py
python -m compileall -q app tests
node --check static/js/app.js static/sw.js
```

## Результаты (фактический прогон)
| Набор | Результат |
|-------|-----------|
| test_b2_reassign_and_lockout_ip.py | 12 PASS |
| test_b2_accept_lockout.py | 11 PASS |
| test_b1_auth_lockout.py | 13 PASS |
| test_sessions_lockout.py | 17 PASS |
| test_api.py | 32 PASS |
| compileall / node --check | OK |

**Итого автоматических PASS: 85** · FAIL: 0

## NOT TESTED
Windows UI, start.bat на реальном ПК, браузер/инкогнито, wall-clock истечение lockout, SMS/push.
