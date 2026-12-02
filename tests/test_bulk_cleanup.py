"""Bulk Gmail cleanup safety: the 1,000-message batch tool always needs the owner, and
emails from people go to a review list instead of being deleted."""
import pytest
from lifeassist.policy import Decision, Policy
from lifeassist.settings import paths
from lifeassist.tools import review_tools
from lifeassist.tools.common import now_local

BATCH = "gmail_batch_modify_gmail_message_labels"


@pytest.fixture
def policy():
    return Policy.load(paths().config / "policy.yaml")


@pytest.mark.parametrize("args", [
    {"message_ids": ["a", "b"], "add_label_ids": ["TRASH"]},
    {"message_ids": ["a", "b"], "remove_label_ids": ["INBOX"]},   # even a pure bulk archive asks
    {"message_ids": ["a"], "add_label_ids": ["Review"]},
])
def test_batch_label_changes_always_need_the_owner(policy, args):
    assert policy.decide_call("email_manager", BATCH, args)[0] is Decision.APPROVE


def test_batch_tool_is_out_of_reach_for_other_agents(policy):
    for agent in ("orchestrator", "calendar_manager", "weekly_planner", "security_officer"):
        assert policy.decide_call(agent, BATCH, {"message_ids": ["a"], "add_label_ids": ["TRASH"]})[0] is Decision.DENY


SINGLE = "gmail_modify_gmail_message_labels"


@pytest.mark.parametrize("args,expected", [
    # Organize: adding the owner's own labels (Label_*) runs without a prompt...
    ({"message_id": "m", "add_label_ids": ["Label_12"]}, Decision.ALLOW),
    ({"message_id": "m", "add_label_ids": ["Label_12"], "remove_label_ids": ["INBOX"]}, Decision.ALLOW),
    ({"message_id": "m", "add_label_ids": ["Label_1", "Label_2"]}, Decision.ALLOW),
    # ...but never a system label, never mixed in with one, never an empty add.
    ({"message_id": "m", "add_label_ids": ["TRASH"]}, Decision.APPROVE),
    ({"message_id": "m", "add_label_ids": ["Label_1", "TRASH"]}, Decision.APPROVE),
    ({"message_id": "m", "add_label_ids": ["SPAM"]}, Decision.APPROVE),
    ({"message_id": "m", "add_label_ids": ["STARRED"]}, Decision.APPROVE),
    ({"message_id": "m", "add_label_ids": []}, Decision.APPROVE),
    ({"message_id": "m", "add_label_ids": ["Label_1"], "remove_label_ids": ["STARRED"]}, Decision.APPROVE),
])
def test_label_organizing_rule(policy, args, expected):
    assert policy.decide_call("email_manager", SINGLE, args)[0] is expected


def test_school_mail_is_recorded_then_deletable(policy):
    from lifeassist.tools import school_tools
    trash = {"message_id": "s1", "add_label_ids": ["TRASH"]}
    assert policy.decide_call("email_manager", SINGLE, trash)[0] is Decision.APPROVE
    assert "kind must be" in school_tools.record_school_highlight.invoke(
        {"message_id": "s1", "kind": "grade", "source": "CSE 310", "summary": "x"})
    assert school_tools.record_school_highlight.invoke(
        {"message_id": "s1", "kind": "invitation", "source": "CSE 310",
         "summary": "Invited to join the Team 4 project Slack", "action": "accept by Friday"}) == "recorded"
    assert policy.decide_call("email_manager", SINGLE, trash)[0] is Decision.ALLOW
    report = school_tools.read_school_report.invoke({})
    assert "## Invitations to join something" in report and "accept by Friday" in report


def test_review_list_records_people_without_deleting_and_dedupes():
    items = [{"sender": "Jane Doe <jane@example.com>", "subject": "Dinner | Sunday?", "date": "2025-03-14",
              "message_id": "m1", "link": "https://mail.google.com/mail/u/0/#all/m1"},
             {"sender": "Grandpa <g@example.com>", "subject": "Photos", "message_id": "m2"}]
    out = review_tools.save_email_review_list.invoke({"items": items})
    assert out.startswith("added 2")
    assert review_tools.save_email_review_list.invoke({"items": items}).startswith("added 0")
    text = (paths().reports / "email-review" / f"{now_local().date().isoformat()}.md").read_text(encoding="utf-8")
    assert "Jane Doe" in text and "Dinner / Sunday?" in text and "Nothing here was deleted" in text
