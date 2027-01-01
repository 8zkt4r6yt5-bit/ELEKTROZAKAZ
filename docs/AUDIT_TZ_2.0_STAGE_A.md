# Аудит проекта ЭлектроЗаказ — Этап A (ТЗ 2.0)

**Дата:** 2027-01-01  
**База:** локальный runtime `1.1.0-rc1` (канон: `app/main_full.py` / `main_impl.py`, 51846 байт)  
**Remote PR №4:** ветка `release/1.1.0-b2` — **неполная** (части `impl_parts` p05–p10 и `static/js/app.js` ещё не на HEAD)

## 1. Карта компонентов

| Компонент | Состояние | Примечание |
|-----------|-----------|------------|
| FastAPI backend (`main_impl`) | Работает локально | accept, assign/reassign, lockout IP, JWT sv |
| SQLite + aiosqlite | Работает | BEGIN IMMEDIATE на accept/assign |
| Auth (bcrypt, JWT, session_version) | Работает | lockout 30/2 по (login, IP) |
| WebSocket hub | Есть | order events, force_disconnect |
| Frontend PWA (index, app.js, sw) | Есть локально | вкладки feed/orders/mine/people/chat/profile |
| Тесты B1/B2/API/sessions | Есть | локально PASS |
| Windows start.bat | Есть | smoke на чистом Windows **не** прогнан |
| Remote GitHub runtime | **Неполный** | loader строгий; p00–p04, p11 есть; p05–p10 нет |

## 2. Роли и API (факт)

**Диспетчер (admin):** заказы CRUD/publish, assign+reassign, users active, invites, stats, messages, history.  
**Электрик:** list orders, respond/withdraw, **accept**, status transitions (assigned→in_progress→awaiting_confirm), messages, profile.

Статусы: `draft, new, has_responses, assigned, in_progress, awaiting_confirm, done, cancelled`  
(в ТЗ 2.0 названия другие — нужна явная карта соответствия, не ломка без согласования).

## 3. Что уже закрыто относительно ТЗ 2.0

- Атомарное принятие заказа + concurrent 409.
- Переназначение диспетчером (`reassign=true`) + история.
- Lockout по (login, IP); XFF только при trusted proxy.
- Независимость сессий (session_version, тесты).
- История заказа, сообщения API, stats API, фото, WS.
- Тема (localStorage), кнопка «Принять», start.bat/sh.
- Документация: README, USER/ADMIN, MIGRATIONS, LIMITATIONS, TEST_REPORT, SECURITY_AUDIT (частично).

## 4. Пробелы (приоритет)

### P0 — блокируют эксплуатацию / публикацию
1. **Догрузить remote:** `impl_parts/p05–p10` + `static/js/app.js` (без этого CI падает, app не стартует с remote).
2. **Windows smoke-test** на чистом окружении — не выполнен.
3. **Открытые дефекты входа** (инкогнито; вход Electric после logout диспетчера) — **не** объявлены решёнными.

### P1 — обязательные по ТЗ 2.0
4. Восстановление пароля (token, TTL, one-time) — **нет** endpoint.
5. Админский безопасный сброс пароля — **нет**.
6. Регистрация/логин по телефону с нормализацией и проверкой — план есть, runtime **не** внедрён.
7. Разведение вкладок Лента/Заказы/Мои — UI есть, нужна UX-проверка.
8. Уведомления: WS есть; push/SMS — нет (документировать).
9. Категория заказа — поля нет.
10. Виджет погоды Иркутск — нет (опционально, graceful degrade).

### P2 — качество / 2.0 polish
11. Полноценный чат UX — базовые messages есть.
12. Статистика «Сводка» — API stats есть, UI уточнить.
13. Резервное копирование/restore — документировать + проверить.
14. SECURITY.md; CSRF если cookie-сессии.
15. Версия: сейчас `1.1.0-rc1`; ТЗ целится в **2.0** — согласовать после P0/P1.

## 5. Тесты (локально, 2027-01-01)

| Набор | Результат |
|-------|-----------|
| test_b2_accept_lockout | 11 PASS |
| test_b2_reassign_and_lockout_ip | 12 PASS |
| test_b1 / sessions / api | ранее PASS; полный прогон в CI после публикации кода |
| Windows UI / start.bat | **NOT TESTED** |
| Инкогнито / браузер | **NOT TESTED** |
| SMS / push | **NOT TESTED** |

## 6. Вывод

База **1.1.0-rc1** закрывает ядро заказов (accept/reassign/lockout/sessions).  
До продукта по ТЗ 2.0: полная публикация кода, Windows smoke, password recovery, open auth issues, UX разделов, phone login, честный TEST_REPORT.

**Следующий шаг:** догрузить `p05–p10` + `app.js` → зелёный CI → Этап B.

Не force push. main не трогать. PR не merge. 2.0 не объявлять готовым.
