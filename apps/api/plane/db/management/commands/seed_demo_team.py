# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Give a workspace a team, so the availability surfaces have somebody to coordinate.

`seed_testing_demo` adds exactly one project member -- the owner. Every calendar surface is
about coordinating *several* people, so with one member the wallchart draws one row, the
slot finder intersects one schedule with itself, the allocation matrix has one cell and the
approval queue can never hold anything, because a request is only ever waiting on somebody
who is not the person who filed it. Nothing errors. The pages simply cannot demonstrate
what they were built for.

This command is separate from `seed_testing_demo` rather than folded into it, because
everything here belongs to the **workspace**, not the project: profiles, leave types,
leaves and events all outlive `seed_testing_demo --force`, which deletes a project. Folded
in, a second run would leave the old rows alive and then collide with them on the unique
constraints. Separate, each command owns rows it can find again -- which is also why every
write here is keyed on something stable and reruns cleanly without `--force`.

**The members are fabricated and cannot log in.** They are created with unusable passwords
on the reserved `.invalid` domain (RFC 2606), which no mail server will ever route. That
matters more than it looks: leave decisions send email, so a fake address on a real domain
would put bounces in somebody's inbox the first time this data was used. Decisions here are
made through `decide_leave` without an `origin`, which is the documented way to skip the
notification, so seeding sends nothing either way.
"""

from datetime import date, time, timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from plane.availability import (
    create_leave,
    create_team_event,
    decide_leave,
    set_allocation,
    upsert_work_profile,
)
from plane.db.models import (
    DayPart,
    EventAudience,
    LeaveType,
    MemberLeave,
    Project,
    ProjectMember,
    TeamEvent,
    TeamEventAttendee,
    User,
    WorkCalendar,
    Workspace,
    WorkspaceMember,
)
from plane.db.models.project import ROLE

# `.invalid` is reserved by RFC 2606 precisely so that addresses like these cannot resolve.
EMAIL_DOMAIN = "demo.invalid"

# Two members share Taipei and one sits in New York, because a slot finder that only ever
# sees one zone is arithmetic nobody needed a tool for. The part-timer is here for the same
# reason in the other axis: capacity is not headcount, and a matrix where everyone is 8
# hours cannot show the difference.
#
# `approver` is the one field here that is not about realism. These people cannot sign in,
# so a request routed to one of them sits in a queue no human can open -- which is the
# empty approval screen this command exists to fix, reintroduced by the seed itself. The
# member who files the pending request is pointed at `owner`, the real account running
# this, so the queue has something in it for somebody who can actually act.
MEMBERS = (
    {
        "key": "mengchieh",
        "name": "林孟潔",
        "region": "Taiwan",
        "timezone": "Asia/Taipei",
        "work": (time(9, 30), time(18, 30)),
        "core": (time(10, 0), time(16, 0)),
        "hours": 8,
        "approver": None,
        "allocation": 60,
    },
    {
        "key": "yosuke",
        "name": "佐藤陽介",
        "region": "Japan",
        "timezone": "Asia/Tokyo",
        "work": (time(9, 0), time(18, 0)),
        "core": (time(10, 0), time(16, 0)),
        "hours": 8,
        "approver": "lead",
        "allocation": 100,
    },
    {
        "key": "dana",
        "name": "Dana Whitfield",
        "region": "United States",
        "timezone": "America/New_York",
        "work": (time(9, 0), time(17, 30)),
        "core": None,
        "hours": 8,
        "approver": "owner",
        "allocation": 80,
    },
    {
        # Four hours a day. The wallchart and the capacity numbers should disagree with a
        # headcount, and without somebody like this they never do.
        "key": "yenting",
        "name": "陳彥廷",
        "region": "Taiwan",
        "timezone": "Asia/Taipei",
        "work": (time(9, 0), time(13, 0)),
        "core": None,
        "hours": 4,
        "approver": "lead",
        "allocation": 40,
    },
)

# (name, colour, consumes capacity, requires approval)
#
# The third one is the point of the column: working remotely is an absence from the office
# and not an absence from the work, so it must not come out of capacity. A seed with only
# capacity-consuming types would let that distinction rot untested.
LEAVE_TYPES = (
    ("特休", "#0891B2", True, True),
    ("病假", "#DC2626", True, True),
    ("遠端工作", "#6B7280", False, False),
)

# The events this command owns, listed here because they are also what `--force` matches
# on. A team event has no natural key, so the title is the only thing that lets a rerun
# find its own rows instead of adding another copy beside them -- and matching on title is
# also what keeps `--force` from deleting an event a person put on the board by hand.
EVENT_TITLES = (
    "全隊 offsite:下季範圍對齊",
    "v2.4 上線日",
    "無障礙設計工作坊",
)


class Command(BaseCommand):
    help = "Seed a fabricated team with work profiles, leave, events and allocations."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", required=True, help="Workspace slug.")
        parser.add_argument(
            "--project",
            default="DEMO",
            help="Project identifier the team is allocated to. Defaults to DEMO.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Replace this team's leave and events before reseeding them.",
        )

    def handle(self, *args, **options):
        try:
            workspace = Workspace.objects.get(slug=options["workspace"])
        except Workspace.DoesNotExist as error:
            raise CommandError(f"No workspace with slug '{options['workspace']}'.") from error

        project = Project.objects.filter(workspace=workspace, identifier=options["project"]).first()
        if project is None:
            raise CommandError(
                f"No project '{options['project']}' in {workspace.slug}. "
                "Run seed_testing_demo first, or pass --project."
            )

        owner = workspace.owner
        if owner is None:
            raise CommandError(f"{workspace.slug} has no owner to approve leave as.")

        # Calendars first: a work profile points at one, and the region names come from the
        # command that already knows the holidays. Reused rather than restated -- a second
        # copy of a public-holiday table is a second thing to be wrong.
        call_command(
            "seed_work_calendars",
            workspace=workspace.slug,
            year=timezone.now().year,
            default="Taiwan",
            verbosity=0,
        )
        calendars = {calendar.name: calendar for calendar in WorkCalendar.objects.filter(workspace=workspace)}

        with transaction.atomic():
            members = {spec["key"]: self._member(workspace, project, spec) for spec in MEMBERS}
            # The lead is whoever nobody reports to for leave; everything else routes to
            # them or to the real owner.
            lead = next(members[spec["key"]] for spec in MEMBERS if spec["approver"] is None)
            routes = {"lead": lead, "owner": owner, None: None}

            for spec in MEMBERS:
                member = members[spec["key"]]
                core_start, core_end = spec["core"] or (None, None)
                upsert_work_profile(
                    workspace=workspace,
                    member=member,
                    work_calendar=calendars.get(spec["region"]),
                    timezone=spec["timezone"],
                    work_start_time=spec["work"][0],
                    work_end_time=spec["work"][1],
                    core_hours_start=core_start,
                    core_hours_end=core_end,
                    hours_per_day=spec["hours"],
                    # Unset for the lead, whose own requests fall through to any workspace
                    # admin -- the case `pending_for` has to handle separately, and which a
                    # seed where everyone has a named approver would never exercise.
                    approver=routes[spec["approver"]],
                )
                set_allocation(
                    workspace=workspace,
                    member=member,
                    project=project,
                    percent=spec["allocation"],
                )

            leave_types = self._leave_types(workspace)
            if options["force"]:
                MemberLeave.objects.filter(workspace=workspace, member__in=members.values()).delete()
                TeamEvent.objects.filter(workspace=workspace, title__in=EVENT_TITLES).delete()

            leaves = self._leaves(workspace, members, leave_types, lead, owner)
            events = self._events(workspace, project, members)

        self._report(workspace, project, members, leave_types, leaves, events)

    def _member(self, workspace, project, spec):
        """One fabricated person, in the workspace and on the project.

        Keyed on the email so a rerun adopts the row it made last time instead of failing
        on `username`, which is unique.
        """
        email = f"{spec['key']}@{EMAIL_DOMAIN}"
        member = User.objects.filter(email=email).first()
        if member is None:
            member = User.objects.create(
                email=email,
                username=email,
                display_name=spec["name"],
                first_name=spec["name"],
                is_active=True,
                # Fabricated people do not get a way in. An unusable password cannot be
                # matched by any input, so these accounts exist to be scheduled around and
                # nothing else.
                is_password_autoset=True,
            )
            member.set_unusable_password()
            member.save()

        WorkspaceMember.objects.get_or_create(
            workspace=workspace,
            member=member,
            defaults={"role": ROLE.MEMBER.value, "created_by": workspace.owner},
        )
        ProjectMember.objects.get_or_create(
            workspace=workspace,
            project=project,
            member=member,
            defaults={"role": ROLE.MEMBER.value, "created_by": workspace.owner},
        )
        return member

    def _leave_types(self, workspace):
        types = {}
        for index, (name, colour, consumes, approval) in enumerate(LEAVE_TYPES):
            leave_type, _ = LeaveType.objects.get_or_create(
                workspace=workspace,
                name=name,
                defaults={
                    "colour": colour,
                    "consumes_capacity": consumes,
                    "requires_approval": approval,
                    "sort_order": (index + 1) * 1000,
                },
            )
            types[name] = leave_type
        return types

    def _leave_once(self, *, workspace, member, start_date, **kwargs):
        """`create_leave`, unless this member already has one starting that day.

        Returns the leave and whether this call made it, because the caller decides only
        the ones it created -- `decide_leave` refuses anything already decided, so
        re-deciding an adopted row would turn a rerun into a crash.
        """
        existing = MemberLeave.objects.filter(workspace=workspace, member=member, start_date=start_date).first()
        if existing:
            return existing, False
        return (
            create_leave(workspace=workspace, member=member, start_date=start_date, **kwargs),
            True,
        )

    def _leaves(self, workspace, members, leave_types, lead, owner):
        """Four requests, deliberately not all in the same state.

        A queue where everything is approved is a log, and one where everything is pending
        is an inbox nobody has opened. Both halves of the decision have to be present, and
        so does something still waiting -- the approval queue is the surface with nothing
        to draw otherwise.

        The one that stays pending is filed by the member whose approver is `owner`. Routed
        to the lead instead it would be correct data and an empty screen, since the lead is
        fabricated and nobody can sign in as them.

        Each request is keyed on member and start date, so a rerun adopts its own rows. A
        leave has no natural key either, and without this the board grows another four
        absences every time somebody runs the command to check what it does.
        """
        monday = self._next_monday()
        created = []

        # Approved, and long enough to cross a weekend the wallchart has to skip.
        annual, annual_is_new = self._leave_once(
            workspace=workspace,
            member=members["yosuke"],
            leave_type=leave_types["特休"],
            start_date=monday + timedelta(days=3),
            end_date=monday + timedelta(days=8),
            reason="家族旅行,機票已開。",
        )
        if annual_is_new:
            decide_leave(leave_id=annual.id, actor=lead, approve=True, note="人力夠,准。")
        created.append(annual)

        # Still waiting, so the approval queue holds something. Filed by the member whose
        # approver is the lead, which is the path the queue is built around.
        pending, _ = self._leave_once(
            workspace=workspace,
            member=members["dana"],
            leave_type=leave_types["特休"],
            start_date=monday + timedelta(days=15),
            end_date=monday + timedelta(days=17),
            reason="Family wedding out of state.",
        )
        created.append(pending)

        # Half a day, which is the finest granularity the model allows and the one most
        # likely to be rounded wrong by anything computing capacity.
        sick, sick_is_new = self._leave_once(
            workspace=workspace,
            member=members["yenting"],
            leave_type=leave_types["病假"],
            start_date=monday + timedelta(days=1),
            end_date=monday + timedelta(days=1),
            start_day_part=DayPart.MORNING,
            end_day_part=DayPart.MORNING,
            reason="回診,下午回來。",
        )
        if sick_is_new:
            decide_leave(leave_id=sick.id, actor=lead, approve=True)
        created.append(sick)

        # Does not consume capacity: present, just not in the office. If a capacity number
        # drops because of this row, something is reading the absence and not its type.
        remote, remote_is_new = self._leave_once(
            workspace=workspace,
            member=members["mengchieh"],
            leave_type=leave_types["遠端工作"],
            start_date=monday + timedelta(days=2),
            end_date=monday + timedelta(days=2),
            reason="在家等維修師傅。",
        )
        # Its type does not require approval, so it arrives decided. Approving it through
        # the owner rather than the lead is deliberate -- the lead's own requests fall to a
        # workspace admin, and that path needs to have been walked at least once.
        if remote_is_new and remote.status == "pending":
            decide_leave(leave_id=remote.id, actor=owner, approve=True)
        created.append(remote)

        return created

    def _events(self, workspace, project, members):
        """Three events, two of which differ only in whether they take the team away.

        `consumes_capacity` is the whole reason this table is not a calendar of dates: an
        offsite removes a day from the plan and a release date does not, and a demo where
        every event consumes capacity leaves that column looking like decoration.

        Adopted **one title at a time**, because the three do not survive together. Only the
        release date carries a project, so `seed_testing_demo --force` cascades that one row
        away and leaves the other two standing. An all-or-nothing check reads two of three
        as "nothing seeded", rebuilds the set, and ends up with the survivors twice -- which
        is exactly what a reseed of the demo project produced.
        """
        monday = self._next_monday()

        specs = (
            {
                "title": EVENT_TITLES[0],
                "description": "兩天,全員參加,不排交付工作。",
                "start_date": monday + timedelta(days=21),
                "end_date": monday + timedelta(days=22),
                "colour": "#7C3AED",
                "consumes_capacity": True,
                "audience": EventAudience.ALL_MEMBERS,
            },
            {
                # The only one tied to a project, which is why it is also the only one a
                # project reseed takes with it.
                "title": EVENT_TITLES[1],
                "project": project,
                "description": "沒有人因此請假,但每個人都需要知道。",
                "start_date": monday + timedelta(days=11),
                "end_date": monday + timedelta(days=11),
                "colour": "#EA580C",
                "consumes_capacity": False,
                "audience": EventAudience.ALL_MEMBERS,
            },
            {
                "title": EVENT_TITLES[2],
                "description": "只有前端兩位參加,其餘照常。",
                "start_date": monday + timedelta(days=4),
                "end_date": monday + timedelta(days=4),
                "colour": "#2563EB",
                "consumes_capacity": True,
                "audience": EventAudience.SELECTED_MEMBERS,
            },
        )

        existing = {
            event.title: event for event in TeamEvent.objects.filter(workspace=workspace, title__in=EVENT_TITLES)
        }
        events = [existing.get(spec["title"]) or create_team_event(workspace=workspace, **spec) for spec in specs]

        training = events[2]
        for key in ("mengchieh", "yenting"):
            TeamEventAttendee.objects.get_or_create(event=training, workspace=workspace, member=members[key])

        return events

    def _next_monday(self):
        """Anchor everything to a weekday ahead of today.

        Dates relative to the run rather than fixed, so a demo seeded in March is not full
        of leave that ended last year -- the wallchart opens on the current week and would
        show nothing at all.
        """
        today = date.today()
        return today + timedelta(days=(7 - today.weekday()) % 7 or 7)

    def _report(self, workspace, project, members, leave_types, leaves, events):
        write = self.stdout.write
        write("")
        write(f"  Team seeded into {workspace.slug}, allocated to {project.identifier}")
        write(f"    members      {len(members)} fabricated, on {EMAIL_DOMAIN} and unable to sign in")
        write("                 3 zones, one of them part time at 4 hours a day")
        write(f"    leave types  {len(leave_types)}, one of which does not consume capacity")
        write(f"    leave        {len(leaves)} requests: approved, pending, half day, and a remote day")
        write(f"    events       {len(events)}: an offsite that costs capacity, a release date that does not")
        write("")
        write("  What each surface can now show:")
        write("    wallchart    several rows, a half day, and a weekend the leave crosses")
        write("    slot finder  a real intersection -- Taipei and New York overlap narrowly")
        write("    approvals    one request still waiting, addressed to the workspace owner")
        write("    allocation   60 / 100 / 80 / 40, so the matrix is not a column of 100s")
        write("")
        write(f"    calendar     /{workspace.slug}/calendar")
        write("")
