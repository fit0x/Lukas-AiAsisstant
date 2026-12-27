"""Google and Microsoft through their official sign-in. No passwords are stored."""
import asyncio, base64, datetime as dt, html, json, re
from email.message import EmailMessage
from email.utils import parseaddr
import httpx
from bs4 import BeautifulSoup
from . import tool
from ..store import secrets, settings

G_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/calendar.events"]
M_SCOPES = ["Mail.Read", "Mail.Send", "Calendars.ReadWrite"]
GRAPH = "https://graph.microsoft.com/v1.0/me"


def connected():
    return {"google": bool(secrets.get("google_token")), "microsoft": bool(secrets.get("microsoft_cache"))}


def google_connect():
    from google_auth_oauthlib.flow import InstalledAppFlow
    raw = secrets.get("google_client")
    if not raw:
        raise ValueError("Add your Google client JSON first")
    creds = InstalledAppFlow.from_client_config(json.loads(raw), G_SCOPES).run_local_server(port=0, timeout_seconds=240)
    secrets.set("google_token", creds.to_json())


def _google(service, version):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials.from_authorized_user_info(json.loads(secrets.get("google_token")), G_SCOPES)
    if not creds.valid:
        creds.refresh(Request())
        secrets.set("google_token", creds.to_json())
    return build(service, version, credentials=creds, cache_discovery=False)


def _ms_app():
    import msal
    if not settings.get("microsoft_client_id"):
        raise ValueError("Add your Microsoft client ID first")
    cache = msal.SerializableTokenCache()
    if secrets.get("microsoft_cache"):
        cache.deserialize(secrets.get("microsoft_cache"))
    return msal.PublicClientApplication(settings.get("microsoft_client_id"), token_cache=cache,
                                        authority="https://login.microsoftonline.com/common"), cache


def _ms_token(interactive=False):
    app, cache = _ms_app()
    users = app.get_accounts()
    r = app.acquire_token_interactive(M_SCOPES, timeout=240) if interactive else (app.acquire_token_silent(M_SCOPES, users[0]) if users else None)
    if cache.has_state_changed:
        secrets.set("microsoft_cache", cache.serialize())
    if not r or "access_token" not in r:
        raise RuntimeError("Microsoft needs you to sign in again from Settings")
    return r["access_token"]


def microsoft_connect():
    _ms_token(interactive=True)


async def _graph(method, path, **kw):
    token = await asyncio.to_thread(_ms_token)
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.request(method, GRAPH + path, headers={"Authorization": f"Bearer {token}", "Prefer": 'outlook.body-content-type="text"'}, **kw)
    r.raise_for_status()
    return r.json() if r.content else {}


def _need(account):
    """The requested account, or the only connected one."""
    on = [k for k, v in connected().items() if v]
    if account in on:
        return account
    if len(on) == 1:
        return on[0]
    raise ValueError("No email account is connected yet. The user can connect Google in Settings")


ACC = "google (default) or microsoft"


@tool("mail", "Search or list recent email. For Google the query can use Gmail search, such as newer_than:1d, from:name or is:unread.", {"account": ACC, "query": "Search words, or empty for newest"}, optional=("account", "query"), source="email")
async def email_search(ctx, account="google", query=""):
    account = _need(account)
    if account == "microsoft":
        params = {"$top": 10, "$select": "id,subject,from,receivedDateTime,bodyPreview"}
        params |= {"$search": '"' + query.replace('"', "") + '"'} if query else {"$orderby": "receivedDateTime desc"}
        rows = (await _graph("GET", "/messages", params=params))["value"]
        listing(ctx, [(m["receivedDateTime"], m.get("from", {}).get("emailAddress", {}).get("name", ""), m["subject"]) for m in rows], "microsoft", [m["id"] for m in rows])
        return "\n".join(f"id={m['id']} | {m['receivedDateTime']} | {m.get('from', {}).get('emailAddress', {}).get('address', '')} | {m['subject']} | {m['bodyPreview'][:120]}" for m in rows) or "No email."

    def go():
        service = _google("gmail", "v1")
        api = service.users().messages()
        found = api.list(userId="me", q=query or "in:inbox", maxResults=10).execute().get("messages", [])
        got = {}
        batch = service.new_batch_http_request(callback=lambda key, r, error: got.update({key: r}) if not error else None)
        for m in found:         # one request for all of them instead of ten
            batch.add(api.get(userId="me", id=m["id"], format="metadata", metadataHeaders=["From", "Subject"]), request_id=m["id"])
        if found:
            batch.execute()
        rows = []
        for m in found:
            if d := got.get(m["id"]):
                h = {x["name"].lower(): x["value"] for x in d["payload"].get("headers", [])}
                rows.append((m["id"], int(d["internalDate"]) / 1000, h.get("from", ""), h.get("subject", ""), html.unescape(d.get("snippet", ""))[:120]))
        if found and not rows:
            raise RuntimeError("Gmail listed the emails but wouldn't open them. Try again in a minute")
        return rows
    rows = await asyncio.to_thread(go)
    when = lambda t: dt.datetime.fromtimestamp(t).strftime("%a %d %b %H:%M")
    listing(ctx, [(when(t), parseaddr(f)[0] or f, s) for _, t, f, s, _ in rows], "google", [r[0] for r in rows])
    return "\n".join(f"id={i} | {when(t)} | {f} | {s} | {x}" for i, t, f, s, x in rows) or "No email matched."


def listing(ctx, rows, account="google", ids=()):
    """An exact list for the screen, written by code so no model can garble it."""
    if ctx is not None:
        ctx.card = "\n".join(f"• {t}  {who}: {subject or '(no subject)'}" for t, who, subject in rows[:8]) or "No email matched."
        ctx.count, ctx.mail = len(rows), (account, list(ids), rows)


def plain(body):
    """Readable text only: marketing email is mostly links and layout, which swamps a small model."""
    if re.search(r"<(html|body|div|table|p|br)\b", body, re.I):
        soup = BeautifulSoup(body, "html.parser")
        for t in soup(["style", "script", "head", "title"]):
            t.decompose()
        body = soup.get_text(" ")
    body = re.sub(r"[\u200b-\u200f\u034f\u00ad\ufeff\u2007]", "", re.sub(r"[<(\[]?https?://\S+", "", body))
    return " ".join(body.split())[:5000]


@tool("mail", "Read one email", {"account": ACC, "id": "Email id from email_search"}, source="email")
async def email_read(ctx, account, id):
    account = _need(account)
    if account == "microsoft":
        from urllib.parse import quote
        return plain((await _graph("GET", f"/messages/{quote(id, safe='')}"))["body"]["content"])

    def text(part, kind):
        if part.get("mimeType") == kind and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", "replace")
        return "".join(text(p, kind) for p in part.get("parts", []))

    def go():
        d = _google("gmail", "v1").users().messages().get(userId="me", id=id, format="full").execute()
        return plain(text(d["payload"], "text/plain")) or plain(text(d["payload"], "text/html")) or d.get("snippet", "")
    return await asyncio.to_thread(go)


@tool("mail", "Send an email", {"account": ACC, "to": "One email address", "subject": "Subject", "body": "Full text"}, risk="ask", source="email")
async def email_send(ctx, account, to, subject, body):
    account = _need(account)
    if account == "microsoft":
        await _graph("POST", "/sendMail", json={"message": {"subject": subject, "body": {"contentType": "Text", "content": body},
                                                           "toRecipients": [{"emailAddress": {"address": to}}]}})
    else:
        m = EmailMessage()
        m["To"], m["Subject"] = to, subject
        m.set_content(body)
        raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
        await asyncio.to_thread(lambda: _google("gmail", "v1").users().messages().send(userId="me", body={"raw": raw}).execute())
    return f"Sent to {to}."


@tool("mail", "List upcoming calendar events", {"account": ACC, "days": ("integer", "How many days ahead")}, source="calendar")
async def calendar_list(ctx, account, days):
    account = _need(account)
    a = dt.datetime.now(dt.timezone.utc)
    b = a + dt.timedelta(days=max(1, min(60, int(days))))
    if account == "microsoft":
        rows = (await _graph("GET", "/calendarView", params={"startDateTime": a.isoformat(), "endDateTime": b.isoformat(), "$top": 30, "$orderby": "start/dateTime"}))["value"]
        return "\n".join(f"{e['start']['dateTime'][:16]} UTC to {e['end']['dateTime'][:16]} UTC: {e['subject']}" for e in rows) or "Nothing planned."
    rows = await asyncio.to_thread(lambda: _google("calendar", "v3").events().list(
        calendarId="primary", timeMin=a.isoformat(), timeMax=b.isoformat(), singleEvents=True, orderBy="startTime", maxResults=30).execute().get("items", []))
    return "\n".join(f"{e['start'].get('dateTime', e['start'].get('date'))}: {e.get('summary', '(no title)')}" for e in rows) or "Nothing planned."


@tool("mail", "Add a calendar event", {"account": ACC, "title": "Title", "start": "Local ISO time", "end": "Local ISO time"}, risk="ask", source="calendar")
async def calendar_add(ctx, account, title, start, end):
    account = _need(account)
    a, b = (dt.datetime.fromisoformat(x).astimezone(dt.timezone.utc) for x in (start, end))
    if account == "microsoft":
        f = "%Y-%m-%dT%H:%M:%S"
        await _graph("POST", "/events", json={"subject": title, "start": {"dateTime": a.strftime(f), "timeZone": "UTC"}, "end": {"dateTime": b.strftime(f), "timeZone": "UTC"}})
    else:
        await asyncio.to_thread(lambda: _google("calendar", "v3").events().insert(calendarId="primary", body={
            "summary": title, "start": {"dateTime": a.isoformat()}, "end": {"dateTime": b.isoformat()}}).execute())
    return "Added."
