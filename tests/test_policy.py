"""The permission system. These tests pin AGENTS.md Rules 1 and 2."""
import pytest
from lifeassist.graph import ORCHESTRATOR, WORKERS
from lifeassist.policy import Decision, Policy
from lifeassist.settings import paths
from lifeassist.tools import local_tools


@pytest.fixture
def policy():
    return Policy.load(paths().config / "policy.yaml")


def test_every_agent_has_a_policy_entry(policy):
    assert set(policy.agents) == {ORCHESTRATOR, *WORKERS}


def test_orchestrator_has_no_domain_tools(policy):
    """Rule 1: the orchestrator delegates; it never does."""
    allowed = {t.name for t in local_tools()
               if policy.decide(ORCHESTRATOR, t.name)[0] is not Decision.DENY}
    assert allowed == {"log_event", "read_recent_activity"}
    for mcp_tool in ("gmail_search_messages", "gcal_create_event", "school_outlook_send-mail",
                     "workbook_write_rows"):
        assert policy.decide(ORCHESTRATOR, mcp_tool)[0] is Decision.DENY


@pytest.mark.parametrize("agent,tool", [
    ("email_manager", "gmail_send_message"),
    ("email_manager", "gmail_trash_message"),
    ("email_manager", "school_outlook_send-mail"),
    ("email_manager", "work_outlook_delete-mail-message"),
    ("email_manager", "work_google_send_gmail_message"),
    ("email_manager", "gmail_create_filter"),
    ("calendar_manager", "gcal_create_event"),
    ("calendar_manager", "gcal_modify_event"),
    ("calendar_manager", "gcal_delete_event"),
    ("weekly_planner", "workbook_write_rows"),
])
def test_outward_and_destructive_actions_need_approval(policy, agent, tool):
    """Rule 2."""
    assert policy.decide(agent, tool)[0] is Decision.APPROVE


@pytest.mark.parametrize("agent,tool", [
    ("email_manager", "gmail_search_messages"),
    ("email_manager", "categorize_email"),
    ("calendar_manager", "gcal_list_events"),
    ("calendar_manager", "plan_time_blocks"),
    ("weekly_planner", "workbook_read_sheet"),
    ("security_officer", "verify_audit_chain"),
])
def test_reads_are_allowed(policy, agent, tool):
    assert policy.decide(agent, tool)[0] is Decision.ALLOW


@pytest.mark.parametrize("agent,tool", [
    ("weekly_planner", "gmail_search_messages"),    # planner can't read mail
    ("weekly_planner", "gcal_create_event"),
    ("email_manager", "gcal_create_event"),         # email can't touch Google Calendar
    ("email_manager", "workbook_write_rows"),
    ("calendar_manager", "gmail_search_messages"),
    ("security_officer", "gmail_search_messages"),  # security is log-only
    ("security_officer", "workbook_write_rows"),
    ("email_manager", "gmail_forward_message"),     # deny_always
    ("calendar_manager", "gcal_share_calendar"),
    ("nobody", "today"),
])
def test_out_of_lane_is_denied(policy, agent, tool):
    assert policy.decide(agent, tool)[0] is Decision.DENY


@pytest.mark.parametrize("agent,tool", [
    # Softeria (Microsoft 365) names are hyphenated after the prefix.
    ("email_manager", "school_outlook_send-mail"),
    ("email_manager", "school_outlook_reply-mail-message"),
    ("email_manager", "school_outlook_send-draft-message"),
    ("email_manager", "work_outlook_delete-mail-message"),
    # Filesystem + memory writes that change or destroy things.
    ("weekly_planner", "files_write_file"),
    ("weekly_planner", "files_edit_file"),
    ("weekly_planner", "files_move_file"),
    ("weekly_planner", "memory_delete_entities"),
    ("email_manager", "memory_delete_observations"),
])
def test_mcp_writes_need_approval(policy, agent, tool):
    assert policy.decide(agent, tool)[0] is Decision.APPROVE


@pytest.mark.parametrize("agent,tool", [
    ("email_manager", "school_outlook_list-mail-messages"),
    ("email_manager", "school_outlook_create-draft-email"),
    ("email_manager", "work_google_search_gmail_messages"),
    ("email_manager", "canvas_upcoming"),
    ("calendar_manager", "school_outlook_list-calendar-events"),
    ("calendar_manager", "school_outlook_get-calendar-view"),
    ("calendar_manager", "school_outlook_get-schedule"),
    ("calendar_manager", "work_outlook_list-calendar-events"),
    ("calendar_manager", "work_google_get_events"),
    ("calendar_manager", "canvas_missing"),
    ("weekly_planner", "come_follow_me_week"),
    ("weekly_planner", "files_read_text_file"),
    ("weekly_planner", "memory_search_nodes"),
    ("email_manager", "memory_add_observations"),
    ("security_officer", "langsmith_fetch_runs"),
    ("security_officer", "langchain_docs_search"),
    ("security_officer", "context7_query-docs"),
    ("security_officer", "memory_read_graph"),
])
def test_mcp_reads_are_allowed(policy, agent, tool):
    assert policy.decide(agent, tool)[0] is Decision.ALLOW


@pytest.mark.parametrize("agent,tool", [
    ("email_manager", "school_outlook_create-calendar-event"),  # mail lane only
    ("email_manager", "school_outlook_forward-mail-message"),   # deny_always
    ("email_manager", "work_google_create_event"),
    ("calendar_manager", "school_outlook_forward-calendar-event"),
    ("calendar_manager", "school_outlook_list-mail-messages"),
    ("calendar_manager", "work_google_search_gmail_messages"),
    ("security_officer", "canvas_upcoming"),
    ("orchestrator", "come_follow_me_week"),
    ("security_officer", "files_write_file"),             # security stays read-only
    ("security_officer", "memory_create_entities"),
    ("security_officer", "langsmith_push_prompt"),
    ("security_officer", "langsmith_run_experiment"),
    ("email_manager", "files_read_text_file"),
    ("weekly_planner", "langsmith_fetch_runs"),
    ("orchestrator", "memory_read_graph"),                # Rule 1
    ("orchestrator", "context7_query-docs"),
    ("orchestrator", "files_list_directory"),
])
def test_mcp_out_of_lane_is_denied(policy, agent, tool):
    assert policy.decide(agent, tool)[0] is Decision.DENY


@pytest.mark.parametrize("agent,tool", [
    # Real workspace-mcp names (extended Gmail tier, core Calendar tier), as listed live.
    ("email_manager", "gmail_modify_gmail_message_labels"),  # archive / trash via labels
    ("email_manager", "gmail_manage_gmail_label"),
    ("email_manager", "gmail_manage_gmail_filter"),
    ("email_manager", "gmail_send_gmail_message"),
    ("email_manager", "work_google_modify_gmail_message_labels"),
    ("calendar_manager", "gcal_manage_event"),                # create/update/delete in one tool
])
def test_real_google_write_tools_need_approval(policy, agent, tool):
    assert policy.decide(agent, tool)[0] is Decision.APPROVE


@pytest.mark.parametrize("agent,tool", [
    ("email_manager", "gmail_search_gmail_messages"),
    ("email_manager", "gmail_get_gmail_thread_content"),
    ("email_manager", "gmail_draft_gmail_message"),
    ("email_manager", "gmail_list_gmail_labels"),
    ("calendar_manager", "gcal_get_events"),
    ("calendar_manager", "gcal_list_calendars"),
])
def test_real_google_reads_are_allowed(policy, agent, tool):
    assert policy.decide(agent, tool)[0] is Decision.ALLOW


ARCHIVE = {"message_id": "m1", "remove_label_ids": ["INBOX"]}


@pytest.mark.parametrize("agent,tool,args,expected", [
    # The owner's archive rule: exactly "remove INBOX" runs without asking, on any Gmail account.
    ("email_manager", "gmail_modify_gmail_message_labels", ARCHIVE, Decision.ALLOW),
    ("email_manager", "gmail_modify_gmail_message_labels", {**ARCHIVE, "add_label_ids": []}, Decision.ALLOW),
    ("email_manager", "work_google_modify_gmail_message_labels", ARCHIVE, Decision.ALLOW),
    # Anything more than a pure archive still needs the owner.
    ("email_manager", "gmail_modify_gmail_message_labels",
     {"message_id": "m1", "add_label_ids": ["TRASH"]}, Decision.APPROVE),
    ("email_manager", "gmail_modify_gmail_message_labels",
     {**ARCHIVE, "add_label_ids": ["TRASH"]}, Decision.APPROVE),
    ("email_manager", "gmail_modify_gmail_message_labels",
     {"message_id": "m1", "remove_label_ids": ["INBOX", "STARRED"]}, Decision.APPROVE),
    ("email_manager", "gmail_modify_gmail_message_labels", {**ARCHIVE, "surprise": 1}, Decision.APPROVE),
    ("email_manager", "gmail_send_gmail_message", ARCHIVE, Decision.APPROVE),
    # The rule never widens who may call the tool.
    ("calendar_manager", "gmail_modify_gmail_message_labels", ARCHIVE, Decision.DENY),
    ("orchestrator", "gmail_modify_gmail_message_labels", ARCHIVE, Decision.DENY),
])
def test_archive_rule_is_exact(policy, agent, tool, args, expected):
    assert policy.decide_call(agent, tool, args)[0] is expected


@pytest.mark.parametrize("tool", [
    "school_outlook_create-calendar-event", "school_outlook_update-calendar-event",
    "school_outlook_delete-calendar-event", "school_outlook_create-calendar",
    "school_outlook_accept-calendar-event", "school_outlook_decline-calendar-event",
    "school_outlook_tentatively-accept-calendar-event", "school_outlook_cancel-calendar-event",
    "work_outlook_create-calendar-event", "work_outlook_update-calendar-event",
    "work_google_create_event", "work_google_modify_event", "work_google_delete_event",
])
def test_only_the_personal_google_calendar_is_writable(policy, tool):
    """The owner schedules on the personal Google Calendar; school/work calendars are read-only."""
    assert policy.decide("calendar_manager", tool)[0] is Decision.DENY


def test_security_officer_cannot_write_anything_but_alerts(policy):
    writable = {t.name for t in local_tools()
                if policy.decide("security_officer", t.name)[0] is not Decision.DENY}
    assert writable <= {"read_audit_log", "verify_audit_chain", "scan_for_violations",
                        "raise_alert", "list_alerts", "today"}
