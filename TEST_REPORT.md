# TEST_REPORT — 1.1.0-b2

Среда: Linux, Python 3.12, FastAPI TestClient

| Набор | Результат |
|-------|-----------|
| test_b2_accept_lockout.py | **11 PASS** |
| test_b1_auth_lockout.py | **13 PASS** |
| test_sessions_lockout.py | **17 PASS** |
| test_api.py | **32 PASS** |
| compileall app tests | **OK** |
| node --check app.js, sw.js | **OK** |

## NOT TESTED
- Windows start.bat / реальный браузер
- Инкогнито / logout UI
- iPhone / Android
- Погода / HTTPS / push
