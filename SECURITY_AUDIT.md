# SECURITY_AUDIT — ЭлектроЗаказ 1.0.9

Исходная база: ELEKTROZAKAZ_1.0.8_FINAL.zip  
SHA256: 23741218cdc02db819927c6f7e517371f915f535d855b14427352c83fa169bed

## Критическая проблема (исправлена)

| Поле | Значение |
|------|----------|
| Риск | Высокий — утечка личных заметок электриков |
| Место | `app/main.py` → `respond_order()` → `_hist(..., body.note[:200])` |
| Канал | `GET /api/orders/{id}/history` без фильтрации `detail` для assignee |
| Исправление | 1) `_hist(..., "")` — заметка не пишется в историю; 2) для non-admin при `action==responded` `detail=""` при выдаче |
| Тест | `SECRET_NOTE_*` отсутствует в `json.dumps(history)` для B; legacy detail фильтруется |

## Проверенные области (автотесты)

- История / отклики / карточка / список — без чужих note
- Admin сохраняет доступ к notes в responses и legacy history detail
- Outsider C → 403 на history
- WS ticket 4401, parallel ticket, race after hub.connect
- Assign parallel, invite parallel, inactive assign
- Photos ACL, corrupt reject
- Session revoke on password change / disable

## Остаточные риски / NOT TESTED

- Windows 10 E2E, Android/iPhone PWA, HTTPS-прокси — не выполнялись в этой среде
- Полный ручной обход всех маршрутов глазами вне автотестов — ограничен автотестами
- Логи сервера на предмет телефонов/JWT — не аудировались production-логгером

## Маршруты (кратко)

| Маршрут | Admin | Electrician | Server check |
|---------|-------|-------------|--------------|
| GET history | full | assignee only; responded.detail cleared | role + assigned_to |
| GET order | full notes | own note only | _order_dict filter |
| POST respond | — | yes | role electrician |
| GET files/orders | assignee/admin | assignee | can_access_order_private |
| WS message | targeted | targeted | hub.send_to |
