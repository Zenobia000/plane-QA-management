# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Filtering the work-item list by type, and by the epic role a type plays.

Two parameters, deliberately not one. `issue_type` names specific types and is the key the
frontend has always sent -- it was accepted into the query string and then dropped, because
`ISSUE_FILTER` had no handler for it, so filtering a list by Epic returned everything.
`epic` asks the other question: which type carries `is_epic`, whatever its id is in this
workspace. The epics list asks the second because it cannot know the answer to the first.

Note `type` is neither of these. It was taken by the backlog/active state-group shortcut
long before work item types existed, and it still means that.
"""

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueType, Project, ProjectIssueType, ProjectMember


def list_url(slug, project_id):
    return f"/api/workspaces/{slug}/projects/{project_id}/issues/"


def names(payload):
    rows = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    return {row["name"] for row in rows}


@pytest.fixture
def typed_backlog(db, workspace, create_user):
    """One epic, one story, one bug, and one work item with no type at all.

    The story sits **under** the epic, which is what makes the `leaf_only` interaction
    testable: that filter drops nodes holding a live child, so an epic nobody has broken
    down is indistinguishable from one the filter would have kept anyway. Parenting an
    existing row rather than adding one keeps every count below unchanged.
    """
    project = Project.objects.create(
        name="Typed", identifier="TYPD", workspace=workspace, created_by=create_user, is_issue_type_enabled=True
    )
    ProjectMember.objects.create(workspace=workspace, project=project, member=create_user, role=20, is_active=True)

    types = {}
    for name, level, is_epic in (("Epic", 0, True), ("Story", 2, False), ("Bug", 2, False)):
        issue_type = IssueType.objects.create(workspace=workspace, name=name, level=level, is_epic=is_epic)
        ProjectIssueType.objects.create(
            project=project, workspace=workspace, issue_type=issue_type, level=level, is_default=name == "Story"
        )
        types[name] = issue_type

    def make(name, issue_type=None, parent=None):
        return Issue.objects.create(
            workspace=workspace, project=project, name=name, type=issue_type, parent=parent
        )

    epic = make("Search everywhere", types["Epic"])
    return {
        "project": project,
        "types": types,
        "epic": epic,
        "story": make("Look up by serial", types["Story"], parent=epic),
        "bug": make("Write-back returns 503", types["Bug"]),
        "untyped": make("Legacy item"),
    }


@pytest.mark.contract
@pytest.mark.django_db
class TestWorkItemTypeFilters:
    def test_without_a_type_parameter_the_list_is_unchanged(self, session_client, workspace, typed_backlog):
        response = session_client.get(list_url(workspace.slug, typed_backlog["project"].id))

        assert response.status_code == status.HTTP_200_OK
        assert names(response.json()) == {
            "Search everywhere",
            "Look up by serial",
            "Write-back returns 503",
            "Legacy item",
        }

    def test_issue_type_selects_the_named_types(self, session_client, workspace, typed_backlog):
        """The regression this parameter existed for: it used to be accepted and ignored."""
        response = session_client.get(
            list_url(workspace.slug, typed_backlog["project"].id),
            {"issue_type": str(typed_backlog["types"]["Story"].id)},
        )

        assert response.status_code == status.HTTP_200_OK
        assert names(response.json()) == {"Look up by serial"}

    def test_issue_type_accepts_more_than_one(self, session_client, workspace, typed_backlog):
        response = session_client.get(
            list_url(workspace.slug, typed_backlog["project"].id),
            {"issue_type": f"{typed_backlog['types']['Story'].id},{typed_backlog['types']['Bug'].id}"},
        )

        assert names(response.json()) == {"Look up by serial", "Write-back returns 503"}

    def test_issue_type_none_selects_the_untyped(self, session_client, workspace, typed_backlog):
        """Spelled the way labels and assignees spell it, so one convention covers all three."""
        response = session_client.get(
            list_url(workspace.slug, typed_backlog["project"].id), {"issue_type": "None"}
        )

        assert names(response.json()) == {"Legacy item"}

    def test_epic_true_selects_by_the_flag_rather_than_by_id(self, session_client, workspace, typed_backlog):
        response = session_client.get(list_url(workspace.slug, typed_backlog["project"].id), {"epic": "true"})

        assert response.status_code == status.HTTP_200_OK
        assert names(response.json()) == {"Search everywhere"}

    def test_epic_false_is_not_a_filter(self, session_client, workspace, typed_backlog):
        """Deliberate: "not an epic" has to include untyped items, which needs an OR.

        `issue_filters` returns kwargs for `.filter(**filters)` and a kwargs dict cannot
        carry one, so the parameter is ignored rather than answered wrongly. An `epic=false`
        that silently dropped every untyped work item would be worse than its absence.
        """
        response = session_client.get(list_url(workspace.slug, typed_backlog["project"].id), {"epic": "false"})

        assert names(response.json()) == {
            "Search everywhere",
            "Look up by serial",
            "Write-back returns 503",
            "Legacy item",
        }

    def test_epic_survives_leaf_only(self, session_client, workspace, typed_backlog):
        """The regression: the epics list sent both and got back the epics nobody had used.

        `leaf_only` drops nodes that summarise other nodes, which is what an epic *is* --
        so the two clauses each remove exactly what the other asks for. The web client sent
        `leaf_only=true` by default and the page rendered 1 epic of 5 on the demo project,
        the only one with no feature under it yet. `epic` wins, here rather than in one
        client, so the CLI, MCP and any saved view cannot reproduce the same silent hole.

        Now that `leaf_only` drops epics by type as well, the combination would return
        nothing at all rather than that one row, which makes the yield load-bearing rather
        than merely tidy.
        """
        response = session_client.get(
            list_url(workspace.slug, typed_backlog["project"].id), {"epic": "true", "leaf_only": "true"}
        )

        assert response.status_code == status.HTTP_200_OK
        assert names(response.json()) == {"Search everywhere"}

    def test_leaf_only_still_drops_summaries_when_epic_is_not_asked_for(
        self, session_client, workspace, typed_backlog
    ):
        """The yield is scoped to `epic`; the filter's own job is untouched.

        Without it this fix would read as "leaf_only stopped working", which is the failure
        that would actually matter to the work-item list.
        """
        response = session_client.get(
            list_url(workspace.slug, typed_backlog["project"].id), {"leaf_only": "true"}
        )

        assert response.status_code == status.HTTP_200_OK
        # The epic holds a live child, so it is a summary and drops out.
        assert names(response.json()) == {
            "Look up by serial",
            "Write-back returns 503",
            "Legacy item",
        }

    def test_leaf_only_drops_an_epic_nobody_has_broken_down(
        self, session_client, workspace, typed_backlog
    ):
        """The childless epic is the case the structural test misses.

        Holding no live child, it satisfies the leaf definition and rode into the work-item
        list beside the stories -- `DEMO-5` on this instance, seeded parentless and empty on
        purpose. What makes an epic a summary is being an epic, not what happens to hang off
        it: its state is hand-set and its estimate is blank either way.
        """
        Issue.objects.create(
            workspace=workspace,
            project=typed_backlog["project"],
            name="Self-service returns",
            type=typed_backlog["types"]["Epic"],
        )

        response = session_client.get(
            list_url(workspace.slug, typed_backlog["project"].id), {"leaf_only": "true"}
        )

        assert response.status_code == status.HTTP_200_OK
        returned = names(response.json())
        assert "Self-service returns" not in returned
        # And the untyped row survives: `type IS NULL` is not `is_epic = true`.
        assert "Legacy item" in returned

    def test_the_token_api_drops_the_childless_epic_too(self, api_key_client, workspace, typed_backlog):
        """Criterion 3: what the UI can ask for, MCP and the CLI have to reach as well.

        Both surfaces call `actionable_work_item_ids`; this is the assertion that keeps the
        second one from being re-derived and drifting.
        """
        Issue.objects.create(
            workspace=workspace,
            project=typed_backlog["project"],
            name="Self-service returns",
            type=typed_backlog["types"]["Epic"],
        )

        response = api_key_client.get(
            f"/api/v1/workspaces/{workspace.slug}/projects/{typed_backlog['project'].id}/work-items/",
            {"leaf_only": "true"},
        )

        assert response.status_code == status.HTTP_200_OK
        returned = names(response.json())
        assert returned == {"Look up by serial", "Write-back returns 503", "Legacy item"}

    def test_epic_does_not_collide_with_the_state_group_shortcut(
        self, session_client, workspace, typed_backlog
    ):
        """`type` still means backlog/active, which is why the type filter is not called that."""
        response = session_client.get(
            list_url(workspace.slug, typed_backlog["project"].id), {"type": "backlog", "epic": "true"}
        )

        assert response.status_code == status.HTTP_200_OK
        # Nothing here has a state, so the state-group predicate excludes everything --
        # the point being that it was applied at all rather than shadowed by `epic`.
        assert names(response.json()) == set()
