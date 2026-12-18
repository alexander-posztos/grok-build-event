"""Exercise the actual Pi Durable scheduler, storage, and Mazed binding offline."""

import asyncio
import json
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from livekit.plugins.mazed._tools import run_tool
from pi_ai import faux_assistant_message, faux_provider, faux_tool_call

from backend.agent import LiveSessionHost
from backend.app import create_app
from backend.board import BoardError
from backend.project_files import inspect_project
from backend.tools import add_item, ask_local_agent


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.delenv("LOCAL_AGENT_MODEL", raising=False)
    monkeypatch.setenv("LOCAL_AGENT_ROOT", str(tmp_path))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / ".pi"))


def make_app(tmp_path, *responses):
    app = create_app(tmp_path / "test.sqlite", enable_live_voice=False)
    agent = app.state.runner.local_agent
    provider = faux_provider()
    provider.set_responses(responses)
    agent.models.set_provider(provider.provider)
    agent.model = provider.get_model()
    return app, agent


def test_missing_chatgpt_login_does_not_fall_back_to_another_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "offline")
    monkeypatch.setenv("GROQ_API_KEY", "offline")
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    auth_file = tmp_path / ".pi" / "auth.json"
    auth_file.parent.mkdir()
    auth_file.write_text(json.dumps({"xai": {"type": "oauth", "access": "old", "refresh": "old"}}))
    app = create_app(tmp_path / "test.sqlite", enable_live_voice=False)
    sid = app.state.store.create_session()["id"]
    with TestClient(app), pytest.raises(BoardError, match="pi auth login openai-codex"):
        app.state.runner.local_agent.ask(sid, "Which database?")
    assert not app.state.store.pending_jobs()


def test_pi_login_after_startup_and_logout(tmp_path):
    app = create_app(tmp_path / "test.sqlite", enable_live_voice=False)
    auth_file = tmp_path / ".pi" / "auth.json"
    auth_file.parent.mkdir()
    with TestClient(app) as client:
        assert client.get("/api/health").json()["local_agent_model"] is None
        auth_file.write_text("invalid json")
        assert client.get("/api/health").json()["local_agent_model"] is None
        auth_file.write_text(json.dumps({"openai-codex": {
            "type": "oauth", "access": "offline-access", "refresh": "offline-refresh",
            "expires": 4102444800000,
        }}))
        health = client.get("/api/health")
        assert health.json()["local_agent_model"] == "openai-codex/gpt-6-luna"
        assert "offline-" not in health.text
        agent = app.state.runner.local_agent
        auth = client.portal.call(agent.models.get_auth, agent.model)
        assert auth.auth.api_key == "offline-access"
        auth_file.write_text("{}")
        assert client.get("/api/health").json()["local_agent_model"] is None


def test_parallel_lookups_share_one_pi_refresh(tmp_path, monkeypatch):
    auth_file = tmp_path / ".pi" / "auth.json"
    auth_file.parent.mkdir()
    auth_file.write_text(json.dumps({
        "openai-codex": {"type": "oauth", "access": "expired", "refresh": "old-refresh", "expires": 1},
        "other": {"type": "api_key", "key": "unrelated"},
    }))
    refresh = AsyncMock(return_value={
        "type": "oauth", "access": "new-access", "refresh": "new-refresh", "expires": 4102444800000,
    })
    monkeypatch.setattr("pi_ai.auth.oauth.openai_codex.OpenAICodexOAuth.refresh", refresh)

    async def lookup():
        agent = create_app(tmp_path / "test.sqlite", enable_live_voice=False).state.runner.local_agent
        await agent.sync_login()
        results = await asyncio.gather(*(agent.models.get_auth(agent.model) for _ in range(4)))
        assert all(result.auth.api_key == "new-access" for result in results)

    asyncio.run(lookup())
    refresh.assert_awaited_once()
    saved = json.loads(auth_file.read_text())
    assert saved["openai-codex"]["refresh"] == "new-refresh"
    assert saved["other"]["key"] == "unrelated"


def test_project_boundaries(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("import sqlite3\n")
    (root / ".env.local").write_text("hidden")
    (root / "secrets.json").write_text("hidden")
    (root / "auth.json").write_text("hidden")
    (tmp_path / "other.py").write_text("hidden")
    (root / "link.py").symlink_to(tmp_path / "other.py")
    assert inspect_project(root, "list") == "app.py"
    assert "app.py:1" in inspect_project(root, "search", query="sqlite")
    assert "hidden" not in inspect_project(root, "search", query="hidden")
    for path in ["../other.py", "/etc/passwd", ".env.local", "auth.json", "secrets.json", "link.py"]:
        with pytest.raises(ValueError):
            inspect_project(root, "read", path)


def test_concurrent_voice_jobs_return_before_model_and_finish_out_of_order(tmp_path):
    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()

        async def hold(*_):
            started.set()
            await release.wait()
            return faux_assistant_message("a" * 1700)

        app, agent = make_app(tmp_path, hold, faux_assistant_message("second answer"))
        sid = app.state.store.create_session()["id"]
        tools = app.state.runner.build_tools(sid)
        host = LiveSessionHost(sid, "room", tools, app.state.board)
        host.percept = AsyncMock()
        app.state.live_hosts[sid] = host
        delivered = asyncio.Event()
        host.percept.generate_reply.side_effect = lambda **_: delivered.set()

        async def ask(**args):
            call = {"name": "ask_local_agent", "arguments": json.dumps(args)}
            reply = await run_tool(tools, call)
            assert not reply["error"], reply
            return json.loads(reply["output"])

        async with asyncio.timeout(5):
            first = await ask(question="First question")
            assert first["status"] == "pending"
            await started.wait()
            second = await ask(question="Second question")
            assert second["job_id"] != first["job_id"]
            await delivered.wait()
            assert "second answer" in host.percept.generate_reply.call_args.kwargs["instructions"]
            assert await ask(job_id=first["job_id"]) == first
            with pytest.raises(BoardError):
                agent.ask("other", job_id=second["job_id"])
            release.set()
            await asyncio.gather(*agent.tasks)
            answer = await ask(job_id=first["job_id"])
            assert answer["truncated"] and len(answer["answer"]) == 1500
            await host.reply_task
            assert host.percept.generate_reply.await_count == 2
            assert not app.state.store.pending_jobs()
            assert not list(agent.checkpoints.glob("*"))
            logs = app.state.store.list_logs(sid)
            assert sum(log["tool_name"] == "local_agent_result" for log in logs) == 2

    asyncio.run(scenario())


def test_results_wait_for_unmute_and_quiet(tmp_path):
    async def scenario():
        app = create_app(tmp_path / "test.sqlite", enable_live_voice=False)
        sid = app.state.store.create_session()["id"]
        add_item.operate(app.state.board, sid, title="Project Structure")
        host = LiveSessionHost(sid, "room", [], app.state.board)
        host.percept = AsyncMock()
        await host.set_paused(True)
        host.project_result("one", {"answer": "A"})
        host.project_result("two", {"answer": "B"})
        assert host.reply_task is None
        host._on_active_speakers([SimpleNamespace(identity="user-sid")])
        await host.set_paused(False)
        assert host.reply_task is None
        host._on_active_speakers([])
        await host.reply_task
        host.percept.generate_reply.assert_awaited_once()
        instructions = host.percept.generate_reply.call_args.kwargs["instructions"]
        assert "Project Structure" in instructions
        assert "one" in instructions and "two" in instructions

    asyncio.run(scenario())


def test_failed_job_reaches_debug_socket_without_provider_details(tmp_path):
    expected = "Project lookup failed."
    failure = faux_assistant_message("", stop_reason="error", error_message="private provider details")
    app, agent = make_app(tmp_path, failure)
    sid = app.state.store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)
    with TestClient(app) as client, client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        call = {"name": "ask_local_agent", "arguments": json.dumps({"question": "Find the database"})}
        response = client.portal.call(run_tool, tools, call)
        job_id = json.loads(response["output"])["job_id"]
        queued = ws.receive_json()
        assert queued["logs"][0]["result"]["job_id"] == job_id
        completed = ws.receive_json()
        assert completed["trigger"] == "local_agent_result"
        assert completed["affected_ids"] == []
        assert completed["logs"][0]["is_error"]
        assert completed["logs"][0]["result"] == agent.ask(sid, job_id=job_id)
        assert expected in completed["logs"][0]["result"]["error"]
        assert expected in app.state.store.list_logs(sid)[0]["result_summary"]
        assert "private provider details" not in json.dumps(completed)


def test_resume_after_file_read_reuses_checkpoint(tmp_path):
    (tmp_path / "app.py").write_text("db = 'sqlite'\n")
    read = faux_assistant_message(
        faux_tool_call("project", {"operation": "read", "path": "app.py"}), stop_reason="toolUse"
    )

    async def scenario():
        reached = asyncio.Event()
        seen = []

        async def interrupt(context, options, *_):
            seen.append(context.messages[-1].content[0].text)
            reached.set()
            await options["signal"].wait()
            return faux_assistant_message("", stop_reason="aborted")

        def resume(context, *_):
            seen.append(context.messages[-1].content[0].text)
            return faux_assistant_message("Uses SQLite")

        async with asyncio.timeout(5):
            app, agent = make_app(tmp_path, read, interrupt)
            sid = app.state.store.create_session()["id"]
            async with app.router.lifespan_context(app):
                job = agent.ask(sid, question="What db?")
                await reached.wait()
            assert app.state.store.pending_jobs()
            (tmp_path / "app.py").unlink()
            restarted, new_agent = make_app(tmp_path, resume)
            async with restarted.router.lifespan_context(restarted):
                await asyncio.gather(*new_agent.tasks)
                result = new_agent.ask(sid, job_id=job["job_id"])
                assert result["answer"] == "Uses SQLite"
                assert seen == ["db = 'sqlite'\n"] * 2

    asyncio.run(scenario())


MAIN = 'import App from "./App";\ncreateRoot(document.getElementById("root")!).render(<App />);'


def source_tree(root):
    src = root / "frontend" / "src"
    (src / "renderers").mkdir(parents=True)
    (src / "renderers" / "note.ts").write_text("export default 1\n")
    (src / "App.tsx").write_text("export default function App() {}\n")
    (src / "main.tsx").write_text(MAIN + "\n")
    (src / ".env.local").write_text("hidden")


def path_tools(tmp_path):
    source_tree(tmp_path)
    app = create_app(tmp_path / "test.sqlite", enable_live_voice=False)
    sid = app.state.store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)

    async def show(path):
        return await run_tool(tools, {"name": "ask_local_agent", "arguments": json.dumps({"path": path})})

    def cards():
        return {it["title"]: it["body"] for it in app.state.store.get_board(sid)["items"]}

    return app, sid, show, cards


def test_path_cards_appear_only_with_their_own_result(tmp_path, monkeypatch):
    release = threading.Event()
    real = ask_local_agent.project_card

    def delayed(root, path):
        if path == "frontend/src":
            release.wait(5)
        return real(root, path)

    monkeypatch.setattr(ask_local_agent, "project_card", delayed)
    app, sid, show, cards = path_tools(tmp_path)

    async def scenario():
        listing = asyncio.create_task(show("frontend/src"))
        source = json.loads((await show("main.tsx"))["output"])
        # The listing is still pending, so only the later lookup's card exists.
        assert cards() == {"frontend/src/main.tsx": MAIN}
        release.set()
        return json.loads((await listing)["output"]), source

    listing, source = asyncio.run(scenario())
    assert cards() == {"frontend/src/": "App.tsx\nmain.tsx\nrenderers/", "frontend/src/main.tsx": MAIN}
    assert (listing["path"], source["path"]) == ("frontend/src", "frontend/src/main.tsx")
    assert source["text"] == MAIN and not source["truncated"]


def test_print_reuses_card_and_marks_truncation(tmp_path):
    app, sid, show, cards = path_tools(tmp_path)
    asyncio.run(show("frontend/src/main.tsx"))
    (tmp_path / "frontend" / "src" / "main.tsx").write_text("\n".join(f"line {i}" for i in range(50)))
    result = json.loads(asyncio.run(show("main.tsx"))["output"])
    assert result["truncated"]
    assert list(cards()) == ["frontend/src/main.tsx"]
    assert cards()["frontend/src/main.tsx"].endswith("line 39\n… 10 more")
    (tmp_path / "frontend" / "src" / "main.tsx").write_text('password = "correct horse"\n' + "x" * 250)
    result = json.loads(asyncio.run(show("./frontend/src/main.tsx"))["output"])
    assert result["truncated"] and list(cards()) == ["frontend/src/main.tsx"]
    assert result["text"] == "[redacted]\n" + "x" * 200 + "…"


def test_failed_path_lookup_explains_and_draws_nothing(tmp_path):
    app, sid, show, cards = path_tools(tmp_path)
    (tmp_path / "web" / "src").mkdir(parents=True)
    (tmp_path / "web" / "src" / "App.tsx").write_text("")
    for path, reason in [("main.ts", "No readable file"), (".env.local", "No readable file"),
                         ("../etc/passwd", "outside the project"), ("App.tsx", "Name one of them")]:
        reply = asyncio.run(show(path))
        assert reply["error"] and reason in reply["output"], reply
    assert cards() == {}
    assert [log["is_error"] for log in app.state.store.list_logs(sid)] == [1] * 4
