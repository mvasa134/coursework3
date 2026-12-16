import json
from datetime import datetime

from app.models.controller import Controller
from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.zone import Zone
from app.services import mailer, notify, telegram_bot
from app.services.fault_rules import FaultConfig
from app.services.notifications import _Msg, webpush_payload


def lum():
    z = Zone(zone_id=1, zone_name="проспект Перемоги", latitude=0, longitude=0)
    c = Controller(controller_id=2, serial_number="SHUVO-7", zone=z)
    return Luminaire(luminaire_id=15, position_no=3, rated_power_w=100, controller=c)


def inc(t, v, sev="critical"):
    return Incident(incident_id=12, luminaire_id=15, incident_type=t, severity=sev, measured_value=v,
                    detected_at=datetime(2026, 12, 14, 18, 5), status="open")


def test_location_has_street_pole_and_cabinet():
    assert notify.location(lum()) == "проспект Перемоги, опора 3 · ШУВО SHUVO-7"


def test_measurement_units_and_norms():
    cfg = FaultConfig()
    assert notify.measurement(None, inc("short_circuit", 2.25), lum(), cfg).startswith("⚡ Струм 2,25 А (номінал ≈ 0,46 А")
    assert notify.measurement(None, inc("undervoltage", 180.4), lum(), cfg) == "⚡ Напруга 180,4 В (норма 207–253 В)"
    assert "Вт" in notify.measurement(None, inc("led_failure", 12.0), lum(), cfg)
    assert notify.measurement(None, inc("no_link", 3.0), lum(), cfg) == "📡 Без зв’язку 3 год"


def test_local_time_is_kyiv():
    assert notify.local_time(datetime(2026, 12, 14, 18, 5)) == "14.12.2026 20:05"


def test_telegram_render_escapes_and_hides_button_for_localhost():
    p = telegram_bot.render("🚨 Аварія #1: <КЗ>", "📍 a & b", "http://localhost:8000/#incidents/1")
    assert p["parse_mode"] == "HTML" and "&lt;КЗ&gt;" in p["text"] and "a &amp; b" in p["text"]
    assert "reply_markup" not in p
    p = telegram_bot.render("t", "m", "https://light.city.ua/#incidents/1")
    assert p["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("/#incidents/1")


def test_public_url_detection():
    assert not telegram_bot.is_public_url("http://192.168.1.5:8000/")
    assert not telegram_bot.is_public_url("http://127.0.0.1/")
    assert telegram_bot.is_public_url("https://light.example.com/")


def test_email_has_rows_button_and_subject():
    m = mailer.notification_mail("incident_new", "🚨 Аварія #12: Коротке замикання", "🔴 Критичність: критична\n📍 вул. A",
                                 "https://x.ua/#incidents/12", "bad")
    assert m.subject == "🚨 Аварія #12: Коротке замикання"
    assert "Відкрити аварію" in m.html and "#dc2626" in m.html and "вул. A" in m.html
    assert "https://x.ua/#incidents/12" in m.text


def test_webpush_payload_is_json_with_url_and_tag():
    d = json.loads(webpush_payload(_Msg("incident_new", "T", "B", "/#incidents/1", "incident-1")))
    assert d["url"] == "/#incidents/1" and d["tag"] == "incident-1" and d["requireInteraction"] is True


def test_event_message_skips_empty_lines():
    ev = notify.Event("test", "t", ["a", None, "", "b"])
    assert ev.message == "a\nb" and ev.tone == "info"


def test_route_link_for_engineer():
    url = notify.maps_route_url(Luminaire(luminaire_id=1, position_no=1, rated_power_w=100, latitude=51.48576, longitude=31.26878))
    assert url == "https://www.google.com/maps/dir/?api=1&destination=51.485760,31.268780&travelmode=driving"
    msg = f"📍 вул. A\n{notify.ROUTE_PREFIX}{url}\n✅ Після ремонту"
    p = telegram_bot.render("🛠 Наряд #7", msg, "http://localhost:8000/#incidents/7")
    assert p["reply_markup"]["inline_keyboard"][0][0] == {"text": "🧭 Маршрут", "url": url}
    assert "Прокласти маршрут" in p["text"] and "🧭 Маршрут: https" not in p["text"]
    m = mailer.notification_mail("wo_assigned", "🛠 Наряд #7", msg, None, "info")
    assert "Прокласти маршрут у Google Maps" in m.html and url.replace("&", "&amp;") in m.html
    d = json.loads(webpush_payload(_Msg("wo_assigned", "T", msg, "/#incidents/7", "t")))
    assert d["route"] == url and "https://" not in d["body"]
