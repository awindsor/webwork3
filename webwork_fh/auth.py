from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import Any

from .models import Membership, Role, User
from .storage import FileStore


PUBLIC_PATHS = [
    "/",
    "/about",
    "/health",
    "/static",
    "/renderer",
]


@dataclass(frozen=True, slots=True)
class AuthSetup:
    manager: Any
    beforeware: Any
    db: Any


def setup_fasthtml_auth(db_path: Path, public_paths: list[str] | None = None) -> AuthSetup:
    """Create the FastHTML-Auth manager used by the app.

    The package owns login/logout/profile/admin screens and exposes the authenticated
    user on ``req.scope["user"]``. Course-level WeBWorK authorization remains in
    this module because WeBWorK roles are per course, not global auth roles.
    """

    try:
        from fasthtml_auth import AuthManager
    except ImportError as exc:  # pragma: no cover - exercised only without optional deps.
        raise RuntimeError(
            "fasthtml-auth is required to run webwork_fh. Install with "
            "`pip install -e .` or `pip install fasthtml-auth`."
        ) from exc

    db_path.parent.mkdir(parents=True, exist_ok=True)
    auth = AuthManager(
        db_path=str(db_path),
        config={
            "allow_registration": False,
            "public_paths": public_paths or PUBLIC_PATHS,
            "login_path": "/auth/login",
        },
    )
    db = auth.initialize()
    beforeware = auth.create_beforeware()
    return AuthSetup(manager=auth, beforeware=beforeware, db=db)


def current_auth_username(req: Any) -> str | None:
    auth_user = getattr(req, "scope", {}).get("user")
    if auth_user is None:
        return None
    return getattr(auth_user, "username", None) or getattr(auth_user, "email", None)


def current_domain_user(req: Any, store: FileStore) -> User | None:
    username = current_auth_username(req)
    if not username:
        return None
    return store.find_user_by_username(username)


def course_membership(req: Any, store: FileStore, course_id: int) -> Membership | None:
    user = current_domain_user(req, store)
    if user is None:
        return None
    return store.find_membership(course_id=course_id, user_id=user.user_id)


def is_admin(req: Any, store: FileStore) -> bool:
    user = current_domain_user(req, store)
    auth_user = getattr(req, "scope", {}).get("user")
    auth_role = getattr(auth_user, "role", "")
    return bool(user and user.is_admin) or auth_role == "admin"


def has_course_role(req: Any, store: FileStore, course_id: int, allowed: set[str]) -> bool:
    if is_admin(req, store):
        return True
    membership = course_membership(req, store, course_id)
    return bool(membership and membership.role in allowed)


def require_domain_user(store: FileStore) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(req: Any, *args: Any, **kwargs: Any) -> Any:
            if current_domain_user(req, store) is None:
                return forbidden("No matching WeBWorK user exists for this auth account.")
            return await _maybe_await(func(req, *args, **kwargs))

        return wrapper

    return decorator


def require_admin(store: FileStore) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(req: Any, *args: Any, **kwargs: Any) -> Any:
            if not is_admin(req, store):
                return forbidden("Administrator access is required.")
            return await _maybe_await(func(req, *args, **kwargs))

        return wrapper

    return decorator


def require_course_role(
    store: FileStore, allowed: set[str]
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(req: Any, course_id: int, *args: Any, **kwargs: Any) -> Any:
            if not has_course_role(req, store, int(course_id), allowed):
                return forbidden("You do not have permission for this course action.")
            return await _maybe_await(func(req, int(course_id), *args, **kwargs))

        return wrapper

    return decorator


def auth_role_for_webwork_user(user: User, membership: Membership | None = None) -> str:
    if user.is_admin:
        return "admin"
    if membership and membership.role in {Role.COURSE_ADMIN.value, Role.INSTRUCTOR.value}:
        return "manager"
    return "user"


def sync_auth_users(manager: Any, store: FileStore) -> None:
    """Ensure file-backed WebWork users exist in FastHTML-auth.

    This is intentionally conservative: existing auth users are never modified.
    Imported development users get password == username so sample courses are
    immediately usable; production deployments should replace these accounts
    through the FastHTML-auth admin UI.
    """

    repo = getattr(manager, "user_repo", None)
    if repo is None:
        return

    memberships = store.list_memberships()
    for user in store.list_users():
        if repo.get_by_username(user.username):
            continue
        membership = next((m for m in memberships if m.user_id == user.user_id), None)
        repo.create(
            username=user.username,
            email=user.email or f"{user.username}@example.invalid",
            password=user.username,
            role=auth_role_for_webwork_user(user, membership),
        )


async def _maybe_await(value: Any) -> Any:
    if hasattr(value, "__await__"):
        return await value
    return value


def forbidden(message: str) -> Any:
    from fasthtml.common import Div, H2, P

    return Div(H2("Forbidden"), P(message), cls="ww-panel ww-error")
