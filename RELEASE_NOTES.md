# Release Notes 1.1.0-rc1

- Атомарное принятие заказа электриком + concurrent 409
- Переназначение диспетчером (`reassign=true`)
- Lockout 30/2 мин по (login, IP); XFF только от trusted proxy
- JWT session_version, отзыв при смене пароля / disable
- Документация запуска Windows, миграции, ограничения
- Полный набор автотестов (см. TEST_REPORT.md)
