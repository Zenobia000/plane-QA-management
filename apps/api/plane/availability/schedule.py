# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Reachable windows, and when several people's windows coincide.

Everything here works in absolute UTC intervals rather than in local dates, because that is
the only representation in which Taipei's Tuesday morning and Berlin's Monday evening can
be compared at all. Local dates are used once, to decide which days a person works, and
converted immediately.

Nothing in this module reads observed activity. A window is what somebody declared, and a
person who forgets to record a day off will look reachable -- accepted in ADR 0008 as the
cost of not building surveillance.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pytz

from plane.db.models import CalendarDayKind, MemberWorkProfile, WorkspaceMember

from .absence import Halves, member_occupancy

from .calendars import (
    calendar_overrides,
    default_calendar,
    resolve_calendar,
    resolve_timezone,
    working_days,
)

# Guards the loop that walks a date range. A year of days is already far past what any
# scheduling question needs, and the endpoint rejects wider ranges rather than paging.
MAX_RANGE_DAYS = 366


@dataclass(frozen=True)
class Window:
    """One reachable stretch, in UTC."""

    start: datetime
    end: datetime

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


@dataclass(frozen=True)
class OffDay:
    """A date with no working window, and why.

    `label` is populated only for `holiday`, where the calendar row already carries a name.
    The other reasons have nothing to name -- a Saturday is not called anything -- and an
    empty string is the honest answer rather than a repeated echo of the reason.
    """

    date: date
    reason: str  # non_working_day | holiday | away | undeclared
    label: str = ""


@dataclass
class MemberSchedule:
    member_id: str
    timezone: str
    calendar_id: str | None
    hours_per_day: float
    working: list[Window]
    core: list[Window]
    # Every date in the requested range that has no window in `working`, with the reason.
    # See `_off_days`: the client should never have to infer why a row is empty.
    off: list[OffDay]


def _localise(tz, day, clock) -> datetime:
    """A local wall-clock time on a local date, as an absolute instant.

    `localize` rather than `replace(tzinfo=...)`: the offset depends on the date, so a fixed
    tzinfo silently shifts every window on the far side of a daylight-saving change.
    """
    return tz.localize(datetime.combine(day, clock)).astimezone(pytz.UTC)


def _halve(start_clock, end_clock):
    """The midpoint of a working day, which is where a half-day absence cuts it."""
    span = (
        datetime.combine(date.min, end_clock) - datetime.combine(date.min, start_clock)
    ) / 2
    return (datetime.combine(date.min, start_clock) + span).time()


def _remaining(taken: Halves, start_clock, end_clock):
    """The part of a working day left after an absence, as (start, end) or None."""
    if taken.morning and taken.afternoon:
        return None
    midpoint = _halve(start_clock, end_clock)
    if taken.morning:
        return (midpoint, end_clock)
    if taken.afternoon:
        return (start_clock, midpoint)
    return (start_clock, end_clock)


def _off_days(*, start, end, scheduled, overrides, away, declared, work_start, work_end):
    """Why each date in range carries no working window.

    Every empty date gets a reason, which is the point. The week view used to print "No
    hours declared" whenever the working list was empty, and the list is emptied for four
    unrelated causes -- the weekday is not a working one, the calendar calls it a holiday,
    approved leave consumed the whole day, or the member genuinely never declared. Three of
    those four are not the member's omission, and on a Saturday the message libelled the
    entire workspace at once.

    Total by construction: a date is either in `working`, or it is here with a reason. That
    leaves the client nothing to infer and no fifth case to get wrong.

    Absence is reported as `away` without naming the leave type. `member_occupancy` unions
    leave and team-event halves into one bucket, so on a day claimed by both there is no
    single correct name to print, and a guess on a screen people plan around is worse than a
    plain word. The wallchart carries that detail already.
    """
    reasons: list[OffDay] = []
    current = start
    while current <= end:
        if not declared:
            reasons.append(OffDay(date=current, reason="undeclared"))
        elif current not in scheduled:
            override = overrides.get(current)
            if override is not None and override.kind == CalendarDayKind.HOLIDAY:
                reasons.append(OffDay(date=current, reason="holiday", label=override.name))
            else:
                reasons.append(OffDay(date=current, reason="non_working_day"))
        elif _remaining(away.get(current, Halves()), work_start, work_end) is None:
            reasons.append(OffDay(date=current, reason="away"))
        current += timedelta(days=1)
    return reasons


def member_schedule(
    *, profile, user, workspace_id, start, end, default_cal=None, overrides_cache=None, occupancy=None
):
    """One member's working and core windows across a date range.

    `occupancy` removes the halves the member is away for. Absence reaches the week view
    and the slot finder through this one place, so a person on leave cannot be reachable on
    one screen and away on another.
    """
    calendar = resolve_calendar(profile, workspace_id, default=default_cal)
    tzname = resolve_timezone(profile, calendar, user)
    tz = pytz.timezone(tzname)

    cache_key = calendar.id if calendar is not None else None
    if overrides_cache is None:
        overrides = calendar_overrides(calendar, start, end)
    else:
        if cache_key not in overrides_cache:
            overrides_cache[cache_key] = calendar_overrides(calendar, start, end)
        overrides = overrides_cache[cache_key]

    work_start = profile.work_start_time if profile else None
    work_end = profile.work_end_time if profile else None
    core_start = profile.core_hours_start if profile else None
    core_end = profile.core_hours_end if profile else None

    # Without a profile there is nothing declared, so there is nothing to draw. Returning
    # empty is honest; inventing 09:00-18:00 would put a claim on screen that the person
    # never made and that others would then plan around.
    away = (occupancy or {}).get(str(profile.member_id) if profile else str(getattr(user, "id", "")), {})

    working: list[Window] = []
    core: list[Window] = []
    scheduled = set(working_days(calendar, start, end, overrides))

    if work_start and work_end:
        for day in sorted(scheduled):
            remaining = _remaining(away.get(day, Halves()), work_start, work_end)
            if remaining is None:
                continue
            day_start, day_end = remaining
            working.append(Window(_localise(tz, day, day_start), _localise(tz, day, day_end)))
            if core_start and core_end:
                # Core hours are clipped to what is left of the day, so a morning off does
                # not leave a core window standing in a half nobody is present for.
                clipped_start = max(core_start, day_start)
                clipped_end = min(core_end, day_end)
                if clipped_start < clipped_end:
                    core.append(Window(_localise(tz, day, clipped_start), _localise(tz, day, clipped_end)))

    return MemberSchedule(
        member_id=str(profile.member_id) if profile else str(user.id),
        timezone=tzname,
        calendar_id=str(calendar.id) if calendar else None,
        hours_per_day=float(profile.hours_per_day) if profile else 0.0,
        working=working,
        core=core,
        off=_off_days(
            start=start,
            end=end,
            scheduled=scheduled,
            overrides=overrides,
            away=away,
            declared=bool(work_start and work_end),
            work_start=work_start,
            work_end=work_end,
        ),
    )


def workspace_schedule(*, workspace, start, end, member_ids=None, include_absence=True):
    """Every active member's windows, in one pass.

    One query for the roster, one for the profiles and one per distinct calendar, rather
    than a handful per person.
    """
    members = WorkspaceMember.objects.filter(workspace=workspace, is_active=True).select_related("member")
    if member_ids:
        members = members.filter(member_id__in=member_ids)

    profiles = {
        profile.member_id: profile
        for profile in MemberWorkProfile.objects.filter(
            workspace=workspace, member_id__in=[m.member_id for m in members]
        ).select_related("work_calendar")
    }

    default_cal = default_calendar(workspace.id)
    overrides_cache: dict = {}
    occupancy = (
        member_occupancy(workspace=workspace, start=start, end=end, member_ids=member_ids, capacity_only=True)
        if include_absence
        else {}
    )

    return [
        member_schedule(
            profile=profiles.get(membership.member_id),
            user=membership.member,
            workspace_id=workspace.id,
            start=start,
            end=end,
            default_cal=default_cal,
            overrides_cache=overrides_cache,
            occupancy=occupancy,
        )
        for membership in members
    ]


def intersect(left: list[Window], right: list[Window]) -> list[Window]:
    """Overlap of two sorted, non-overlapping window lists."""
    out: list[Window] = []
    i = j = 0
    while i < len(left) and j < len(right):
        low = max(left[i].start, right[j].start)
        high = min(left[i].end, right[j].end)
        if low < high:
            out.append(Window(low, high))
        # Advance whichever ends first; the other may still meet the next one.
        if left[i].end < right[j].end:
            i += 1
        else:
            j += 1
    return out


def common_windows(schedules: list[MemberSchedule], *, minimum_minutes: int = 30, prefer_core: bool = True):
    """When everybody is reachable at once.

    Returns core-hour overlap separately from working-hour overlap instead of merging them.
    They answer different questions -- "when may I interrupt everyone" versus "when is
    everyone technically at work" -- and a single list would quietly promote the second into
    the first, which is how a calendar stops being trusted.

    A member who declares no core window contributes their working window to the core
    calculation: they have not asked to be protected, so they are not the constraint.
    """
    if not schedules:
        return {"core": [], "working": []}

    def fold(pick):
        result = pick(schedules[0])
        for schedule in schedules[1:]:
            if not result:
                break
            result = intersect(result, pick(schedule))
        return [window for window in result if window.minutes >= minimum_minutes]

    working = fold(lambda s: s.working)
    core = fold(lambda s: s.core or s.working) if prefer_core else []
    return {"core": core, "working": working}


def validate_range(start, end):
    """Both ends present, ordered, and not absurdly wide."""
    if start is None or end is None:
        raise ValueError("Both 'from' and 'to' dates are required.")
    if start > end:
        raise ValueError("'from' must not be after 'to'.")
    if (end - start) > timedelta(days=MAX_RANGE_DAYS):
        raise ValueError(f"Range must not exceed {MAX_RANGE_DAYS} days.")
