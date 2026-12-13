from types import SimpleNamespace
from uuid import uuid4

from ginus.agent.events import RunEmitter
from ginus.persistence.conversations import ConversationStore
from ginus.services.agent import AgentService, build_content


def test_stopped_reply_only_persists_streamed_text(tmp_path):
    sid, rid = str(uuid4()), str(uuid4())
    emitter = RunEmitter(SimpleNamespace(emit=lambda *_: None), sid, rid)
    assert AgentService._cancelled_result(emitter)["text"] == ""
    emitter.delta("你好")
    emitter.delta("\n**半句")
    result = AgentService._cancelled_result(emitter)
    ConversationStore(tmp_path).append_assistant(
        sid, run_id=rid, status=result["status"], content=build_content(result), error=None
    )
    saved = ConversationStore(tmp_path).assistant_record(sid, rid)
    assert saved["status"] == "cancelled"
    assert saved["content"] == [{"type": "text", "text": "你好\n**半句"}]


def test_regenerated_reply_keeps_turn_and_revision(tmp_path):
    sid, rid = str(uuid4()), str(uuid4())
    store = ConversationStore(tmp_path)
    question = store.append_user(sid, text="first", agent_type="ask")

    def answer(status):
        return store.append_assistant(
            sid, run_id=rid, status=status, content=[{"type": "text", "text": status}], error=None
        )

    stopped = answer("cancelled")
    later = store.append_user(sid, text="second", agent_type="ask")
    answer("cancelled")
    final = answer("complete")
    reopened = ConversationStore(tmp_path)
    rows = reopened.records(sid)
    assert [row["message_id"] for row in rows] == [
        question["message_id"], final["message_id"], later["message_id"]
    ]
    assert rows[1]["turn_seq"] == stopped["seq"]
    assert reopened.records(sid, later["seq"]) == [rows[1]]
    assert reopened.last_seq(sid) == final["seq"]
    assert reopened.append_user(sid, text="third", agent_type="ask")["seq"] == final["seq"] + 1


def test_resume_earlier_turn_discards_later_history(tmp_path):
    sid, first, second = str(uuid4()), str(uuid4()), str(uuid4())
    store = ConversationStore(tmp_path)
    questions = []
    for rid in (first, second):
        questions.append(store.append_user(sid, text=rid, agent_type="ask"))
        store.append_assistant(sid, run_id=rid, status="cancelled", content=[], error=None)
    assert store.truncate_after_question(sid, questions[0]["message_id"], first)[1] == [
        questions[1]["message_id"]
    ]
    reopened = ConversationStore(tmp_path)
    assert [row["message_id"] for row in reopened.records(sid)] == [questions[0]["message_id"]]
    assert reopened.last_seq(sid) > 4
    reopened.append_assistant(sid, run_id=first, status="complete", content=[], error=None)
    assert [row["role"] for row in reopened.records(sid)] == ["user", "assistant"]


def test_edit_completed_question_replaces_later_messages(tmp_path):
    sid, rid = str(uuid4()), str(uuid4())
    store = ConversationStore(tmp_path)
    first = store.append_user(sid, text="old", agent_type="ask")
    store.append_assistant(sid, run_id=rid, status="complete", content=[], error=None)
    later = store.append_user(sid, text="later", agent_type="ask")
    edited, removed = store.truncate_after_question(sid, first["message_id"], rid, text="edited")
    assert removed == [later["message_id"]]
    assert edited["message_id"] == first["message_id"]
    assert edited["text"] == "edited"
    assert ConversationStore(tmp_path).records(sid) == [edited]
