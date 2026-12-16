from typing import Optional

from sqlalchemy import Select, select

from app.models.controller import Controller
from app.models.luminaire import Luminaire
from app.models.zone import Zone


def _clean(v: Optional[str]) -> Optional[str]:
    v = (v or "").strip()
    return v[:100] or None


def controller_ids(controller_serial: Optional[str], zone_name: Optional[str]) -> Optional[Select]:
    """Підзапит id контролерів за серійним № та/або назвою вулиці; None — фільтр не задано."""
    serial, zone = _clean(controller_serial), _clean(zone_name)
    if not serial and not zone:
        return None
    q = select(Controller.controller_id)
    if serial:
        q = q.where(Controller.serial_number.contains(serial, autoescape=True))
    if zone:
        q = q.where(Controller.zone_id.in_(select(Zone.zone_id).where(Zone.zone_name.contains(zone, autoescape=True))))
    return q


def luminaire_ids(controller_serial: Optional[str], zone_name: Optional[str]) -> Optional[Select]:
    ctrl = controller_ids(controller_serial, zone_name)
    return None if ctrl is None else select(Luminaire.luminaire_id).where(Luminaire.controller_id.in_(ctrl))


def by_luminaire(query: Select, column, controller_serial: Optional[str], zone_name: Optional[str]) -> Select:
    """Відфільтрувати запит за колонкою luminaire_id."""
    ids = luminaire_ids(controller_serial, zone_name)
    return query if ids is None else query.where(column.in_(ids))


def by_controller(query: Select, column, controller_serial: Optional[str], zone_name: Optional[str]) -> Select:
    """Відфільтрувати запит за колонкою controller_id."""
    ids = controller_ids(controller_serial, zone_name)
    return query if ids is None else query.where(column.in_(ids))
