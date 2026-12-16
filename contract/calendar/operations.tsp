// Операции/эндпоинты API, сгруппированные в интерфейсы.

import "@typespec/http";

using Http;

namespace CallCalendar;

@doc("HTML-оболочка фронтенда; данные загружаются через API.")
model HtmlPage {
  @header contentType: "text/html";
  @body body: string;
}

@doc("302 — HTML-редирект.")
model HtmlRedirect {
  @statusCode statusCode: 302;
  @header location: string;
}

@doc("403 — доступ запрещён на HTML-маршруте (например, CSRF-проверка формы).")
model HtmlForbidden {
  @statusCode statusCode: 403;
  @header contentType: "text/html";
  @body body: string;
}

@route("/")
interface Site {
  @get
  @summary("UI календаря")
  @doc("Статическая оболочка гостевой страницы; данные загружаются только через API. Выставляет cookie csrftoken.")
  index(): HtmlPage | MethodNotAllowed;
}

@route("/owner/")
interface OwnerSite {
  @get
  @summary("UI страницы владельца")
  @doc("Оболочка страницы владельца; типы встреч и брони загружаются через API. Требует Django-сессию владельца: анонимный GET перенаправляется (302) на /owner/login/ и оболочку не получает. Выставляет cookie csrftoken.")
  owner(): HtmlPage | HtmlRedirect | MethodNotAllowed;
}

@route("/owner/login/")
interface OwnerLogin {
  @get
  @summary("Форма входа владельца")
  @doc("HTML-форма входа (username/password) с CSRF-токеном. Выставляет cookie csrftoken.")
  loginForm(): HtmlPage | MethodNotAllowed;

  @post
  @summary("Вход владельца")
  @doc("Проверяет username/password из HTML-формы (application/x-www-form-urlencoded: username, password, csrfmiddlewaretoken). Корректные учётные данные создают Django-сессию владельца и перенаправляют (302) на /owner/; неверные — не создают сессию и показывают отказ в HTML-форме. Запрос без валидного CSRF-токена получает 403 и сессию не создаёт.")
  login(): HtmlRedirect | HtmlPage | HtmlForbidden | MethodNotAllowed;
}

@route("/owner/logout/")
interface OwnerLogout {
  @post
  @summary("Выход владельца")
  @doc("Завершает Django-сессию владельца и перенаправляет (302) на /owner/login/. Только POST с валидным CSRF-токеном: не-POST — 405, без валидного CSRF — 403; в обоих случаях сессия не завершается.")
  logout(): HtmlRedirect | HtmlForbidden | MethodNotAllowed;
}

@route("/api/owners/")
interface Owners {
  @get
  @summary("Список владельцев")
  @doc("Сценарий владельца: источник owner_id для списков типов встреч и броней.")
  list(): Owner[] | MethodNotAllowed;
}

@route("/api/event-types/")
interface EventTypes {
  @get
  @summary("Список типов встреч владельца")
  @doc("Сценарий владельца: показать типы встреч выбранного владельца. owner_id — int32; невалидное значение — 400. Неизвестный owner даёт пустой список.")
  list(@query owner_id?: int32): EventType[] | BadRequest | MethodNotAllowed;

  @post
  @summary("Создание типа встречи")
  @doc("Сценарий владельца: добавить тип встречи. Требуется Django-сессия владельца (анонимно — 401 JSON с Error, без HTML-редиректа) и валидный CSRF-токен (X-CSRFToken; без него — 403 JSON с Error, тип не создаётся). owner_id должен быть равен 1 (id единственного Owner); любой другой owner_id, включая несуществующий, — 403 JSON с Error. title — непустая строка, description — строка или отсутствует, duration_minutes — только 30; невалидное тело — 400. Редактирование и удаление типов встреч в v1 не входят.")
  create(@body body: EventTypeCreate): CreatedEventType | BadRequest | Unauthorized | Forbidden | MethodNotAllowed;
}

@route("/api/slots/")
interface Slots {
  @get
  @summary("Доступные слоты")
  @doc("date — YYYY-MM-DD (Europe/Moscow), день в [today, today + 14]. Слоты 9:00–18:00 по сетке :00/:30; прошедшее время — isAvailable false. event_type_id необязателен: если задан, проверяется принадлежность owner_id, иначе слоты считаются для владельца. Невалидные/отсутствующие параметры, неизвестный owner_id, неизвестный или чужой event_type_id, неверная дата или дата вне окна — 400.")
  list(
    @query owner_id: int32,
    @query event_type_id?: int32,
    @query date: plainDate,
  ): Slot[] | BadRequest | MethodNotAllowed;
}

@route("/api/bookings/")
interface Bookings {
  @get
  @summary("Список записей")
  @doc("Только для владельца: требуется Django-сессия владельца (анонимно — 401 JSON с Error, без HTML-редиректа и без данных Booking). owner_id — int32; невалидное значение — 400; owner_id, не равный 1 (id владельца сессии), — 403 JSON с Error; без owner_id возвращает записи владельца сессии. Возвращает все записи владельца (confirmed и cancelled), упорядочено по старту Slot; страница владельца показывает их со статусами.")
  list(@query owner_id?: int32): Booking[] | BadRequest | Unauthorized | Forbidden | MethodNotAllowed;

  @post
  @summary("Создание бронирования")
  @doc("Старт — по сетке :00/:30 в рабочих часах 9:00–18:00 (Europe/Moscow; последний старт 17:30). Окно — календарными днями [today, today + 14] (Europe/Moscow), прошлое отклоняется. Наивный slotStartAt трактуется как Europe/Moscow. Тип встречи — либо event_type_id владельца, либо customEventType с обязательным owner_id; оба одновременно или ни одного — 400. Успешный ответ 201 содержит непрозрачный подписанный guestToken, привязанный к созданной Booking.")
  create(@body body: BookingCreate): CreatedBooking | BadRequest | SlotConflict | MethodNotAllowed;

  @post
  @route("my/")
  @summary("Мои брони по гостевым токенам")
  @doc("Гостевой сценарий: возвращает только Booking, чьи предъявленные guestToken валидны и соответствуют существующим записям (confirmed и cancelled), без дублей, упорядоченно по старту Slot. Без токенов, с невалидными или чужими токенами — 200 и пустой список, без раскрытия чужих данных. Email идентификатором не является. guestToken в ответе не эхо-возвращается.")
  my(@body body: MyBookingsRequest): Booking[] | BadRequest | MethodNotAllowed;

  @post
  @route("{id}/cancel/")
  @summary("Отмена записи")
  @doc("Отмена авторизуется совпадающим guestToken этой Booking или Django-сессией владельца её owner_id (owner_id=1). Неизвестный id — 404 с Error; существующая чужая Booking без совпадающего токена и без сессии владельца её owner_id — 403 JSON с Error «Можно отменять только свои записи» (факт существования записи раскрывается осознанно). Своя Booking — 200 со статусом cancelled, идемпотентно для уже cancelled; своя прошедшая Booking (start ≤ now) — 400, статус не меняется. Отмена по сессии владельца требует валидный X-CSRFToken: без него — 403 JSON с Error, Booking не меняется. Гостевая отмена по токену без сессии владельца CSRF-токен не требует.")
  cancel(
    @path id: int32,
    @body body?: CancelBookingRequest,
  ): Booking | BadRequest | Forbidden | NotFound | MethodNotAllowed;
}
