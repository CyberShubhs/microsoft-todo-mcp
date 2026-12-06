"""Microsoft device authorisation for a single, private MCP installation."""
import fcntl
import json
import os
import re
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import httpx

SCOPE = "https://graph.microsoft.com/Tasks.ReadWrite offline_access"
AUTHORITY = "https://login.microsoftonline.com"


class SignInError(Exception):
    pass


def oauth_post(tenant, endpoint, data):
    try:
        response = httpx.post(
            f"{AUTHORITY}/{tenant}/oauth2/v2.0/{endpoint}",
            data=data,
            timeout=15,
            follow_redirects=False,
            trust_env=False,
        )
        result = response.json()
        if isinstance(result, dict):
            if response.is_success or "error" in result:
                return result
    except (httpx.HTTPError, ValueError):
        pass
    raise SignInError("Microsoft sign-in could not be reached or returned an invalid response.")


def error_code(result):
    return re.sub(r"[^a-zA-Z0-9_.-]", "", str(result.get("error", "unknown")))[:80]


def private_open(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise SignInError("The sign-in cache or lock must be a private file owned by the current user.")
    except BaseException:
        os.close(fd)
        raise
    return fd


class Tokens:
    def __init__(self, directory=None):
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.directory = Path(directory or os.environ.get("TODO_CONFIG_DIR") or base / "microsoft-todo-mcp")
        self.path = self.directory / "session.json"

    @contextmanager
    def locked(self):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise SignInError("Make the sign-in directory private to the service user (chmod 700).")
        fd = private_open(self.directory / ".lock", os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def read(self):
        try:
            with os.fdopen(private_open(self.path, os.O_RDONLY)) as source:
                return json.load(source)
        except FileNotFoundError:
            raise SignInError("Microsoft To Do is not connected. Run the login command on the host.") from None
        except (OSError, ValueError):
            raise SignInError("The sign-in cache is unreadable. Run login again on the host.") from None

    def save(self, client, tenant, result, previous_refresh=None):
        access = result.get("access_token")
        refresh = result.get("refresh_token") or previous_refresh
        if not isinstance(access, str) or not isinstance(refresh, str) or not access or not refresh:
            raise SignInError("Microsoft did not grant renewable access. Check the app registration and sign in again.")
        try:
            expires = time.time() + int(result["expires_in"])
        except (KeyError, TypeError, ValueError):
            raise SignInError("Microsoft returned an invalid token expiry.") from None
        fd, temporary = tempfile.mkstemp(dir=self.directory, prefix=".session-")
        try:
            with os.fdopen(fd, "w") as target:
                json.dump({"client": client, "tenant": tenant, "access": access,
                           "refresh": refresh, "expires": expires}, target)
                target.flush()
                os.fsync(target.fileno())
            os.replace(temporary, self.path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return access

    def login(self, client, tenant):
        try:
            client = str(UUID(client))
        except ValueError:
            raise SignInError("Use the application (client) ID from Microsoft Entra.") from None
        tenant = tenant.lower()
        if tenant not in {"common", "consumers", "organizations"}:
            try:
                tenant = str(UUID(tenant))
            except ValueError:
                raise SignInError("Use common, consumers, organizations or a tenant UUID.") from None
        result = oauth_post(tenant, "devicecode", {"client_id": client, "scope": SCOPE})
        if "device_code" not in result:
            raise SignInError(f"Microsoft did not start sign-in ({error_code(result)}). Check public client flows and supported account types.")
        try:
            deadline = time.monotonic() + int(result["expires_in"])
            interval = max(1, int(result.get("interval", 5)))
            message = result["message"]
        except (KeyError, TypeError, ValueError):
            raise SignInError("Microsoft returned an invalid device sign-in response.") from None
        print(message, flush=True)
        while time.monotonic() + interval < deadline:
            time.sleep(interval)
            token = oauth_post(tenant, "token", {
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "client_id": client, "device_code": result["device_code"],
            })
            if "access_token" in token:
                with self.locked():
                    self.save(client, tenant, token)
                return
            code = error_code(token)
            if code == "slow_down":
                interval += 5
            elif code != "authorization_pending":
                raise SignInError(f"Microsoft sign-in was not completed ({code}).")
        raise SignInError("The sign-in code expired. Run login again.")

    def access(self, rejected=None):
        with self.locked():
            session = self.read()
            if session["expires"] > time.time() + 90 and rejected != session["access"]:
                return session["access"]
            result = oauth_post(session["tenant"], "token", {
                "client_id": session["client"], "scope": SCOPE,
                "grant_type": "refresh_token", "refresh_token": session["refresh"],
            })
            if "access_token" not in result:
                raise SignInError(f"Microsoft access could not be refreshed ({error_code(result)}). Run login on the host.")
            return self.save(session["client"], session["tenant"], result, session["refresh"])

    def logout(self):
        with self.locked():
            self.path.unlink(missing_ok=True)
