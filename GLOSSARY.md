# Календарь звонков

Сервис бронирования звонков: владельцы выставляют время, гости занимают слоты.

## Language

**Owner**:
Владелец календаря, к которому записываются на звонок.
_Avoid_: Host, User, Manager

**EventType**:
Тип встречи владельца с названием и описанием.
_Avoid_: MeetingType, Service

**Slot**:
Предложенное владельцем окно времени для записи.
_Avoid_: Window, Interval

**Booking**:
Занятый гостем слот.
_Avoid_: Reservation, Appointment, Record

**Custom event type**:
Одноразовое название и описание встречи, введённые гостем для конкретной Booking.
_Avoid_: Own type, Custom meeting

**Guest**:
Человек, бронирующий звонок.
_Avoid_: Client, Visitor, Attendee

**Guest token**:
Непрозрачный подписанный токен, который сервер выдаёт один раз в ответе на создание Booking и по которому гость получает доступ к своим броням в «Моих бронях» и отменяет их (ADR-0010).
_Avoid_: Guest id, Booking key, Secret link

**Owner session**:
Django-сессия единственного владельца после входа по форме `/owner/login/` (ADR-0009).
_Avoid_: Owner token, API key
