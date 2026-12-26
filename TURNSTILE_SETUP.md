# Настройка Cloudflare Turnstile для URU AWARDS

В репозитории уже добавлены:
- виджет CAPTCHA в форме голосования (`index.html`);
- серверная проверка токена (`worker.js`);
- конфигурация развёртывания (`wrangler.toml`).

До настройки ключей CAPTCHA не активна, и сайт намеренно не принимает голоса.

## 1. Создать Turnstile
1. Открой Cloudflare Dashboard → Turnstile.
2. Создай виджет с именем `URU AWARDS`.
3. В Allowed Hostnames добавь `gefest87908-ux.github.io`.
4. Выбери режим Managed.
5. Скопируй Site Key и Secret Key.

## 2. Подставить Site Key в сайт
В `index.html` найди:
```js
const TURNSTILE_SITE_KEY = "PASTE_CLOUDFLARE_TURNSTILE_SITE_KEY";
const TURNSTILE_VERIFY_URL = "PASTE_CLOUDFLARE_WORKER_VERIFY_URL";
```
В первую строку вставь Site Key. Во вторую — URL Worker после его публикации, например `https://uru-awards-turnstile.<твой-subdomain>.workers.dev/`.
Site Key публичный. Secret Key в `index.html` НЕ вставлять.

## 3. Опубликовать Worker
Установи Node.js и выполни в корне репозитория:
```bash
npm install -g wrangler
wrangler login
wrangler secret put TURNSTILE_SECRET_KEY
wrangler deploy
```
На запрос `TURNSTILE_SECRET_KEY` вставь Secret Key из Cloudflare. Он сохранится в секретах Worker и не попадёт в GitHub.
В настройках Worker переменная `ALLOWED_ORIGIN` уже указана в `wrangler.toml` как `https://gefest87908-ux.github.io`.

## 4. Проверка
После публикации Worker:
1. Вставь Site Key и URL Worker в `index.html`.
2. Сохрани файл и отправь обновление в GitHub.
3. Открой опубликованный сайт, пройди CAPTCHA и проверь отправку голоса.

Важно: Turnstile защищает от автоматических запросов, но сам по себе не обеспечивает правило «один человек — один голос». Для этого нужна отдельная авторизация и серверное ограничение повторных голосов.