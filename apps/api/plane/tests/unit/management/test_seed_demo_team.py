# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""What `seed_demo_team` has to leave behind for the availability surfaces to say anything.

These are assertions about a demo fixture, so most of them are about *variety* rather than
values: one timezone, one leave status or one allocation percentage would seed a workspace
where every calendar page renders and none of them demonstrates anything.

Two are not about variety, and both come from getting it wrong first:

- the pending request has to be visible to somebody who can sign in. Routed to the
  fabricated lead it was correct data behind an approval screen that stayed empty, which is
  the exact complaint this command exists to answer.
- rerunning must not duplicate. Leaves and events carry no natural key, so the first draft
  added four absences and three events on every run.
"""

from io import StringIO

import pytest
from django.core.management import call_command

from plane.availability import pending_for
from plane.db.models import (
    LeaveType,
    MemberLeave,
    MemberProjectAllocation,
    MemberWorkProfile,
    Project,
    TeamEvent,
    TeamEventAttendee,
    User,
    WorkspaceMember,
)

EMAIL_DOMAIN = "demo.invalid"


@pytest.fixture
def team(workspace):
    call_command("seed_testing_demo", workspace=workspace.slug, identifier="DEMO", stdout=StringIO())
    call_command("seed_demo_team", workspace=workspace.slug, project="DEMO", stdout=StringIO())
    return Project.objects.get(workspace=workspace, identifier="DEMO")


def _fabricated(workspace):
    return User.objects.filter(email__endswith=f"@{EMAIL_DOMAIN}", member_workspace__workspace=workspace).distinct()


@pytest.mark.unit
@pytest.mark.django_db
class TestSeededTeam:
    def test_the_workspace_gains_people_to_coordinate(self, team, workspace):
        """One member is the state every calendar surface degenerates to."""
        assert WorkspaceMember.objects.filter(workspace=workspace).count() > 1
        assert _fabricated(workspace).count() == 4

    def test_the_fabricated_members_cannot_sign_in(self, team, workspace):
        """They exist to be scheduled around. A usable password would be an account."""
        for member in _fabricated(workspace):
            assert not member.has_usable_password()
            assert member.email.endswith(f"@{EMAIL_DOMAIN}")

    def test_the_team_spans_more_than_one_timezone(self, team, workspace):
        """A slot finder over one zone is arithmetic nobody needed a tool for."""
        zones = set(MemberWorkProfile.objects.filter(workspace=workspace).values_list("timezone", flat=True))

        assert len(zones) >= 3

    def test_somebody_works_a_shorter_day(self, team, workspace):
        """Capacity is not headcount, and an all-8-hour team cannot show the difference."""
        hours = set(MemberWorkProfile.objects.filter(workspace=workspace).values_list("hours_per_day", flat=True))

        assert len(hours) > 1

    def test_one_leave_type_does_not_consume_capacity(self, team, workspace):
        """Working remotely is an absence from the office, not from the work."""
        types = LeaveType.objects.filter(workspace=workspace)

        assert types.filter(consumes_capacity=False).exists()
        assert types.filter(consumes_capacity=True).exists()

    def test_leave_shows_both_halves_of_the_decision(self, team, workspace):
        """All approved is a log; all pending is an inbox nobody opened."""
        statuses = set(MemberLeave.objects.filter(workspace=workspace).values_list("status", flat=True))

        assert {"approved", "pending"} <= statuses

    def test_a_half_day_absence_exists(self, team, workspace):
        """The finest granularity the model allows, and the one capacity maths rounds wrong."""
        assert MemberLeave.objects.filter(workspace=workspace).exclude(start_day_part="full").exists()

    def test_the_pending_request_reaches_somebody_who_can_sign_in(self, team, workspace):
        """The regression this command was written to avoid, reintroduced by its own data.

        `pending_for` routes a request to its member's named approver, and drops it from an
        admin's queue as soon as that approver is a live account. Point the only pending
        request at the fabricated lead and every assertion above still passes while the
        approval screen a human opens stays exactly as empty as before the seed ran.
        """
        assert pending_for(workspace=workspace, actor=workspace.owner).count() >= 1

    def test_an_approver_is_left_unset_for_somebody(self, team, workspace):
        """`pending_for` has a separate branch for it, which needs walking at least once."""
        profiles = MemberWorkProfile.objects.filter(workspace=workspace)

        assert profiles.filter(approver__isnull=True).exists()
        assert profiles.filter(approver__isnull=False).exists()

    def test_events_differ_in_whether_they_cost_the_team_anything(self, team, workspace):
        """An offsite removes a day from the plan; a release date does not."""
        events = TeamEvent.objects.filter(workspace=workspace)

        assert events.filter(consumes_capacity=True).exists()
        assert events.filter(consumes_capacity=False).exists()

    def test_an_event_is_narrowed_to_named_attendees(self, team, workspace):
        """Audience is declared, so a seed that never sets it leaves the column untested."""
        selected = TeamEvent.objects.filter(workspace=workspace, audience="selected_members")

        assert selected.exists()
        assert TeamEventAttendee.objects.filter(event__in=selected).count() >= 2

    def test_allocations_are_not_all_the_same_number(self, team, workspace):
        """A matrix of identical percentages is a member list with extra steps."""
        percents = set(
            MemberProjectAllocation.objects.filter(workspace=workspace).values_list("allocation_percent", flat=True)
        )

        assert len(percents) > 1

    def test_running_it_again_changes_nothing(self, team, workspace):
        """Leaves and events have no natural key, so this is the failure mode by default.

        Reruns are how anybody finds out what a seed does. One that doubles the board every
        time punishes exactly that, and the damage is invisible until somebody counts.
        """

        def counts():
            return (
                MemberLeave.objects.filter(workspace=workspace).count(),
                TeamEvent.objects.filter(workspace=workspace).count(),
                MemberWorkProfile.objects.filter(workspace=workspace).count(),
                MemberProjectAllocation.objects.filter(workspace=workspace).count(),
                LeaveType.objects.filter(workspace=workspace).count(),
                _fabricated(workspace).count(),
            )

        before = counts()
        call_command("seed_demo_team", workspace=workspace.slug, project="DEMO", stdout=StringIO())

        assert counts() == before

    def test_rerunning_after_a_project_reseed_does_not_duplicate_the_survivors(self, team, workspace):
        """The three events do not survive `seed_testing_demo --force` together.

        Only the release date carries a project, so that row cascades away with the project
        and the other two stand. Adopting all-or-nothing reads two of three as nothing
        seeded and rebuilds the set, leaving the survivors twice -- which is what a real
        reseed produced: five events where the command reports three.
        """
        TeamEvent.objects.filter(workspace=workspace, project__isnull=False).delete()
        assert TeamEvent.objects.filter(workspace=workspace).count() == 2

        call_command("seed_demo_team", workspace=workspace.slug, project="DEMO", stdout=StringIO())

        events = TeamEvent.objects.filter(workspace=workspace)
        assert events.count() == 3
        assert events.values("title").distinct().count() == 3
