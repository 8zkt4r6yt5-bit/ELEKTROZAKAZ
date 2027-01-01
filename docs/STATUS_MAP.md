# Карта статусов заказов (1.1.0-rc1 ↔ формулировки ТЗ 2.0)

Код в БД/API | Подпись UI | Близкий термин ТЗ 2.0 | Кто меняет
---|---|---|---
`draft` | Черновик | (черновик) | только диспетчер
`new` | Новый | Новый / Ожидает принятия | диспетчер (publish)
`has_responses` | Есть отклики | Ожидает принятия (с откликами) | система при respond
`assigned` | Назначен мастер | Принят электриком / Переназначен | accept / assign / reassign
`in_progress` | В работе | В работе | электрик (assignee)
`awaiting_confirm` | Ожидает подтверждения | Ожидает уточнения / подтверждения | электрик
`done` | Выполнен | Выполнен | диспетчер
`cancelled` | Отменён | Отменён | диспетчер

## Разрешённые переходы (ALLOWED_TRANSITIONS)

### electrician
- assigned → in_progress
- in_progress → awaiting_confirm

### admin
- awaiting_confirm → done | cancelled
- assigned → cancelled | in_progress
- in_progress → cancelled | awaiting_confirm
- new | has_responses | draft → cancelled
- done | cancelled → (нет reopen по умолчанию)

## Особые операции
- accept (электрик): free new/has_responses → assigned (атомарно)
- assign (диспетчер): free → assigned; reassign=true → смена исполнителя
- publish: draft → new
- respond: new → has_responses

Переименование enum в БД — только с миграцией и согласованием.
