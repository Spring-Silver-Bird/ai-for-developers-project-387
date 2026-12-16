// Ошибки и общие типы ответов.

import "@typespec/http";

using Http;

namespace CallCalendar;

@doc("Общая ошибка API: { error: string }.")
model Error {
  error: string;
}

@error
@doc("400 — ошибка валидации запроса (параметры, сетка/слот/окно, email, поля EventType).")
model BadRequest {
  @statusCode statusCode: 400;
  @body body: Error;
}

@error
@doc("401 — требуется аутентификация владельца (JSON, без HTML-редиректа).")
model Unauthorized {
  @statusCode statusCode: 401;
  @body body: Error;
}

@error
@doc("403 — доступ запрещён (чужой owner_id или невалидный CSRF-токен).")
model Forbidden {
  @statusCode statusCode: 403;
  @body body: Error;
}

@error
@doc("404 — не найдено.")
model NotFound {
  @statusCode statusCode: 404;
  @body body: Error;
}

@error
@doc("409 — слот уже занят.")
model SlotConflict {
  @statusCode statusCode: 409;
  @body body: Error;
}

@error
@doc("405 — метод не поддерживается.")
model MethodNotAllowed {
  @statusCode statusCode: 405;
  @body body: Error;
}

// Общие типы успешных ответов с нестандартным статусом.

@doc("201 — запись создана; содержит guestToken.")
model CreatedBooking {
  @statusCode statusCode: 201;
  @body body: BookingWithToken;
}

@doc("201 — тип встречи создан.")
model CreatedEventType {
  @statusCode statusCode: 201;
  @body body: EventType;
}
