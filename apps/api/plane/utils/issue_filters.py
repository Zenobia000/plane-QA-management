# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import re
import uuid
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

# The date from pattern
pattern = re.compile(r"\d+_(weeks|months)$")


# check the valid uuids
def filter_valid_uuids(uuid_list):
    valid_uuids = []
    for uuid_str in uuid_list:
        try:
            uuid_obj = uuid.UUID(uuid_str)
            valid_uuids.append(uuid_obj)
        except ValueError:
            # ignore the invalid uuids
            pass
    return valid_uuids


# Get the 2_weeks, 3_months
def string_date_filter(issue_filter, duration, subsequent, term, date_filter, offset):
    now = timezone.now().date()
    if term == "months":
        if subsequent == "after":
            if offset == "fromnow":
                issue_filter[f"{date_filter}__gte"] = now + timedelta(days=duration * 30)
            else:
                issue_filter[f"{date_filter}__gte"] = now - timedelta(days=duration * 30)
        else:
            if offset == "fromnow":
                issue_filter[f"{date_filter}__lte"] = now + timedelta(days=duration * 30)
            else:
                issue_filter[f"{date_filter}__lte"] = now - timedelta(days=duration * 30)
    if term == "weeks":
        if subsequent == "after":
            if offset == "fromnow":
                issue_filter[f"{date_filter}__gte"] = now + timedelta(weeks=duration)
            else:
                issue_filter[f"{date_filter}__gte"] = now - timedelta(weeks=duration)
        else:
            if offset == "fromnow":
                issue_filter[f"{date_filter}__lte"] = now + timedelta(weeks=duration)
            else:
                issue_filter[f"{date_filter}__lte"] = now - timedelta(weeks=duration)


def date_filter(issue_filter, date_term, queries):
    """
    Handle all date filters
    """
    for query in queries:
        date_query = query.split(";")
        if date_query:
            if len(date_query) >= 2:
                match = pattern.match(date_query[0])
                if match:
                    if len(date_query) == 3:
                        digit, term = date_query[0].split("_")
                        string_date_filter(
                            issue_filter=issue_filter,
                            duration=int(digit),
                            subsequent=date_query[1],
                            term=term,
                            date_filter=date_term,
                            offset=date_query[2],
                        )
                else:
                    if "after" in date_query:
                        issue_filter[f"{date_term}__gte"] = date_query[0]
                    else:
                        issue_filter[f"{date_term}__lte"] = date_query[0]
            else:
                issue_filter[f"{date_term}__contains"] = date_query[0]


def filter_state(params, issue_filter, method, prefix=""):
    if method == "GET":
        states = [item for item in params.get("state").split(",") if item != "null"]
        states = filter_valid_uuids(states)
        if len(states) and "" not in states:
            issue_filter[f"{prefix}state__in"] = states
    else:
        if params.get("state", None) and len(params.get("state")) and params.get("state") != "null":
            issue_filter[f"{prefix}state__in"] = params.get("state")
    return issue_filter


def filter_state_group(params, issue_filter, method, prefix=""):
    if method == "GET":
        state_group = [item for item in params.get("state_group").split(",") if item != "null"]
        if len(state_group) and "" not in state_group:
            issue_filter[f"{prefix}state__group__in"] = state_group
    else:
        if params.get("state_group", None) and len(params.get("state_group")) and params.get("state_group") != "null":
            issue_filter[f"{prefix}state__group__in"] = params.get("state_group")
    return issue_filter


def filter_estimate_point(params, issue_filter, method, prefix=""):
    if method == "GET":
        estimate_points = [item for item in params.get("estimate_point").split(",") if item != "null"]
        if len(estimate_points) and "" not in estimate_points:
            issue_filter[f"{prefix}estimate_point__in"] = estimate_points
    else:
        if (
            params.get("estimate_point", None)
            and len(params.get("estimate_point"))
            and params.get("estimate_point") != "null"
        ):
            issue_filter[f"{prefix}estimate_point__in"] = params.get("estimate_point")
    return issue_filter


def filter_priority(params, issue_filter, method, prefix=""):
    if method == "GET":
        priorities = [item for item in params.get("priority").split(",") if item != "null"]
        if len(priorities) and "" not in priorities:
            issue_filter[f"{prefix}priority__in"] = priorities
    else:
        if params.get("priority", None) and len(params.get("priority")) and params.get("priority") != "null":
            issue_filter[f"{prefix}priority__in"] = params.get("priority")
    return issue_filter


def filter_parent(params, issue_filter, method, prefix=""):
    if method == "GET":
        parents = [item for item in params.get("parent").split(",") if item != "null"]
        if "None" in parents:
            issue_filter[f"{prefix}parent__isnull"] = True
        parents = filter_valid_uuids(parents)
        if len(parents) and "" not in parents:
            issue_filter[f"{prefix}parent__in"] = parents
    else:
        if params.get("parent", None) and len(params.get("parent")) and params.get("parent") != "null":
            issue_filter[f"{prefix}parent__in"] = params.get("parent")
    return issue_filter


def filter_labels(params, issue_filter, method, prefix=""):
    if method == "GET":
        labels = [item for item in params.get("labels").split(",") if item != "null"]
        if "None" in labels:
            issue_filter[f"{prefix}labels__isnull"] = True
        labels = filter_valid_uuids(labels)
        if len(labels) and "" not in labels:
            issue_filter[f"{prefix}labels__in"] = labels
    else:
        if params.get("labels", None) and len(params.get("labels")) and params.get("labels") != "null":
            issue_filter[f"{prefix}labels__in"] = params.get("labels")
    issue_filter[f"{prefix}label_issue__deleted_at__isnull"] = True
    return issue_filter


def filter_issue_type(params, issue_filter, method, prefix=""):
    """Work item type, which is a different question from `type`.

    `type` was already taken by the backlog/active state-group shortcut long before types
    existed, so the key the frontend has always sent for this is `issue_type`. Until now
    nothing consumed it server-side and the parameter was silently dropped -- which is why
    filtering a project list by Epic returned everything.

    "None" selects untyped work items, matching how labels and assignees spell it.
    """
    if method == "GET":
        types = [item for item in params.get("issue_type").split(",") if item != "null"]
        if "None" in types:
            issue_filter[f"{prefix}type__isnull"] = True
        types = filter_valid_uuids(types)
        if len(types) and "" not in types:
            issue_filter[f"{prefix}type__in"] = types
    else:
        if params.get("issue_type", None) and len(params.get("issue_type")) and params.get("issue_type") != "null":
            issue_filter[f"{prefix}type__in"] = params.get("issue_type")
    return issue_filter


def filter_requirement_kind(params, issue_filter, method, prefix=""):
    """Functional requirement, quality requirement, or not a requirement at all.

    Unknown values are passed to `__in` rather than dropped, so a request for a kind that
    does not exist returns nothing. That is the honest answer and the one `priority` already
    gives; the alternative -- ignoring the parameter -- returns the whole project and reads
    as "there are no NFRs here" when the truth is "you spelled it wrong". `issue_type` shipped
    with exactly that bug and the docstring above it exists to record it.

    No "None" spelling, unlike labels or assignees. The field is never null: work items that
    state no requirement carry `none`, which is a value a caller can ask for by name.
    """
    if method == "GET":
        kinds = [item for item in params.get("requirement_kind").split(",") if item != "null"]
        if len(kinds) and "" not in kinds:
            issue_filter[f"{prefix}requirement_kind__in"] = kinds
    else:
        requested = params.get("requirement_kind", None)
        if requested and len(requested) and requested != "null":
            issue_filter[f"{prefix}requirement_kind__in"] = requested
    return issue_filter


def filter_assignees(params, issue_filter, method, prefix=""):
    if method == "GET":
        assignees = [item for item in params.get("assignees").split(",") if item != "null"]
        if "None" in assignees:
            issue_filter[f"{prefix}assignees__isnull"] = True
        assignees = filter_valid_uuids(assignees)
        if len(assignees) and "" not in assignees:
            issue_filter[f"{prefix}assignees__in"] = assignees
    else:
        if params.get("assignees", None) and len(params.get("assignees")) and params.get("assignees") != "null":
            issue_filter[f"{prefix}assignees__in"] = params.get("assignees")
    issue_filter[f"{prefix}issue_assignee__deleted_at__isnull"] = True
    return issue_filter


def filter_mentions(params, issue_filter, method, prefix=""):
    if method == "GET":
        mentions = [item for item in params.get("mentions").split(",") if item != "null"]
        mentions = filter_valid_uuids(mentions)
        if len(mentions) and "" not in mentions:
            issue_filter[f"{prefix}issue_mention__mention__id__in"] = mentions
    else:
        if params.get("mentions", None) and len(params.get("mentions")) and params.get("mentions") != "null":
            issue_filter[f"{prefix}issue_mention__mention__id__in"] = params.get("mentions")
    return issue_filter


def filter_created_by(params, issue_filter, method, prefix=""):
    if method == "GET":
        created_bys = [item for item in params.get("created_by").split(",") if item != "null"]
        if "None" in created_bys:
            issue_filter[f"{prefix}created_by__isnull"] = True
        created_bys = filter_valid_uuids(created_bys)
        if len(created_bys) and "" not in created_bys:
            issue_filter[f"{prefix}created_by__in"] = created_bys
    else:
        if params.get("created_by", None) and len(params.get("created_by")) and params.get("created_by") != "null":
            issue_filter[f"{prefix}created_by__in"] = params.get("created_by")
    return issue_filter


def filter_name(params, issue_filter, method, prefix=""):
    if params.get("name", "") != "":
        issue_filter[f"{prefix}name__icontains"] = params.get("name")
    return issue_filter


def filter_created_at(params, issue_filter, method, prefix=""):
    if method == "GET":
        created_ats = params.get("created_at").split(",")
        if len(created_ats) and "" not in created_ats:
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}created_at__date",
                queries=created_ats,
            )
    else:
        if params.get("created_at", None) and len(params.get("created_at")):
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}created_at__date",
                queries=params.get("created_at", []),
            )
    return issue_filter


def filter_updated_at(params, issue_filter, method, prefix=""):
    if method == "GET":
        updated_ats = params.get("updated_at").split(",")
        if len(updated_ats) and "" not in updated_ats:
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}updated_at__date",
                queries=updated_ats,
            )
    else:
        if params.get("updated_at", None) and len(params.get("updated_at")):
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}updated_at__date",
                queries=params.get("updated_at", []),
            )
    return issue_filter


def filter_start_date(params, issue_filter, method, prefix=""):
    if method == "GET":
        start_dates = params.get("start_date").split(",")
        if len(start_dates) and "" not in start_dates:
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}start_date",
                queries=start_dates,
            )
    else:
        if params.get("start_date", None) and len(params.get("start_date")):
            issue_filter[f"{prefix}start_date"] = params.get("start_date")
    return issue_filter


def filter_target_date(params, issue_filter, method, prefix=""):
    if method == "GET":
        target_dates = params.get("target_date").split(",")
        if len(target_dates) and "" not in target_dates:
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}target_date",
                queries=target_dates,
            )
    else:
        if params.get("target_date", None) and len(params.get("target_date")):
            issue_filter[f"{prefix}target_date"] = params.get("target_date")
    return issue_filter


def filter_completed_at(params, issue_filter, method, prefix=""):
    if method == "GET":
        completed_ats = params.get("completed_at").split(",")
        if len(completed_ats) and "" not in completed_ats:
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}completed_at__date",
                queries=completed_ats,
            )
    else:
        if params.get("completed_at", None) and len(params.get("completed_at")):
            date_filter(
                issue_filter=issue_filter,
                date_term=f"{prefix}completed_at__date",
                queries=params.get("completed_at", []),
            )
    return issue_filter


def filter_issue_state_type(params, issue_filter, method, prefix=""):
    type = params.get("type", "all")
    group = ["backlog", "unstarted", "started", "completed", "cancelled"]
    if type == "backlog":
        group = ["backlog"]
    if type == "active":
        group = ["unstarted", "started"]

    issue_filter[f"{prefix}state__group__in"] = group
    return issue_filter


def filter_project(params, issue_filter, method, prefix=""):
    if method == "GET":
        projects = [item for item in params.get("project").split(",") if item != "null"]
        projects = filter_valid_uuids(projects)
        if len(projects) and "" not in projects:
            issue_filter[f"{prefix}project__in"] = projects
    else:
        if params.get("project", None) and len(params.get("project")) and params.get("project") != "null":
            issue_filter[f"{prefix}project__in"] = params.get("project")
    return issue_filter


def filter_cycle(params, issue_filter, method, prefix=""):
    if method == "GET":
        cycles = [item for item in params.get("cycle").split(",") if item != "null"]
        if "None" in cycles:
            issue_filter[f"{prefix}issue_cycle__cycle_id__isnull"] = True
        cycles = filter_valid_uuids(cycles)
        if len(cycles) and "" not in cycles:
            issue_filter[f"{prefix}issue_cycle__cycle_id__in"] = cycles
    else:
        if params.get("cycle", None) and len(params.get("cycle")) and params.get("cycle") != "null":
            issue_filter[f"{prefix}issue_cycle__cycle_id__in"] = params.get("cycle")
    issue_filter[f"{prefix}issue_cycle__deleted_at__isnull"] = True
    return issue_filter


def filter_module(params, issue_filter, method, prefix=""):
    if method == "GET":
        modules = [item for item in params.get("module").split(",") if item != "null"]
        if "None" in modules:
            issue_filter[f"{prefix}issue_module__module_id__isnull"] = True
        modules = filter_valid_uuids(modules)
        if len(modules) and "" not in modules:
            issue_filter[f"{prefix}issue_module__module_id__in"] = modules
    else:
        if params.get("module", None) and len(params.get("module")) and params.get("module") != "null":
            issue_filter[f"{prefix}issue_module__module_id__in"] = params.get("module")
    issue_filter[f"{prefix}issue_module__deleted_at__isnull"] = True
    return issue_filter


def filter_intake_status(params, issue_filter, method, prefix=""):
    if method == "GET":
        status = [item for item in params.get("intake_status").split(",") if item != "null"]
        if len(status) and "" not in status:
            issue_filter[f"{prefix}issue_intake__status__in"] = status
    else:
        if (
            params.get("intake_status", None)
            and len(params.get("intake_status"))
            and params.get("intake_status") != "null"
        ):
            issue_filter[f"{prefix}issue_intake__status__in"] = params.get("inbox_status")
    return issue_filter


def filter_inbox_status(params, issue_filter, method, prefix=""):
    if method == "GET":
        status = [item for item in params.get("inbox_status").split(",") if item != "null"]
        if len(status) and "" not in status:
            issue_filter[f"{prefix}issue_intake__status__in"] = status
    else:
        if (
            params.get("inbox_status", None)
            and len(params.get("inbox_status"))
            and params.get("inbox_status") != "null"
        ):
            issue_filter[f"{prefix}issue_intake__status__in"] = params.get("inbox_status")
    return issue_filter


def filter_sub_issue_toggle(params, issue_filter, method, prefix=""):
    if method == "GET":
        sub_issue = params.get("sub_issue", "false")
        if sub_issue == "false":
            issue_filter[f"{prefix}parent__isnull"] = True
    else:
        sub_issue = params.get("sub_issue", "false")
        if sub_issue == "false":
            issue_filter[f"{prefix}parent__isnull"] = True
    return issue_filter


def actionable_work_item_ids():
    """Work items somebody can pick up, as a subquery: not a summary, and not an epic.

    Two clauses because a summary can be either shape. The structural one is a live child,
    defined here exactly as `sub_issues_count` defines it everywhere else -- per
    `Issue.issue_objects`, so an archived or draft or soft-deleted child leaves its parent a
    leaf. One definition rather than two: the app API reaches it through `issue_filters`, the
    token API applies it directly, and if they diverged the number on a row would stop
    agreeing with whether the row is shown.

    The second clause is the type's `is_epic`, and it exists because the structural test
    misses the case it most needs to catch. An epic nobody has broken down yet holds no live
    child, so it reads as a leaf and lands in the work-item list -- which is how `DEMO-5` on
    this instance showed up beside the stories. Childlessness is not what makes an epic a
    summary; being an epic is. Its state is still hand-set, its estimate is still blank, and
    `plane/app/views/issue/epic.py` still has to disregard both, so the reason the docstring
    below gives for dropping summaries applies to it whether or not anything hangs off it.
    The work it names is "break this down", which belongs on the epics page next to the
    progress bar that says nothing is under it.

    `is_epic` rather than the level or the type name: level 0 is breadth, not role, and a
    workspace can rename or add types at will (see `IssueType.needs_acceptance` for the same
    argument). Written as a positive filter with an explicit null branch because a bare
    `exclude(type__is_epic=True)` reasons about a nullable join, and every untyped work item
    -- upstream's default, and most of what an existing project holds -- has to survive.

    Expressed as a complement because callers apply it as a positive `pk__in`. The inner
    query is the set of nodes holding a live child; this is everything else that is not an
    epic.
    """
    from plane.db.models import Issue

    summarising = Issue.issue_objects.filter(parent__isnull=False).values("parent_id")
    return (
        Issue.issue_objects.filter(Q(type__isnull=True) | Q(type__is_epic=False))
        .exclude(pk__in=summarising)
        .values("pk")
    )


def wants_leaf_only(params):
    """Whether a request asked for actionable work only. Query strings carry booleans as text."""
    return str(params.get("leaf_only", "false")).lower() in ("true", "1")


def wants_epic(params):
    """Whether a request asked for the epics. Read by two filters, so it lives out here."""
    return str(params.get("epic", "false")).lower() in ("true", "1")


def filter_leaf_only(params, issue_filter, method, prefix=""):
    """Keep only the nodes that are not summaries of other nodes.

    `sub_issue` is the neighbouring toggle and it does the opposite of what this needs:
    `sub_issue=false` sets `parent__isnull=True`, which keeps the roots and drops every
    descendant. Asking for a to-do list means dropping the roots instead -- an epic's own
    state is a hand-set summary of the work its stories represent, its estimate is blank
    because points attach to stories, and `plane/app/views/issue/epic.py` already has to
    ignore both to keep from counting a summary beside the thing it summarises. A field the
    reporting layer must disregard does not belong in a list of what to work on.

    A node is a summary two ways, and `actionable_work_item_ids` tests for both: it holds a
    live child, or its type carries `is_epic`. The structural test alone let a childless epic
    through, which is the one case the paragraph above most wants gone -- an epic nobody has
    broken down has the same hand-set state and the same blank estimate as one that has been.
    The live-child half is defined exactly as `sub_issues_count` defines it, and sharing one
    definition is the point: two would drift, and the number on the row would stop agreeing
    with whether the row is shown.

    Defects survive, which is intended. They are parentless and nobody breaks them down, so
    they are leaves -- and a defect is precisely a thing somebody has to do.

    **Yields to `epic`.** This filter exists to drop summaries and an epic is the summary it
    names, so `epic=true&leaf_only=true` asks for exactly the rows the two clauses each
    remove -- now empty rather than merely near-empty, since the epic clause no longer spares
    the undecomposed ones. Refusing the combination here rather than in one client keeps the
    CLI, MCP, SDK and any saved view from reproducing the same silent hole.
    """
    if wants_epic(params) or not wants_leaf_only(params):
        return issue_filter

    # A positive `pk__in`, because `issue_filters` returns kwargs for `.filter(**filters)`
    # and a kwargs dict cannot carry a negation -- nor the `type IS NULL OR NOT is_epic` that
    # sparing untyped work items needs.
    issue_filter[f"{prefix}pk__in"] = actionable_work_item_ids()
    return issue_filter


def filter_epic(params, issue_filter, method, prefix=""):
    """Keep only work items whose type carries `is_epic`.

    A boolean rather than a type id, because "the epics" is a question about the flag, and
    the caller asking it -- the epics list -- has no reason to know which id happens to
    carry the flag in this workspace. `issue_type` remains the way to filter by a specific
    type; this is the way to filter by the role a type plays.

    Only the positive direction is supported. "Everything that is not an epic" has to
    include untyped work items, which is `type IS NULL OR is_epic = false` -- an OR that a
    kwargs dict returned for `.filter(**filters)` cannot carry. Nothing needs it today, and
    an `epic=false` that quietly dropped every untyped item would be worse than its absence.

    Takes precedence over `leaf_only`, which is resolved in `filter_leaf_only` -- see the
    note there on why the two cannot both apply.
    """
    if wants_epic(params):
        issue_filter[f"{prefix}type__is_epic"] = True
    return issue_filter


def filter_subscribed_issues(params, issue_filter, method, prefix=""):
    if method == "GET":
        subscribers = [item for item in params.get("subscriber").split(",") if item != "null"]
        subscribers = filter_valid_uuids(subscribers)
        if len(subscribers) and "" not in subscribers:
            issue_filter[f"{prefix}issue_subscribers__subscriber_id__in"] = subscribers
    else:
        if params.get("subscriber", None) and len(params.get("subscriber")) and params.get("subscriber") != "null":
            issue_filter[f"{prefix}issue_subscribers__subscriber_id__in"] = params.get("subscriber")
    issue_filter[f"{prefix}issue_subscribers__deleted_at__isnull"] = True

    return issue_filter


def filter_start_target_date_issues(params, issue_filter, method, prefix=""):
    start_target_date = params.get("start_target_date", "false")
    if start_target_date == "true":
        issue_filter[f"{prefix}target_date__isnull"] = False
        issue_filter[f"{prefix}start_date__isnull"] = False
    return issue_filter


def filter_logged_by(params, issue_filter, method, prefix=""):
    if method == "GET":
        logged_bys = [item for item in params.get("logged_by").split(",") if item != "null"]
        if "None" in logged_bys:
            issue_filter[f"{prefix}logged_by__isnull"] = True
        logged_bys = filter_valid_uuids(logged_bys)
        if len(logged_bys) and "" not in logged_bys:
            issue_filter[f"{prefix}logged_by__in"] = logged_bys
    else:
        if params.get("logged_by", None) and len(params.get("logged_by")) and params.get("logged_by") != "null":
            issue_filter[f"{prefix}logged_by__in"] = params.get("logged_by")
    return issue_filter


def issue_filters(query_params, method, prefix=""):
    issue_filter = {}

    ISSUE_FILTER = {
        "state": filter_state,
        "state_group": filter_state_group,
        "estimate_point": filter_estimate_point,
        "priority": filter_priority,
        "parent": filter_parent,
        "labels": filter_labels,
        "assignees": filter_assignees,
        "mentions": filter_mentions,
        "created_by": filter_created_by,
        "logged_by": filter_logged_by,
        "name": filter_name,
        "created_at": filter_created_at,
        "updated_at": filter_updated_at,
        "start_date": filter_start_date,
        "target_date": filter_target_date,
        "completed_at": filter_completed_at,
        "type": filter_issue_state_type,
        "issue_type": filter_issue_type,
        "requirement_kind": filter_requirement_kind,
        "epic": filter_epic,
        "project": filter_project,
        "cycle": filter_cycle,
        "module": filter_module,
        "intake_status": filter_intake_status,
        "inbox_status": filter_inbox_status,
        "sub_issue": filter_sub_issue_toggle,
        "leaf_only": filter_leaf_only,
        "subscriber": filter_subscribed_issues,
        "start_target_date": filter_start_target_date_issues,
    }

    for key, value in ISSUE_FILTER.items():
        if key in query_params:
            func = value
            func(query_params, issue_filter, method, prefix)
    return issue_filter
