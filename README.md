# AeroGo Web — чат-бот на Python

Веб-чат с ИИ-наставником по беспилотникам. Сервер написан на Python без внешних библиотек, интерфейс открывается в браузере.

Пользователям не нужно ничего устанавливать: достаточно ссылки. Сервер должен работать на компьютере, школьном сервере или VPS.

## Что внутри

- `server.py` — HTTP-сервер и вызовы нейросетей: GigaChat, Gemini.
- `index.html` — интерфейс чата с переключателем нейросетей.
- `avatar.png` — аватар AeroGo в сообщениях и иконка вкладки браузера.
- `system_prompt.txt` — характер AeroGo.
- `russian_trusted_root_ca_pem.crt` — сертификат Минцифры для GigaChat.
- `.env` — ключи нейросетей.
- `Dockerfile`, `docker-compose.yml`, `aerogo-web.service` — запуск на сервере.

## Выбор нейросети

Под шапкой есть переключатель: **GPT-OSS · Gemini · Qwen · Llama · GigaChat**. По умолчанию выбран GPT-OSS. Выбранная нейросеть отвечает на сообщения, её название и статус показаны в шапке. Выбор запоминается в браузере.

Qwen, GPT-OSS и Llama работают через Cloudflare Workers AI. У Qwen одна модель — **Qwen3 27B**, поэтому дополнительный список моделей не показывается.

| Нейросеть | Ключ в `.env` | Модель по умолчанию |
| --- | --- | --- |
| GPT-OSS | `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN` | `@cf/openai/gpt-oss-120b` |
| Gemini | `GEMINI_API_KEY` | `gemini-3.5-flash` |
| Qwen (Cloudflare Workers AI) | те же ключи Cloudflare | `@cf/qwen/qwen3.8-27b` |
| Llama | те же ключи Cloudflare | `@cf/meta/llama-4-scout-17b-16e-instruct` |
| GigaChat | `GIGACHAT_AUTH_KEY` | `GigaChat-2` |

- Ключ GigaChat — в кабинете [developers.sber.ru](https://developers.sber.ru/studio/workspaces/my-space/get/gigachat-api).
- Ключ Gemini — в [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
- Cloudflare (для Qwen) — [dash.cloudflare.com](https://dash.cloudflare.com/?to=/:account/ai/workers-ai) → Workers AI → Use REST API: там же создаётся токен и показан Account ID. Бесплатно 10 000 Neurons в день, карта не нужна; лимит общий для всех моделей.

Если ключа нет, кнопка нейросети помечена жёлтой точкой, а при попытке отправить сообщение появится подсказка, какой ключ добавить. Работает и одна нейросеть: остальные можно не заполнять.

**Важно про Gemini:** Google не обслуживает запросы из России и отвечает `User location is not supported`. Ключ при этом может быть верным — нужен сервер или сеть в поддерживаемом регионе.

Кнопка «Нарисовать» (эскиз БПЛА) по умолчанию рисует через GPT-OSS и Cloudflare Flux (`@cf/black-forest-labs/flux-1-schnell`): промпт автоматически переводится на английский моделью GPT-OSS, затем генерируется картинка. Это входит в бесплатные 10 000 Neurons.

- **GPT-OSS**, **Qwen** и **Llama** — генерируют картинку через Cloudflare Flux. Qwen и Llama — текстовые модели, поэтому для картинок используется тот же путь GPT-OSS + Flux.
- **GigaChat** — встроенный `text2image`, работает по обычному ключу. Используется только когда выбрана эта нейросеть.
- **Gemini** — модель Nano Banana 3 (`gemini-nano-banana-3`). На бесплатном тарифе Google лимит на генерацию изображений — 0 запросов в день, нужен платный тариф; из России запросы дополнительно блокируются по региону.

## Фотографии

Прикрепить фото можно скрепкой слева от поля ввода или вставить его из буфера обмена через `Ctrl+V`. Перед отправкой фото сжимается до 1280 px, превью можно убрать крестиком.

Анализирует фото **GigaChat-2-Pro** (модель со зрением, задаётся в `GIGACHAT_VISION_MODEL`), даже если в переключателе выбрана другая нейросеть. Это может расходовать платные токены GigaChat. Ответ приходит по-русски, фото сохраняется в истории чата.

## Последние чаты

Слева от кнопки «+» есть кнопка с часами — список последних чатов. В нём до 20 диалогов, новые сверху; нажатие открывает переписку и продолжает её с сохранённым контекстом. Кнопка «+» сохраняет текущий чат и начинает новый. Крестик у чата удаляет его; если удалить открытый чат, покажется стартовый экран.

История хранится в браузере (localStorage), а не на сервере: у каждого устройства и браузера своя. Если места в хранилище мало, сохранённые картинки могут не поместиться — текст при этом останется.

## Быстрый запуск на этом компьютере

Дважды щёлкните `start-web.bat` — он сам:

1. проверяет, не запущен ли сервер;
2. если нет — запускает `server.py` в отдельном окне;
3. ждёт ответа `/health`;
4. открывает [http://127.0.0.1:8000](http://127.0.0.1:8000) в браузере.

На рабочем столе лежит ярлык **AeroGo** — он делает то же самое. Сервер также добавлен в автозапуск Windows (ярлык `AeroGo Server.lnk` в папке «Автозагрузка»): после входа в систему он поднимается в фоне, поэтому ярлык сразу открывает чат. Чтобы отключить автозапуск, удалите этот ярлык через `Win+R` → `shell:startup`.

Важно: открывать нужно именно адрес **http://127.0.0.1:8000**, а не файл `index.html` двойным щелчком — иначе браузер покажет «не настроена», потому что не сможет запросить `/health`.

Если порт 8000 занят другой программой:

```
python server.py --port 8005
```

## С телефона по Wi-Fi

Сервер уже запускается с `--host 0.0.0.0` (и вручную, и через автозапуск), поэтому доступен другим устройствам в той же сети.

Откройте на телефоне:

```
http://192.168.0.102:8000
```

Этот адрес — IP этого компьютера в сети DOMRU_F231. Если роутер выдаст другой IP, узнайте новый:

```
ipconfig
```

и найдите строку «IPv4-адрес» у беспроводного адаптера. Порт 8000 разрешён в брандмауэре Windows для `python.exe`.

Телефон и компьютер должны быть в одной Wi-Fi-сети, компьютер включён. На iPhone/Android страницу можно добавить на главный экран через «Поделиться → На экран „Домой“» — она будет открываться как отдельное приложение.

Учтите: пока сервер слушает сеть, любой в этой Wi-Fi-сети может открыть чат и расходовать лимиты API. Дома это нормально, в школе или кафе лучше не оставлять доступ открытым.

## Чтобы работало из интернета

Нужен VPS или школьный сервер с постоянным адресом. Тогда ссылка работает с любого устройства, а ваш компьютер может быть выключен.

### Вариант 1. Python + systemd

Скопируйте папку на сервер:

```
scp -r aerogo-web root@ВАШ_IP:/opt/
```

На сервере:

```
adduser --disabled-password --gecos "" aerogo
chown -R aerogo:aerogo /opt/aerogo-web
cd /opt/aerogo-web
nano .env
```

В `.env` должен быть ключ GigaChat, остальные — по желанию:

```
GIGACHAT_AUTH_KEY=ваш_ключ
GIGACHAT_MODEL=GigaChat-2
GIGACHAT_VISION_MODEL=GigaChat-2-Pro
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash
GEMINI_IMAGE_MODEL=gemini-nano-banana-3
CLOUDFLARE_ACCOUNT_ID=
CLOUDFLARE_API_TOKEN=
CLOUDFLARE_MODEL=@cf/qwen/qwen3.8-27b
GPTOSS_MODEL=@cf/openai/gpt-oss-120b
LLAMA_MODEL=@cf/meta/llama-4-scout-17b-16e-instruct
CF_IMAGE_MODEL=@cf/black-forest-labs/flux-1-schnell
```

Проверьте вручную:

```
sudo -u aerogo python3 /opt/aerogo-web/server.py --host 0.0.0.0
```

Затем установите службу:

```
cp /opt/aerogo-web/aerogo-web.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now aerogo-web
systemctl status aerogo-web
```

Откройте порт 8000 в firewall и заходите по адресу `http://ВАШ_IP:8000`.

### Вариант 2. Docker

```
cd /opt/aerogo-web
docker compose up -d --build
```

Сайт будет на `http://ВАШ_IP:8000`.

### Домен и HTTPS

Для красивого адреса поставьте Nginx как reverse proxy на `127.0.0.1:8000` и выпустите сертификат Let's Encrypt. Тогда сайт откроется по `https://ваш-домен`.

## Если не работает

- **`нет ключа`** — в `.env` не заполнен ключ выбранной нейросети (`GIGACHAT_AUTH_KEY`, `GEMINI_API_KEY` или `CLOUDFLARE_API_TOKEN`).
- **`GigaChat вернул 401`** — ключ неверный или отозван.
- **`GigaChat вернул 404`** — модель недоступна, проверьте `GIGACHAT_MODEL`.
- **Gemini: `User location is not supported`** — запрос идёт из России, это ограничение Google, а не ошибка ключа.
- **Cloudflare: `Не задан CLOUDFLARE_ACCOUNT_ID`** — скопируйте Account ID на странице Workers AI → Use REST API.
- **Cloudflare: `Authentication error` или `Unable to authenticate`** — токен отозван или создан без прав Workers AI.
- **Cloudflare: `No such model`** — проверьте `CLOUDFLARE_MODEL`, список моделей в каталоге Workers AI.
- **`CERTIFICATE_VERIFY_FAILED`** — проверьте, что `russian_trusted_root_ca_pem.crt` лежит рядом с `server.py`.
- **Страница не открывается с телефона** — проверьте, что сервер запущен с `--host 0.0.0.0` и порт разрешён в брандмауэре.
- **Порт занят** — запустите на другом порту: `python server.py --port 8005`.

## Безопасность

- Не публикуйте `.env`: в нём ключи GigaChat, Gemini и Cloudflare.
- Не выкладывайте папку с `.env` в открытый репозиторий.
- Для публичного сайта желательно HTTPS и ограничение доступа, если бот только для класса.
