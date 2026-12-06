"""Small Microsoft Graph client restricted to the signed-in user's To Do."""
import base64
import binascii
import re
from urllib.parse import quote, unquote, urlsplit

import httpx

from auth import Tokens

HOST = "graph.microsoft.com"
ORIGIN = f"https://{HOST}"
ROOT = "/v1.0/me/todo/lists"


class GraphError(Exception):
    pass


def segment(value):
    if (not isinstance(value, str) or not value or len(value) > 2048 or value in {".", ".."}
            or any(c in value for c in "/\\?#%") or any(ord(c) < 33 or ord(c) == 127 for c in value)):
        raise GraphError("Supply a Microsoft To Do ID returned by a list or search tool.")
    return quote(value, safe="")


def list_path(list_id):
    return f"{ROOT}/{segment(list_id)}"


def tasks_path(list_id):
    return f"{list_path(list_id)}/tasks"


def task_path(list_id, task_id):
    return f"{tasks_path(list_id)}/{segment(task_id)}"


def validate_next(url, collection):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.netloc == HOST and not parsed.fragment
                and unquote(parsed.path) == unquote(collection) and parsed.query):
            return ORIGIN + collection + "?" + parsed.query
    except (TypeError, ValueError):
        pass
    raise GraphError("The continuation does not belong to this Microsoft To Do collection.")


def encode_cursor(url, collection):
    if url is None:
        return None
    return base64.urlsafe_b64encode(validate_next(url, collection).encode()).decode()


def decode_cursor(cursor, collection):
    try:
        if len(cursor) > 32768:
            raise ValueError
        url = base64.b64decode(cursor, altchars=b"-_", validate=True).decode()
    except (ValueError, UnicodeError, binascii.Error):
        raise GraphError("Use the next_cursor returned by the previous page.") from None
    return validate_next(url, collection)


class Graph:
    def __init__(self, tokens=None, client=None):
        self.tokens = tokens or Tokens()
        self.client = client or httpx.Client(follow_redirects=False, trust_env=False, timeout=httpx.Timeout(12, connect=5))

    def request(self, method, path, body=None, params=None):
        url = ORIGIN + path if path.startswith("/") else path
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != HOST or not (
            parsed.path == ROOT or parsed.path.startswith(ROOT + "/")
        ):
            raise GraphError("The request is outside Microsoft To Do.")
        token = self.tokens.access()
        try:
            for attempt in range(2):
                response = self.client.request(method, url, json=body, params=params,
                                               headers={"Authorization": f"Bearer {token}",
                                                        "Accept": "application/json"})
                if response.status_code != 401 or attempt:
                    break
                token = self.tokens.access(rejected=token)
        except httpx.HTTPError:
            if method != "GET":
                raise GraphError("The Microsoft request did not return a result. Check the task or list before retrying the change.") from None
            raise GraphError("Microsoft To Do did not respond. Try again.") from None
        if not response.is_success:
            try:
                code = re.sub(r"[^a-zA-Z0-9_.-]", "", str(response.json()["error"]["code"]))[:80]
            except (KeyError, TypeError, ValueError):
                code = ""
            status = response.status_code
            if status == 429:
                delay = response.headers.get("Retry-After", "")
                hint = f" Wait {delay} seconds and try again." if delay.isdecimal() else " Try again shortly."
            elif status == 403:
                hint = " Check Microsoft consent and access to this list."
            elif status == 404:
                hint = " Recheck the list and task IDs."
            elif status == 401:
                hint = " Run login again on the host."
            elif status >= 500 and method != "GET":
                hint = " Check whether the change took effect before retrying."
            else:
                hint = ""
            raise GraphError(f"Microsoft To Do returned HTTP {status}" + (f" ({code})" if code else "") + "." + hint)
        if response.status_code == 204 or not response.content:
            return {}
        try:
            result = response.json()
            if isinstance(result, dict):
                return result
        except ValueError:
            pass
        raise GraphError("Microsoft To Do returned an unexpected response. Check for the change before retrying.")

    def page(self, collection, cursor=None, page_size=None):
        path = decode_cursor(cursor, collection) if cursor else collection
        result = self.request("GET", path, params={"$top": page_size} if page_size and not cursor else None)
        items = result.get("value")
        if not isinstance(items, list):
            raise GraphError("Microsoft To Do returned an invalid collection.")
        return items, encode_cursor(result.get("@odata.nextLink"), collection)
