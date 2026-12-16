from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.core.security import password_problem, token_revoked
from app.schemas.user import TokenPayload
from app.services import mailer
from app.services.account_tokens import hash_token


def test_password_policy():
    assert password_problem("short1") is not None
    assert password_problem("onlyletters") is not None
    assert password_problem("12345678") is not None
    assert password_problem("Dispatcher1", login="dispatcher1") is not None
    assert password_problem("GoodPass2026", login="disp") is None


def test_token_hash_is_stable_and_not_plain():
    t = "abc-DEF_123"
    assert hash_token(t) == hash_token(t)
    assert hash_token(t) != t and len(hash_token(t)) == 64
    assert hash_token(t) != hash_token(t + "x")


def test_token_revoked_after_password_change():
    changed = datetime.now(timezone.utc).replace(tzinfo=None)
    user = SimpleNamespace(password_changed_at=changed)
    old = TokenPayload(sub="1", login="u", role_id=1, role_name="Диспетчер", exp=4102444800, type="access", iat=int((changed - timedelta(minutes=5)).replace(tzinfo=timezone.utc).timestamp()))
    new = TokenPayload(sub="1", login="u", role_id=1, role_name="Диспетчер", exp=4102444800, type="access", iat=int((changed + timedelta(seconds=2)).replace(tzinfo=timezone.utc).timestamp()))
    assert token_revoked(old, user)
    assert not token_revoked(new, user)
    assert not token_revoked(old, SimpleNamespace(password_changed_at=None))


def test_mail_templates_contain_link_and_escape_name():
    url = "http://localhost:8000/#/activate/TOKEN123"
    m = mailer.activation_mail("<b>Іван</b>", "ivan", url, 72, True)
    assert url in m.text and url in m.html
    assert "<b>Іван</b>" not in m.html
    r = mailer.reset_mail("Іван", "ivan", "http://x/#/reset/T", 60)
    assert "#/reset/T" in r.html and r.subject
