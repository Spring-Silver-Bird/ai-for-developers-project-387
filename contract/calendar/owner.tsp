// Сущность Owner (GLOSSARY: Owner).

namespace CallCalendar;

@doc("Владелец календаря (GLOSSARY: Owner). В v1 единственный Owner имеет id 1; владелец входит через Django-сессию (ADR-0009).")
model Owner {
  id: int32;
  name: string;
  /** Email владельца. */
  email: string;
}
