"""Model providers behind one interface.

Messages use the OpenAI chat shape internally; each adapter converts as needed.
"""
import asyncio, base64, json, os, shutil, subprocess, time, uuid
import httpx
from .store import secrets, settings


class BrainError(Exception):
    pass


class Busy(BrainError):
    """Temporary: overloaded or over a limit. Another model may still work."""


_resting = {}      # model -> time until which it is skipped


OPENAI_STYLE = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini_key", "gemini_models"),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "groq_key", "groq_model"),
}


def available() -> list:
    keys = {"gemini": "gemini_key", "groq": "groq_key", "claude": "claude_key"}
    return [p for p in settings.get("providers") if p in keys and secrets.get(keys[p])]


def clean(messages, keep_extra):
    """Drop internal keys. Gemini's thought signatures only go back to Gemini."""
    out = []
    for m in messages:
        m = {k: v for k, v in m.items() if not k.startswith("_")}
        if m["role"] == "assistant" and not keep_extra:
            calls = m.get("tool_calls")
            m = {"role": "assistant", "content": m.get("content") or ""}
            if calls:
                m["tool_calls"] = [{"id": c["id"], "type": "function", "function": {
                    "name": c["function"]["name"], "arguments": c["function"]["arguments"]}} for c in calls]
        if m["role"] == "assistant" and keep_extra and m.get("tool_calls") and not any(c.get("extra_content") for c in m["tool_calls"]):
            # Made by another model: Gemini accepts it only with this documented placeholder.
            first, *rest = m["tool_calls"]
            m["tool_calls"] = [{**first, "extra_content": {"google": {"thought_signature": "skip_thought_signature_validator"}}}, *rest]
        if m["role"] == "tool":
            m = {k: m[k] for k in ("role", "tool_call_id", "content")}
        out.append(m)
    return out


async def _post(url, body, headers=None, timeout=90):
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(url, json=body, headers=headers or {})
    except httpx.HTTPError as e:
        raise Busy("it took too long to answer" if isinstance(e, httpx.TimeoutException) else "could not connect")
    if r.status_code == 429:
        raise Busy("free limit reached for now")
    if r.status_code in (401, 403):
        raise BrainError("the API key was rejected")
    if r.status_code >= 500:
        raise Busy("the service is overloaded")
    if r.status_code >= 400:
        print(f"AI error {r.status_code}: {r.text[:500]}", flush=True)     # details go to the black window
        raise BrainError(f"the service refused the request, code {r.status_code}")
    return r.json()


async def race(models, ask, patience=4.0):
    """Ask the first model. If it is busy or slow, also ask the next one, and use whichever answers first."""
    awake = [m for m in models if _resting.get(m, 0) < time.monotonic()] or models[:1]
    running, waiting, error = {}, list(awake), BrainError("no answer")
    try:
        while waiting or running:
            if waiting:
                m = waiting.pop(0)
                running[asyncio.create_task(ask(m))] = m
            done, _ = await asyncio.wait(running, timeout=patience if waiting else None, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                m = running.pop(task)
                try:
                    answer = task.result()
                except Busy as e:
                    error, _resting[m] = e, time.monotonic() + 180
                except BrainError as e:
                    error = e
                else:
                    for slow in running.values():
                        _resting[slow] = time.monotonic() + 60
                    return answer
        raise error
    finally:
        for task in running:
            task.cancel()


async def _openai(name, messages, tools, hard=False):
    url, key, _ = OPENAI_STYLE[name]
    body = {"messages": clean(messages, name == "gemini"), "reasoning_effort": "medium" if hard else "low"}
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    headers = {"Authorization": f"Bearer {secrets.get(key)}"}

    async def one(model):
        try:
            return (await _post(url, {**body, "model": model}, headers, timeout=30))["choices"][0]["message"]
        except (KeyError, IndexError):
            raise BrainError("empty answer")
    if name == "groq":
        return await race([settings.get("groq_model")], one)
    return await race(settings.get("gemini_smart" if hard else "gemini_models"), one, 9.0 if hard else 4.0)


async def see(jpeg: bytes, question: str) -> str:
    """Ask Gemini about a picture."""
    if not secrets.get("gemini_key"):
        raise BrainError("looking at pictures needs a Gemini key")
    url, key, _ = OPENAI_STYLE["gemini"]
    content = [{"type": "text", "text": question}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]

    async def one(model):
        data = await _post(url, {"model": model, "messages": [{"role": "user", "content": content}], "reasoning_effort": "low"},
                           {"Authorization": f"Bearer {secrets.get(key)}"}, timeout=40)
        return data["choices"][0]["message"].get("content") or ""
    return await race(settings.get("gemini_models"), one, 8.0)


_starting = asyncio.Lock()


async def wake_ollama():
    """Start the AI on this PC if it isn't running, and wait until it answers."""
    url = settings.get("ollama_url") + "/api/version"

    async def up():
        try:
            async with httpx.AsyncClient(timeout=2) as c:
                return (await c.get(url)).status_code == 200
        except httpx.HTTPError:
            return False
    async with _starting:
        if await up():
            return
        exe = shutil.which("ollama") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
        if not os.path.isfile(exe):
            raise BrainError("Ollama, the AI on this PC, isn't installed")
        subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(40):
            await asyncio.sleep(0.5)
            if await up():
                return
        raise BrainError("the AI on this PC didn't start")


async def _ollama(messages, tools):
    await wake_ollama()
    conv, names = [], {}
    for m in clean(messages, False):
        if m["role"] == "assistant" and m.get("tool_calls"):
            for c in m["tool_calls"]:
                names[c["id"]] = c["function"]["name"]
            m["tool_calls"] = [{"function": {"name": c["function"]["name"],
                                             "arguments": parse_args(c)}} for c in m["tool_calls"]]
        elif m["role"] == "tool":
            m = {"role": "tool", "tool_name": names.get(m["tool_call_id"], ""), "content": m["content"]}
        conv.append(m)
    body = {"model": settings.get("local_model"), "messages": conv, "stream": False, "think": False,
            "keep_alive": "15m", "options": {"num_ctx": 8192, "num_predict": 700}}
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    data = await _post(settings.get("ollama_url") + "/api/chat", body, timeout=600)
    msg = data["message"]
    out = {"role": "assistant", "content": msg.get("content", "")}
    if msg.get("tool_calls"):
        out["tool_calls"] = [{"id": "call_" + uuid.uuid4().hex[:12], "type": "function", "function": {
            "name": c["function"]["name"], "arguments": json.dumps(c["function"].get("arguments") or {})}}
            for c in msg["tool_calls"]]
    return out


def to_claude(messages):
    system, conv = "", []
    for m in messages:
        if m["role"] == "system":
            system += m["content"]
            continue
        if m["role"] == "tool":
            role, content = "user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}]
        elif m.get("_claude"):
            role, content = "assistant", m["_claude"]      # includes thinking blocks, unchanged
        elif m.get("tool_calls"):
            role = "assistant"
            content = [{"type": "text", "text": m["content"]}] if m.get("content") else []
            content += [{"type": "tool_use", "id": c["id"], "name": c["function"]["name"], "input": parse_args(c)}
                        for c in m["tool_calls"]]
        else:
            role, content = m["role"], [{"type": "text", "text": m["content"]}]
        if conv and conv[-1]["role"] == role:
            conv[-1]["content"] = conv[-1]["content"] + content
        else:
            conv.append({"role": role, "content": content})
    while conv and conv[0]["role"] != "user":
        conv.pop(0)
    return system, conv


async def _claude(messages, tools):
    import anthropic
    system, conv = to_claude(messages)
    try:
        async with anthropic.AsyncAnthropic(api_key=secrets.get("claude_key"), timeout=120) as c:
            r = await c.messages.create(
                model=settings.get("claude_model"), max_tokens=8000, system=system, messages=conv,
                tools=[{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                       for t in tools])
    except anthropic.APIError as e:
        raise BrainError(f"{type(e).__name__}")
    blocks = [b.model_dump(exclude_none=True) for b in r.content]
    out = {"role": "assistant", "content": "".join(b["text"] for b in blocks if b["type"] == "text"), "_claude": blocks}
    calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b["input"])}}
             for b in blocks if b["type"] == "tool_use"]
    if calls:
        out["tool_calls"] = calls
    return out


def parse_args(call) -> dict:
    try:
        value = json.loads(call["function"].get("arguments") or "{}")
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


async def ask(provider, messages, tools, hard=False):
    if provider == "local":
        return await _ollama(messages, tools)
    if provider == "claude":
        return await _claude(messages, tools)
    return await _openai(provider, messages, tools, hard)
