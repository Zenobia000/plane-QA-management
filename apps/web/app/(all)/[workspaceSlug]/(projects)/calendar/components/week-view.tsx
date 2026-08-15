/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import { observer } from "mobx-react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useParams } from "react-router";
import { useTranslation } from "@plane/i18n";
import type { TAvailabilityWindow, TMemberSchedule, TOffDay } from "@plane/types";
import { useAvailability } from "@/hooks/store/use-availability";
import { useMember } from "@/hooks/store/use-member";
import type { TBarPosition } from "../helpers";
import { addDays, barPosition, browserZone, clockInZone, dateInZone, startOfDayInZone, weekOf } from "../helpers";
import { CORE_HATCH, FOCUS_RING } from "../ui";
import { SlotFinder } from "./slot-finder";

const HOUR_TICKS = [0, 3, 6, 9, 12, 15, 18, 21];

type RowProps = {
  label: string;
  sublabel?: string;
  entry: Pick<TMemberSchedule, "working" | "core">;
  dayStart: Date;
  emphasis?: boolean;
  /** Why this member has no window today, when they have none. */
  off?: TOffDay;
  /** The viewer's zone, so the spoken label reads in the same clock as the axis. */
  zone: string;
};

/** Keeps each bar tied to the window it came from, so rows key on data rather than index. */
const placed = (windows: TAvailabilityWindow[], dayStart: Date) =>
  windows
    .map((window) => ({ window, position: barPosition(window, dayStart) }))
    .filter((entry): entry is { window: TAvailabilityWindow; position: TBarPosition } => entry.position !== null);

/**
 * What an empty row says, and whether it asks for anything.
 *
 * Only `undeclared` is a call to action, so only `undeclared` gets a prompt. A weekend and a
 * public holiday are facts about the calendar, and approved leave is a fact somebody already
 * filed -- telling any of those three to "set your hours" is the same mistake as calling
 * them undeclared, one step further on.
 */
const OffDayNote = ({ off }: { off: TOffDay }) => {
  const { t } = useTranslation();
  const text =
    off.reason === "holiday" && off.label
      ? t("team_calendar.schedule.off.holiday_named", { name: off.label })
      : t(`team_calendar.schedule.off.${off.reason}`);

  return (
    <span className="absolute inset-0 flex items-center gap-1.5 pl-2 text-11 text-tertiary">
      {text}
      {off.reason === "undeclared" && (
        <a href="/settings/profile/" className="text-accent-primary underline-offset-2 hover:underline">
          {t("team_calendar.schedule.off.set_hours")}
        </a>
      )}
    </span>
  );
};

const ScheduleRow = ({ label, sublabel, entry, dayStart, emphasis, off, zone }: RowProps) => {
  const { t } = useTranslation();
  const working = placed(entry.working, dayStart);
  const core = placed(entry.core, dayStart);

  /**
   * The row, as a sentence.
   *
   * Every bar here is a bare positioned div, so a screen reader reached the end of this
   * card having been told nothing at all -- the one thing the page exists to communicate
   * was the one thing it did not say. `role="img"` collapses the bars into a single
   * labelled graphic rather than announcing each fragment separately.
   */
  const spoken = (() => {
    if (working.length === 0) {
      return off
        ? `${label} — ${off.reason === "holiday" && off.label ? off.label : t(`team_calendar.schedule.off.${off.reason}`)}`
        : label;
    }
    const span = (list: typeof working) =>
      list.map(({ window }) => `${clockInZone(window.start, zone)}–${clockInZone(window.end, zone)}`).join(", ");
    const parts = [t("team_calendar.schedule.legend.working", { hours: span(working) })];
    if (core.length > 0) parts.push(t("team_calendar.schedule.legend.core", { hours: span(core) }));
    return `${label} — ${parts.join(". ")}`;
  })();

  return (
    <div className="flex items-center gap-3 py-1.5">
      <div className="w-40 shrink-0 truncate">
        <div className={`truncate text-13 ${emphasis ? "font-medium text-primary" : "text-secondary"}`}>{label}</div>
        {sublabel && <div className="truncate text-11 text-tertiary">{sublabel}</div>}
      </div>
      <div className="relative h-5 flex-1 rounded bg-surface-2" role="img" aria-label={spoken}>
        {working.length === 0 && off && <OffDayNote off={off} />}
        {working.map(({ window, position }) => (
          <div
            key={`w-${window.start}`}
            className={`absolute inset-y-0 rounded ${emphasis ? "bg-accent-primary" : "bg-accent-subtle"}`}
            style={{ left: `${position.leftPercent}%`, width: `${position.widthPercent}%` }}
          />
        ))}
        {/* Drawn on top and darker: "I am at work" and "you may interrupt me" are two
            different claims, and one colour for both is how a calendar stops being trusted.
            The hatch is the redundant channel -- value alone fails in greyscale and for the
            8% of men who cannot separate these two tints. */}
        {core.map(({ window, position }) => (
          <div
            key={`c-${window.start}`}
            className="absolute inset-y-0 rounded bg-accent-primary"
            style={{ left: `${position.leftPercent}%`, width: `${position.widthPercent}%`, ...CORE_HATCH }}
          />
        ))}
      </div>
    </div>
  );
};

/** Whether an instant falls inside any of a member's windows. */
const covers = (windows: TAvailabilityWindow[], at: number) =>
  windows.some((window) => new Date(window.start).getTime() <= at && at < new Date(window.end).getTime());

/**
 * How the team stands right now, in one line.
 *
 * The chart answers "when does this week overlap"; the question people open it with at 14:30
 * on a Tuesday is "who can I reach in the next hour", and until now they had to derive it by
 * eye from bars against a ruler across timezones. Every hospital ward board and fire-house
 * status board is oriented around the present moment for the same reason.
 *
 * Derived entirely from windows already on screen -- no request, no new state, and it
 * disappears on any day that is not today, where "right now" would be a lie.
 */
const CoverageNow = ({ members, at }: { members: Pick<TMemberSchedule, "working" | "core">[]; at: number }) => {
  const { t } = useTranslation();
  const reachable = members.filter((entry) => covers(entry.working, at)).length;
  const inCore = members.filter((entry) => covers(entry.core, at)).length;

  return (
    <p className="text-12 text-secondary" role="status">
      {t("team_calendar.schedule.coverage.now", { reachable, total: members.length, core: inCore })}
    </p>
  );
};

/**
 * What the two fills mean, stated on the card that uses them.
 *
 * The definitions existed only in the slot finder's result headings, which appear after a
 * search a first-time reader does not know to run. A legend on the thing being read is the
 * cheapest fix for the recognition problem, and it doubles as the key for the hatch.
 */
const Legend = () => {
  const { t } = useTranslation();

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-2 text-11 text-tertiary">
      <span className="flex items-center gap-1.5">
        <span className="h-2.5 w-4 rounded-sm bg-accent-subtle" />
        {t("team_calendar.schedule.legend.working_label")}
      </span>
      <span className="flex items-center gap-1.5">
        <span className="h-2.5 w-4 rounded-sm bg-accent-primary" style={CORE_HATCH} />
        {t("team_calendar.schedule.legend.core_label")}
      </span>
    </div>
  );
};

export const WeekView = observer(function WeekView() {
  const { t } = useTranslation();
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { schedule, scheduleLoading, fetchSchedule, capability } = useAvailability();
  const {
    getUserDetails,
    workspace: { fetchWorkspaceMembers },
  } = useMember();

  const [zone, setZone] = useState(browserZone);
  const [anchor, setAnchor] = useState(() => new Date());
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  // Re-read once a minute so the marker and the coverage line stay true on a tab somebody
  // left open. A minute is the resolution the axis can show; anything finer redraws for
  // nothing.
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);

  const days = useMemo(() => weekOf(anchor, zone), [anchor, zone]);
  const day = selectedDay && days.includes(selectedDay) ? selectedDay : dateInZone(new Date(), zone);
  const activeDay = days.includes(day) ? day : days[0];
  const dayStart = useMemo(() => startOfDayInZone(activeDay, zone), [activeDay, zone]);
  const today = dateInZone(new Date(now), zone);
  const showingToday = activeDay === today;
  // Where "now" sits on a 24-hour axis. Only meaningful on today's column -- drawn on any
  // other day it would be a line claiming something false.
  const nowPercent = ((now - dayStart.getTime()) / (24 * 60 * 60 * 1000)) * 100;

  useEffect(() => {
    if (slug) void fetchWorkspaceMembers(slug);
  }, [fetchWorkspaceMembers, slug]);

  useEffect(() => {
    // One request per week; the day chips only change which slice is drawn.
    if (slug) void fetchSchedule(slug, days[0], days[6]);
  }, [days, fetchSchedule, slug]);

  const members = useMemo(() => schedule?.members ?? [], [schedule]);
  const forDay = useMemo(
    () =>
      members.map((entry) => ({
        ...entry,
        working: entry.working.filter((w) => barPosition(w, dayStart)),
        core: entry.core.filter((w) => barPosition(w, dayStart)),
        // `off` is keyed by the member's own date, and the axis is the viewer's day, so the
        // two only coincide when both are in the same zone. Reading the member's date at the
        // viewer's midday picks whichever of their two overlapping dates covers most of the
        // row -- the same day the bars would have been drawn from.
        off: entry.off?.find(
          (candidate) =>
            candidate.date === dateInZone(new Date(dayStart.getTime() + 12 * 60 * 60 * 1000), entry.timezone)
        ),
      })),
    [members, dayStart]
  );

  return (
    <section className="flex flex-col gap-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setAnchor(new Date(new Date(`${addDays(days[0], -7)}T12:00:00Z`)))}
            className={`rounded p-1 text-secondary hover:bg-surface-2 ${FOCUS_RING}`}
            aria-label={t("team_calendar.schedule.previous_week")}
          >
            <ChevronLeft className="size-4" />
          </button>
          <span className="text-13 text-secondary">
            {days[0]} – {days[6]}
          </span>
          <button
            type="button"
            onClick={() => setAnchor(new Date(new Date(`${addDays(days[0], 7)}T12:00:00Z`)))}
            className={`rounded p-1 text-secondary hover:bg-surface-2 ${FOCUS_RING}`}
            aria-label={t("team_calendar.schedule.next_week")}
          >
            <ChevronRight className="size-4" />
          </button>
          {!showingToday && (
            <button
              type="button"
              onClick={() => {
                setAnchor(new Date());
                setSelectedDay(null);
              }}
              className={`ml-1 rounded px-2 py-1 text-12 text-accent-primary hover:bg-surface-2 ${FOCUS_RING}`}
            >
              {t("team_calendar.schedule.today")}
            </button>
          )}
        </div>
        <label className="flex items-center gap-2 text-13 text-secondary">
          {t("team_calendar.schedule.timezone")}
          <select
            value={zone}
            onChange={(event) => setZone(event.target.value)}
            className="rounded border border-subtle bg-surface-1 px-2 py-1 text-13"
          >
            {Array.from(new Set([browserZone(), "UTC", ...members.map((m) => m.timezone)])).map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </label>
      </header>

      {/* A group, not a `nav`: these buttons pick which day the chart draws, they do not
          navigate anywhere. `aria-current` is what tells a screen reader which one is showing
          -- before this, selection was carried by background colour and nothing else. */}
      <div className="flex flex-wrap gap-1" role="group" aria-label={t("team_calendar.schedule.pick_day")}>
        {days.map((value) => (
          <button
            key={value}
            type="button"
            onClick={() => setSelectedDay(value)}
            aria-current={value === activeDay ? "date" : undefined}
            className={`min-h-6 rounded px-2.5 py-1.5 text-12 ${FOCUS_RING} ${
              value === activeDay ? "bg-accent-primary text-on-color" : "bg-surface-2 text-secondary hover:bg-layer-1"
            }`}
          >
            {value.slice(5)}
          </button>
        ))}
      </div>

      {showingToday && members.length > 0 && <CoverageNow members={forDay} at={now} />}

      <div className="relative rounded-lg border border-subtle p-3">
        {showingToday && nowPercent >= 0 && nowPercent <= 100 && (
          // Built from the same `w-40` gutter and `flex-1` track the rows use, rather than a
          // calc() over the card's padding and gaps. A hand-summed offset is correct exactly
          // until somebody changes the gutter, and then it is wrong silently.
          <div className="pointer-events-none absolute inset-3 flex gap-3" aria-hidden="true">
            <div className="w-40 shrink-0" />
            <div className="relative flex-1">
              <div className="absolute inset-y-0 w-px bg-accent-primary" style={{ left: `${nowPercent}%` }} />
            </div>
          </div>
        )}
        <div className="flex items-center gap-3 pb-1">
          <div className="w-40 shrink-0" />
          <div className="relative h-4 flex-1">
            {HOUR_TICKS.map((hour) => (
              <span
                key={hour}
                className="absolute -translate-x-1/2 text-11 text-tertiary"
                style={{ left: `${(hour / 24) * 100}%` }}
              >
                {String(hour).padStart(2, "0")}
              </span>
            ))}
          </div>
        </div>

        {scheduleLoading && members.length === 0 ? (
          <div
            className="h-24 animate-pulse rounded bg-surface-2 motion-reduce:animate-none"
            role="status"
            aria-busy="true"
            aria-label={t("team_calendar.schedule.loading")}
          />
        ) : (
          forDay.map((entry) => {
            const details = getUserDetails(entry.member_id);
            const hours = entry.working[0];
            return (
              <ScheduleRow
                key={entry.member_id}
                label={details?.display_name || details?.email || entry.member_id}
                sublabel={
                  hours
                    ? `${entry.timezone} · ${clockInZone(hours.start, zone)}–${clockInZone(hours.end, zone)}`
                    : entry.timezone
                }
                entry={entry}
                dayStart={dayStart}
                off={entry.off}
                zone={zone}
              />
            );
          })
        )}
        <Legend />
      </div>

      {capability?.capabilities.overlap && <SlotFinder days={days} zone={zone} members={members} />}
    </section>
  );
});
