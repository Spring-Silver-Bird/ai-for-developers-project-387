// Сущность Booking (GLOSSARY: Booking).

namespace CallCalendar;

@doc("Запись гостя на слот (GLOSSARY: Booking).")
model Booking {
  id: int32;
  /** Отсутствует, если гость выбрал свой тип встречи. */
  event_type_id?: int32;
  /** Название типа встречи на момент брони (для своего типа — введённое гостем). */
  eventTypeTitle: string;
  /** Описание своего типа встречи, если гость его указал. */
  eventTypeDescription?: string;
  /** Тема разговора, указанная гостем отдельно от типа встречи. */
  conversationTopic?: string;
  owner_id: int32;
  slotStartAt: utcDateTime;
  guestName: string;
  /** Email гостя. */
  guestEmail: string;
  status: "confirmed" | "cancelled";
}

@doc("Booking в ответе на создание (201): дополнительно содержит непрозрачный подписанный guestToken, привязанный к этой Booking (ADR-0010).")
model BookingWithToken extends Booking {
  @doc("Непрозрачный подписанный токен этой Booking; возвращается только в ответе 201, не раскрывается в списках, отмене и «Моих бронях».")
  guestToken: string;
}

@doc("Тело операции «Мои брони»: предъявленные гостевые токены.")
model MyBookingsRequest {
  @doc("Сохранённые гостевые токены. Отсутствие, пустой список, невалидные или чужие токены дают 200 и пустой список.")
  guestTokens?: string[];
}

@doc("Тело отмены Booking: гостевой токен этой записи для авторизации без сессии владельца.")
model CancelBookingRequest {
  @doc("guestToken, выданный при создании этой Booking. Не нужен владельцу с Django-сессией своего owner_id. Невалидный или чужой токен отмену не авторизует.")
  guestToken?: string;
}

@doc("Свой тип встречи гостя: сохраняется только в брони и не становится EventType владельца.")
model CustomEventType {
  title: string;
  description?: string;
}

@doc("Тело создания записи. Нужно передать либо event_type_id, либо customEventType (для него обязателен owner_id).")
model BookingCreate {
  event_type_id?: int32;
  /** Нужен для своего типа встречи; для EventType выводится из event_type_id. */
  owner_id?: int32;
  customEventType?: CustomEventType;
  /** Необязательная тема разговора; пробелы по краям удаляются, пустая после этого строка считается отсутствием темы. */
  conversationTopic?: string;
  slotStartAt: utcDateTime;
  guestName: string;
  /** Email гостя. */
  guestEmail: string;
}
