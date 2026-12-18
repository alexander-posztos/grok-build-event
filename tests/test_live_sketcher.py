import asyncio

import pytest

from backend import live_sketcher
from backend.app import create_app
from backend.live_sketcher import Facts, LiveSketcher
from backend.tools import add_item


@pytest.fixture
def sketch(tmp_path):
    runner = create_app(db_path=tmp_path / "sketch.db", enable_live_voice=False).state.runner
    return LiveSketcher(runner, runner.store.create_session()["id"])


def test_merge_table_details_and_resolve_edges_once(sketch):
    store = sketch.runner.store
    user = add_item.operate(sketch.runner.board, sketch.sid, "User", body="email")["item"]
    facts = Facts(items=[{"title": "User (table)", "details": ["email", "id PK"]}, {"title": "Booking"}],
                  edges=[("User", "Booking", "books"), ("User", "Missing", ""), ("User", "User (table)", "")])
    for _ in range(2):
        asyncio.run(sketch.apply(sketch.snapshot(), facts, 150))
    board = sketch.snapshot()
    assert len(board["items"]) == 2
    assert board["items"][0]["id"] == user["id"]
    assert board["items"][0]["body"] == "email\nid PK"
    assert len(board["edges"]) == 1
    logs = store.list_logs(sketch.sid)
    assert len(logs) == 3
    assert all(l["args"]["source"] == "live_sketcher" and l["args"]["inference_ms"] == 150 for l in logs)


def test_facts_keep_their_shape_status_placement_and_decisions(sketch):
    facts = Facts(
        items=[
            {"title": "Customer", "kind": "ellipse", "icon": "user"},
            {"title": "Checkout", "near": "Customer", "relation": "right_of", "status": "settled", "fill": "blue"},
            {"title": "Single region", "kind": "note", "near": "Checkout", "relation": "below"},
            {"title": "Odd", "kind": "hexagon", "status": "done", "near": "Nowhere", "relation": "inside", "fill": "pink"},
            {"title": "Kafka", "kind": "queue"},
            {"title": "SQLite"},
        ],
        decisions=[{"question": "Which database?", "options": ["Postgres", "SQLite"]}],
        edges=[("Checkout", "Postgres", "writes")],
    )
    for _ in range(2):
        asyncio.run(sketch.apply(sketch.snapshot(), facts, 1))
    items = {it["title"]: it for it in sketch.runner.store.list_items(sketch.sid)}
    assert len(items) == 8
    assert (items["Kafka"]["kind"], items["Kafka"]["icon"]) == ("rectangle", "queue")
    assert [items[t]["kind"] for t in ("Customer", "Checkout", "Single region", "Odd")] == ["ellipse", "rectangle", "note", "rectangle"]
    assert (items["Checkout"]["status"], items["Checkout"]["fill"]) == ("settled", "#a5d8ff")
    assert items["Checkout"]["placement"] == {"relation": "right_of", "ids": [items["Customer"]["id"]]}
    assert (items["Odd"]["status"], items["Odd"]["fill"], items["Odd"]["placement"]) == ("assumed", "", {})
    assert [items[t]["kind"] for t in ("Which database?", "Postgres", "SQLite")] == ["diamond", "option", "option"]
    assert len(sketch.snapshot()["edges"]) == 3

    # Saying it is decided settles the item that is already there.
    asyncio.run(sketch.apply(sketch.snapshot(), Facts(items=[{"title": "customer", "status": "settled"}]), 1))
    assert sketch.runner.store.get_item(sketch.sid, items["Customer"]["id"])["status"] == "settled"


def hear(sketch, text, **fields):
    sketch.receive(None, {"type": "transcript.partial", "is_final": True, "text": text, **fields})


def test_buffer_locked_chunks_and_ignore_utterance_replay(sketch, monkeypatch):
    calls = []

    async def extract(http, board, previous, speech):
        calls.append(speech)
        return Facts()

    monkeypatch.setattr(live_sketcher, "extract", extract)

    async def run():
        hear(sketch, "interim", is_final=False)
        hear(sketch, "User")
        await asyncio.sleep(0)
        assert not calls
        hear(sketch, "and Booking")
        hear(sketch, "User and Booking", speech_final=True)
        await sketch.worker
        assert calls == ["User and Booking"]

    asyncio.run(run())


def test_unfinished_sentence_waits_for_its_end(sketch, monkeypatch):
    calls = []

    async def extract(http, board, previous, speech):
        calls.append(speech)
        return Facts()

    monkeypatch.setattr(live_sketcher, "extract", extract)

    async def run():
        hear(sketch, "So here is the plan for the checkout service. First, the web")
        await sketch.worker
        # A chunk without a sentence end is held whole, so "API" waits for "gateway".
        hear(sketch, "shop sends the order to an API")
        await sketch.worker
        assert len(calls) == 1
        hear(sketch, "gateway. The gateway forwards it")
        await sketch.worker
        hear(sketch, "to the order service", speech_final=False)
        hear(sketch, "", speech_final=True)
        await sketch.worker

    asyncio.run(run())
    assert calls == [
        "So here is the plan for the checkout service.",
        "First, the web shop sends the order to an API gateway.",
        "The gateway forwards it to the order service",
    ]


@pytest.mark.parametrize("interrupt", ["pause", "edit", "canvas"])
def test_stale_pass_cannot_draw(sketch, monkeypatch, interrupt):
    started, release = asyncio.Event(), asyncio.Event()

    async def extract(http, board, previous, speech):
        if board["items"]:
            assert not previous
            assert speech == "one two three four five six seven eight."
            return Facts(items=[{"title": "fresh"}])
        started.set()
        await release.wait()
        return Facts(items=[{"title": "stale"}])

    monkeypatch.setattr(live_sketcher, "extract", extract)

    async def run():
        hear(sketch, "one two three four five six seven eight.")
        await asyncio.wait_for(started.wait(), 1)
        worker = sketch.worker
        if interrupt == "canvas":
            add_item.operate(sketch.runner.board, sketch.sid, "manual")
        else:
            hear(sketch, "pending")
            if interrupt == "pause":
                await sketch.pause(True)
                hear(sketch, "muted")
            else:
                sketch.invalidate()
            assert not sketch.pending
        release.set()
        await asyncio.gather(worker, return_exceptions=True)
        if interrupt != "canvas":
            assert worker.cancelled()
        titles = {it["title"] for it in sketch.snapshot()["items"]}
        assert titles == ({"manual", "fresh"} if interrupt == "canvas" else set())

    asyncio.run(run())


def test_short_final_and_skipped_pass_are_visible(sketch, monkeypatch):
    async def extract(http, board, previous, speech):
        assert speech == "hello"
        return Facts()

    monkeypatch.setattr(live_sketcher, "extract", extract)

    async def run():
        hear(sketch, "hello", speech_final=True)
        await sketch.worker
        entry, = sketch.runner.store.list_logs(sketch.sid)
        assert entry["result_summary"] == "No new board content"
        assert entry["args"]["words"] == 1

    asyncio.run(run())


def test_voice_reuses_just_drawn_table(sketch):
    from backend.agent import LiveSessionHost

    host = LiveSessionHost(sketch.sid, "room", [], sketch.runner.board)
    host.sketcher = sketch
    add_item.operate(sketch.runner.board, sketch.sid, "User")
    call = {"name": "add_item", "arguments": '{"title":"User (table)"}'}
    assert "Already on board" in host._existing_item(call)["output"]
    call["arguments"] = '{"title":"User","allow_duplicate":true}'
    assert host._existing_item(call) is None


def test_voice_batch_overlaps_render_wait_and_preserves_pending_speech(sketch):
    from backend.agent import LiveSessionHost

    async def run():
        both = asyncio.Event()
        calls = []

        class Feedback:
            async def dispatch(self, call):
                calls.append(call)
                if len(calls) == 2:
                    both.set()
                await both.wait()
                return {"output": "done", "error": False}

        host = LiveSessionHost(sketch.sid, "room", [], sketch.runner.board, feedback=Feedback())
        host.sketcher = sketch
        sketch.pending.append("a new thought")
        await asyncio.wait_for(asyncio.gather(
            host._voice_tool({"name": "add_item"}),
            host._voice_tool({"name": "connect_items"}),
        ), timeout=1)
        await host._voice_tool({"name": "zoom_board"})
        assert sketch.pending == ["a new thought"]

    asyncio.run(run())
