# Маркетплейс · REST API

Учебный проект по FastAPI, вариант 4. Пользователь может выставить товар, загрузить фото, собрать заказ из нескольких позиций и оставить отзыв. API проверяет остатки, пересчитывает скидку и доставку, возвращает товар на склад при отмене заказа.

## Запуск через Docker Compose

Нужны Docker с Compose v2 и Python 3.12 для генерации локальных секретов. Выполните в каталоге проекта один раз первую команду и затем запустите стек.

```sh
python setup_env.py
docker compose up --build -d
docker compose ps -a
```

Без Python скопируйте .env.example в .env и замените JWT_SECRET, POSTGRES_PASSWORD и S3_SECRET случайными строками из 64 латинских букв и цифр. Настройки читаются при запуске. Файл .env исключён из Git. В Windows вместо python можно использовать py -3.12.

- [Swagger UI](http://localhost:8000/docs) и [OpenAPI](http://localhost:8000/openapi.json).
- [Консоль MinIO](http://localhost:9001) использует S3_KEY и S3_SECRET из .env.
- PostgreSQL 16 хранит данные в томе pgdata, MinIO хранит фото в photos. Сервис bucket создаёт закрытый бакет и завершается с кодом 0. Приложение создаёт таблицы при старте.
- Для просмотра журналов выполните `docker compose logs -f api`. Команда `docker compose down` остановит стек и сохранит тома. При повторном запуске используйте тот же .env.

## Быстрый сценарий в Swagger

1. В POST /auth/register отправьте имя, email и пароль из примера ниже. Требуется минимум 8 символов и максимум 72 байта UTF-8.
2. В POST /auth/login отправьте email и пароль. Скопируйте access_token без кавычек, нажмите **Authorize**, вставьте токен без префикса Bearer.
3. Создайте товар через POST /products. Запомните id. В POST /products/{key}/photo подставьте этот id и выберите PNG или JPEG размером до 5 МиБ и 12 Мп. GET по тому же адресу вернёт JPEG.
4. Создайте заказ через POST /orders. Повторите покупку после исчерпания остатка и проверьте ответ 409. Удалите заказ через DELETE /orders/{key} и проверьте восстановление остатка.
5. Для обновления сессии отправьте refresh_token в POST /auth/refresh. Сохраните оба новых токена. Повторное применение старого refresh_token вернёт 401. По умолчанию access действует 15 минут, refresh действует 7 дней.

## Пример в PowerShell

Используйте свободный email при повторной регистрации.

```powershell
$api = 'http://localhost:8000'
$json = 'application/json'
$login = @{email='demo@example.org'; password='Demo-pass-123'}
$registration = $login.Clone()
$registration.name = 'Alex'
Invoke-RestMethod "$api/auth/register" -Method Post -ContentType $json -Body ($registration | ConvertTo-Json)
$pair = Invoke-RestMethod "$api/auth/login" -Method Post -ContentType $json -Body ($login | ConvertTo-Json)
$headers = @{Authorization="Bearer $($pair.access_token)"}
$product = Invoke-RestMethod "$api/products" -Method Post -Headers $headers -ContentType $json -Body '{"name":"Keyboard","price":500000,"stock":2}'
$cart = @{address='Moscow, 12'; items=@(@{product_id=$product.id; quantity=2})}
$order = Invoke-RestMethod "$api/orders" -Method Post -Headers $headers -ContentType $json -Body ($cart | ConvertTo-Json -Depth 4)
$order
Invoke-RestMethod "$api/products?available=true&limit=10&offset=0"
Invoke-RestMethod "$api/rates/USD"
```

Для отзыва отправьте POST /reviews с авторизацией и JSON `{"product_id":1,"rating":5,"text":"Удобная клавиатура"}`. Замените 1 на id созданного товара.

## Правила расчёта

Все суммы в копейках. Пример выше создаёт заказ на 1 000 000 копеек. При сумме от 10 000 ₽ применяется скидка 10% с округлением до ближайшей копейки вверх при половине. Доставка бесплатна при сумме после скидки от 5 000 ₽, иначе стоит 299 ₽. Итого в примере 900 000 копеек, или 9 000 ₽.

Заказ содержит от 1 до 100 разных товаров по 1–1 000 штук. Существующие позиции сохраняют цену покупки, новые получают текущую цену. Изменение количества списывает или возвращает разницу. PUT заказа заменяет адрес и весь состав. Последнюю позицию можно удалить только вместе с заказом. В учебной модели заказ можно редактировать и отменять до удаления, статусов оплаты и отгрузки нет.

PostgreSQL блокирует строки товаров через SELECT FOR UPDATE в порядке id. При нехватке товара вся транзакция откатывается. Если два покупателя одновременно заказывают последнюю единицу, только один получает 201. SQLite подходит для одиночных демонстраций и не обеспечивает такую же блокировку строк.

## Методы и права

Для каждой коллекции поддерживаются GET и POST, для элемента по id поддерживаются GET, PUT и DELETE. В путях ниже key означает id ресурса, pid означает id товара.

| Коллекция | Чтение и изменение | Фильтры |
| --- | --- | --- |
| /users | Регистрация открыта. Список для вошедших, изменение и удаление только своего профиля. Почта доступна через /users/me | q по имени |
| /products | Чтение открыто. Создание после входа, изменение и фото только продавцом | q по названию, available=true |
| /orders | Только собственные заказы | minimum по итогу в копейках |
| /orders/{key}/items | Только владелец заказа. Путь элемента заканчивается на /{pid}. POST принимает product_id и quantity, PUT принимает quantity | product_id |
| /reviews | Чтение открыто. Один отзыв на пару пользователь–товар. Изменение только автором | product_id |

Все списки принимают limit от 1 до 100 и offset от 0, по умолчанию 20 и 0. Пример запроса — GET /products?q=key&available=true&limit=5&offset=0.

GET /rates/USD возвращает код валюты, дату курса и цену одной единицы в рублях в виде десятичной строки. Адаптер делит Value на Nominal из ежедневного XML ЦБ РФ. Курс справочный, заказ оплачивается в рублях.

Ответы об ошибках содержат code, message и request_id. Идентификатор также доступен в X-Request-ID и журнале. Коды 401 и 403 означают проблемы с входом и правами, 404 — отсутствие ресурса, 409 — конфликт остатков, уникальности или внешних ключей, 413 и 415 — ошибки файла, 422 — ошибку входных данных, 502 — сбой интеграции.

## Архитектура

- app/routes.py описывает HTTP-контракты. app/dependencies.py собирает зависимости через Depends.
- app/services.py отвечает за доступ, bcrypt, выдачу JWT, резервирование остатков и расчёты. Хеширование и преобразование изображений вынесены в отдельные потоки.
- app/repositories.py содержит запросы SQLAlchemy и транзакцию на запрос. app/models.py описывает внешние ключи. User связан с Product через seller_id, с Order и Review через user_id. OrderItem связывает Order и Product составным ключом. Review также ссылается на Product. Refresh хранит одноразовый идентификатор сессии.
- app/schemas.py содержит модели Pydantic. app/main.py настраивает CORS, журнал и обработчики исключений.
- app/adapters.py изолирует HTTPX и S3. В базе хранится ключ фото. При замене или удалении фото старые объекты остаются в бакете, для длительной эксплуатации нужна очистка невостребованных файлов.

## Локальный запуск и тесты

В Windows выполните команды ниже. Пропустите setup_env.py, если .env уже создан. На Linux и macOS замените .venv/Scripts/python на .venv/bin/python.

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python setup_env.py
.venv/Scripts/python -m unittest -v
.venv/Scripts/python -m uvicorn app.main:app --reload
```

Локальный запуск использует SQLite. Для фото дополнительно запустите `docker compose up -d minio bucket`. Для обращения к ЦБ нужен интернет. Список параметров и пояснения приведены в .env.example.

По умолчанию тесты создают SQLite в памяти и подменяют ответ ЦБ. Для проверки гонки задайте TEST_DATABASE_URL с префиксом postgresql+asyncpg:// для отдельной тестовой базы. Для проверки фото задайте TEST_S3 с адресом отдельного S3-эмулятора, бакетом products и ключом и паролем testing. Тесты оставляют данные во внешних тестовых сервисах. GitHub Actions собирает стек, проверяет /docs и запускает базовые тесты.

## Публикация из Windows

В распакованном каталоге с установленными Git и GitHub CLI запустите `powershell -ExecutionPolicy Bypass -File .\publish.ps1`. Скрипт предложит вход через браузер, покажет имя аккаунта и запросит YES перед созданием публичного репозитория marketplace-api. Требуется доступ к созданию репозитория и публикации workflow. Скрипт работает с новой папкой без .git и выводит ссылку для сдачи.
