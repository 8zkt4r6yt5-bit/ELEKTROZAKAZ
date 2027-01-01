# Скачать сборку 1.1.0-rc1

GitHub connector Grok **не умеет** прикреплять binary ZIP как Release Asset.
Полный код RC1 передаётся файлом:

**Имя:** `ELEKTROZAKAZ_1.1.0-rc1.zip`  
**SHA256:** `4a5c2150733601b283af3924a40f5abfb1a8497f9286b241157e35d3798e1aea`  
**Размер:** 94528 байт  
**Корень внутри:** `ez_rc1/`

## Как получить Валере (ChatGPT)
1. Пользователь скачивает ZIP из чата с Grok (кнопка файла / вложение).
2. Пользователь **прикрепляет этот ZIP** сообщением в ChatGPT.
3. Проверка: `sha256sum ELEKTROZAKAZ_1.1.0-rc1.zip` → должно совпасть с суммой выше.

## Содержимое (для сверки)
- `app/main.py` — accept, reassign, trusted-proxy client_ip
- `static/js/app.js` — «Принять заказ»
- `tests/test_b2_*.py`
- документация README, TEST_REPORT, LIMITATIONS

PR: https://github.com/8zkt4r6yt5-bit/ELEKTROZAKAZ/pull/4
