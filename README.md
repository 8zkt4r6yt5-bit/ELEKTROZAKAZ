# ЭлектроЗаказ 1.0.9

Закрытая диспетчерская электромонтажных заказов (Иркутск).

## Запуск

1. Python 3.10+
2. `start.bat` (Windows) или `./start.sh` (Linux)
3. http://127.0.0.1:8765
4. **admin / admin123** → обязательная смена пароля

## 1.0.9 (безопасность)

- Заметки откликов **не** пишутся в `order_history.detail`
- Для не-админов `action=responded` в истории всегда с пустым `detail` (в т.ч. legacy 1.0.8)
- Заметки доступны только в `responses.note` с ролевой фильтрацией
- Регрессионные тесты на утечку через полный JSON

## Тесты

```bash
python tests/test_api.py
```

См. `TEST_REPORT.md`, `SECURITY_AUDIT.md`, `LIMITATIONS.md`, `.env.example`.
