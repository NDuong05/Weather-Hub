import pytest

from backend.app.services.auth_service import (
    AuthService,
    InvalidCredentialsError,
    InvalidSessionError,
)


class InMemoryAuthRepository:
    def __init__(self):
        self.users_by_name: dict[str, dict] = {}
        self.users_by_id: dict[int, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.handoffs: dict[str, dict] = {}
        self._next_id = 1

    def get_user_by_username(self, username: str):
        return self.users_by_name.get(username)

    def ensure_admin(self, username: str, password_hash: str, now: int):
        existing = self.users_by_name.get(username)
        if existing is None:
            self.create_user(username, password_hash, now, is_admin=True)
        else:
            existing["is_admin"] = True
            existing["password_hash"] = password_hash

    def update_user_password(self, username: str, password_hash: str):
        if username in self.users_by_name:
            self.users_by_name[username]["password_hash"] = password_hash

    def create_user(self, username: str, password_hash: str, now: int, *, is_admin: bool = False) -> int:
        uid = self._next_id
        self._next_id += 1
        user = {
            "id": uid,
            "username": username,
            "password_hash": password_hash,
            "is_admin": is_admin,
            "is_active": True,
            "created_at": now,
        }
        self.users_by_name[username] = user
        self.users_by_id[uid] = user
        return uid

    def create_session(self, token_hash: str, user_id: int, now: int, expires_at: int, **kwargs) -> bool:
        self.sessions[token_hash] = {"user_id": user_id, "expires_at": expires_at, "revoked": False}
        return True

    def get_user_for_session(self, token_hash: str, now: int):
        sess = self.sessions.get(token_hash)
        if not sess or sess["revoked"] or sess["expires_at"] <= now:
            return None
        user = self.users_by_id.get(sess["user_id"])
        return user if user and user["is_active"] else None

    def revoke_session(self, token_hash: str, now: int):
        if token_hash in self.sessions:
            self.sessions[token_hash]["revoked"] = True

    def create_admin_handoff(self, ticket_hash: str, user_id: int, expires_at: int):
        self.handoffs[ticket_hash] = {"user_id": user_id, "expires_at": expires_at}

    def consume_admin_handoff(self, ticket_hash: str, now: int):
        item = self.handoffs.pop(ticket_hash, None)
        if not item or item["expires_at"] <= now:
            return None
        return self.users_by_id.get(item["user_id"])


def test_register_login_authenticate_and_logout_lifecycle():
    repo = InMemoryAuthRepository()
    service = AuthService(repo)

    registered = service.register("Alice", "SuperSecret123!")
    assert registered["username"] == "alice"
    assert registered["is_admin"] is False
    assert repo.get_user_by_username("alice")["password_hash"] != "SuperSecret123!"

    authed = service.authenticate(registered["access_token"])
    assert authed["username"] == "alice"

    logged_in = service.login("ALICE", "SuperSecret123!")
    assert logged_in["access_token"] != registered["access_token"]
    assert service.authenticate(logged_in["access_token"])["username"] == "alice"

    service.logout(logged_in["access_token"])
    with pytest.raises(InvalidSessionError):
        service.authenticate(logged_in["access_token"])


def test_login_rejects_wrong_password_unknown_and_inactive_users():
    repo = InMemoryAuthRepository()
    service = AuthService(repo)
    service.register("bob", "CorrectPass1!")

    with pytest.raises(InvalidCredentialsError):
        service.login("bob", "WrongPass!")

    with pytest.raises(InvalidCredentialsError):
        service.login("nobody", "CorrectPass1!")

    repo.get_user_by_username("bob")["is_active"] = False
    with pytest.raises(InvalidCredentialsError):
        service.login("bob", "CorrectPass1!")


def test_admin_provision_and_single_use_handoff_ticket():
    repo = InMemoryAuthRepository()
    service = AuthService(repo)
    service.provision_admin("RootAdmin", "AdminPass99!")

    admin_user = repo.get_user_by_username("rootadmin")
    assert admin_user is not None and admin_user["is_admin"] is True

    ticket = service.create_admin_handoff(admin_user["id"])
    session = service.redeem_admin_handoff(ticket)
    assert session["username"] == "rootadmin"
    assert session["is_admin"] is True

    # Ticket must be single-use
    with pytest.raises(InvalidSessionError):
        service.redeem_admin_handoff(ticket)
