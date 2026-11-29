# CloudStudy — облачная система онлайн-обучения

Демонстрационный учебный проект: веб-интерфейс, REST API, PostgreSQL, Redis, фоновый worker и Adminer. В проекте 6 контейнеров.

## Возможности
- регистрация и вход, серверная сессия-токен;
- каталог курсов и запись на курс;
- просмотр урока и отметка завершения;
- персональный прогресс обучения;
- создание курсов администратором;
- фоновая обработка события записи через Celery + Redis;
- просмотр БД через Adminer;
- CI-проверка приложения и публикация Docker-образов в Docker Hub через GitHub Actions.

## Быстрый запуск (Docker Compose)
1. Установить Docker Desktop (Windows/macOS) или Docker Engine + Compose plugin (Linux).
2. Распаковать проект, открыть терминал в корне `online-learning-cloud`.
3. Скопировать `.env.example` в `.env`. Для локальной демонстрации значения можно оставить, но пароль администратора следует заменить.
4. Выполнить `docker compose up -d --build`.
5. Открыть http://localhost:8080. Документация API: http://localhost:8080/docs. Adminer: http://localhost:8081.
6. Проверить контейнеры: `docker compose ps`; логи: `docker compose logs -f api worker`.

### Учетные данные администратора по умолчанию
Email: `admin@lms.local`  
Пароль: `ChangeMe123!`

Для обычного пользователя нажать «Создать аккаунт». Пароль должен содержать не менее 8 символов.

### Adminer
Сервер: `db`  
Пользователь: `lms`  
База: `lms`  
Пароль: значение `DB_PASSWORD` из `.env` (по умолчанию `lms_password`).

## Проверка функций
1. Зарегистрировать студента и войти.
2. Нажать «Записаться на курс».
3. Открыть урок и отметить его завершение.
4. Убедиться, что процент прогресса изменился.
5. Войти администратором и создать курс.
6. Посмотреть `docker compose logs -f worker`: при записи на курс worker обрабатывает событие.

## Состав контейнеров
| Контейнер | Назначение |
|---|---|
| web (Nginx) | Раздача HTML/CSS/JS и reverse proxy к API |
| api (FastAPI) | Бизнес-логика и REST API |
| db (PostgreSQL) | Пользователи, курсы, уроки и прогресс |
| redis | Брокер фоновых задач |
| worker (Celery) | Обработка события записи на курс |
| adminer | Администрирование БД через браузер |

Сеть `lms-net` обеспечивает DNS-обнаружение контейнеров по именам сервисов. PostgreSQL и Redis не публикуются на хостовые порты.

## Docker Swarm — запуск в режиме кластера

Swarm — встроенный в Docker режим управления приложением на одном или нескольких компьютерах (узлах).
Compose запускает контейнеры по описанию для одного Docker-хоста; Swarm управляет сервисами, количеством копий,
перезапусками и распределением по узлам.

### Основные понятия
- **Node (узел)** — компьютер/сервер с Docker Engine, подключённый к кластеру.
- **Manager** — узел, который хранит состояние кластера и распределяет задания.
- **Worker** — узел, который получает задания и запускает контейнеры. Manager тоже может запускать контейнеры.
- **Service (сервис)** — описание того, что должно работать: образ и нужное количество копий.
- **Task (задача)** — конкретный экземпляр сервиса, назначенный узлу.
- **Replica (реплика)** — копия сервиса. `replicas: 2` означает две копии одного сервиса.
- **Overlay network** — виртуальная сеть для связи сервисов на разных узлах.
- **Registry** — хранилище готовых Docker-образов.

### Зачем Docker Hub
Docker Hub — облачный Registry для хранения публичных или приватных Docker-образов.
Образ — шаблон приложения, контейнер — запущенный экземпляр этого образа.
Мы отправляем собранные образы в Docker Hub, а узлы Swarm скачивают их оттуда.
Образ, который лежит только на вашем ноутбуке, другой сервер скачать не сможет.

### Подготовка и запуск
1. Создайте на Docker Hub два репозитория: `cloudstudy-api` и `cloudstudy-web`.
2. Войдите в Docker Hub командой `docker login`.
3. Из корня проекта соберите и отправьте образы (замените `YOUR_DOCKERHUB_USERNAME`):
```bash
docker build -t YOUR_DOCKERHUB_USERNAME/cloudstudy-api:1.0 ./app
docker build -t YOUR_DOCKERHUB_USERNAME/cloudstudy-web:1.0 -f nginx/Dockerfile .
docker push YOUR_DOCKERHUB_USERNAME/cloudstudy-api:1.0
docker push YOUR_DOCKERHUB_USERNAME/cloudstudy-web:1.0
```
4. На сервере-manager выполните `docker swarm init`.
5. Для подключения других серверов получите команду: `docker swarm join-token worker`.
   Выполните выданную Docker команду на каждом дополнительном сервере.
6. В `swarm-stack.yml` замените `YOUR_DOCKERHUB_USERNAME` на имя пользователя Docker Hub, затем:
```bash
docker stack deploy --with-registry-auth -c swarm-stack.yml cloudstudy
docker stack services cloudstudy
docker service ls
docker service ps cloudstudy_api
docker service ps cloudstudy_web
```
7. Откройте `http://localhost:8080`.

Удалить стек: `docker stack rm cloudstudy`. Выйти из одноузлового Swarm после удаления стека: `docker swarm leave --force`.

`replicas: 2` у Web и API показывает масштабирование. Один физический компьютер с двумя репликами — это демонстрация управления копиями, но не отказоустойчивость при поломке компьютера.
В текущем учебном файле PostgreSQL и Redis закреплены за manager-узлом; Swarm сам по себе не делает базу данных отказоустойчивой.
Для реального многосерверного использования нужны резервные копии, надёжное хранилище БД, секреты, TLS и проверка восстановления.
В Swarm `depends_on` не задаёт порядок готовности сервисов: приложение должно уметь повторять подключение к БД.

## CI/CD — что автоматизируется

**CI (Continuous Integration)** — автоматическая сборка и проверка изменений после отправки кода.
**CD (Continuous Delivery/Deployment)** — доставка готовых артефактов и/или автоматическое обновление работающего сервера.
В данном проекте настроены CI-проверка и публикация образов в Docker Hub. Автоматического SSH-деплоя на удалённый сервер пока нет.

### Как работает `.github/workflows/ci.yml`
1. Вы отправляете код (`git push`) в ветку `main` или создаёте Pull Request в `main`.
2. GitHub Actions запускает временный компьютер с Ubuntu.
3. Job `test` собирает все сервисы командой `docker compose up -d --build`.
4. Workflow ждёт ответ API `http://localhost:8080/api/health`. Если ответа нет — проверка падает.
5. Временное окружение удаляется командой `docker compose down -v`.
6. Только после успешного теста, при push в `main`, job `publish` входит в Docker Hub и публикует два образа.
7. Для Pull Request образы не публикуются. Для публикации используются теги `latest` и SHA конкретного коммита.

### Настройка секретов GitHub
В репозитории GitHub откройте Settings → Secrets and variables → Actions → New repository secret:
- `DOCKERHUB_USERNAME` — имя пользователя Docker Hub;
- `DOCKERHUB_TOKEN` — Access Token, созданный в настройках безопасности Docker Hub.

Токен не записывайте в код и не отправляйте в Git. Файл `.env` также не публикуйте: создайте его из `.env.example` и задайте собственные пароли.

GitHub Actions выполняет автоматические шаги; Docker Hub хранит образы; Swarm скачивает образы и запускает их на серверах. Это три разных роли.

## Полезные команды
```bash
docker compose ps
docker compose logs -f api
docker compose logs -f worker
docker compose restart api
docker compose down
docker compose down -v   # УДАЛИТЬ контейнеры и данные БД/Redis
```
