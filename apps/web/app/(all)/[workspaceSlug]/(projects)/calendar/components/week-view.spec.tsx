import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { TAvailabilityCapabilities, TMemberSchedule, TOffDay } from "@plane/types";

const { useAvailabilityMock, useMemberMock } = vi.hoisted(() => ({
  useAvailabilityMock: vi.fn(),
  useMemberMock: vi.fn(),
}));

vi.mock("@/hooks/store/use-availability", () => ({ useAvailability: useAvailabilityMock }));
vi.mock("@/hooks/store/use-member", () => ({ useMember: useMemberMock }));

import { browserZone, dateInZone, startOfDayInZone } from "../helpers";
import { WeekView } from "./week-view";

const capability = (overlap: boolean): TAvailabilityCapabilities => ({
  enabled: true,
  stage: "reachable-hours",
  capabilities: { schedule: true, overlap, leave: false, allocation: false, capacity: false },
});

/**
 * The view always opens on today in the viewer's own zone, so fixtures are built from that
 * column rather than pinned to a date. A hardcoded 2026-08-03 lines up only during the week
 * that contains it and silently draws nothing for the other fifty-one -- which is why the
 * core-hours assertion below counts positioned elements instead of naming a time.
 */
const HOUR_MS = 60 * 60 * 1000;
const viewerDayStart = () => {
  const zone = browserZone();
  return startOfDayInZone(dateInZone(new Date(), zone), zone);
};

/** An absolute instant `hours` into the column currently on screen. */
const inRenderedDay = (hours: number) => new Date(viewerDayStart().getTime() + hours * HOUR_MS).toISOString();

const taipei: TMemberSchedule = {
  member_id: "ana",
  timezone: "Asia/Taipei",
  calendar_id: "cal-tw",
  hours_per_day: 8,
  working: [{ start: inRenderedDay(1), end: inRenderedDay(10), minutes: 540 }],
  core: [{ start: inRenderedDay(6), end: inRenderedDay(9), minutes: 180 }],
  off: [],
};

/**
 * The member-local date the rendered column maps to.
 *
 * `off` is keyed by the member's own date and the axis is the viewer's, so for a member in
 * another zone the two are frequently different dates -- reading the member's date at the
 * viewer's midday is how the view picks the row, and a fixture that ignored that would only
 * pass in a single timezone.
 */
const offToday = (zone: string, reason: TOffDay["reason"], label = ""): TOffDay[] => [
  { date: dateInZone(new Date(viewerDayStart().getTime() + 12 * HOUR_MS), zone), reason, label },
];

const undeclared: TMemberSchedule = {
  member_id: "bob",
  timezone: "Europe/Berlin",
  calendar_id: null,
  hours_per_day: 0,
  working: [],
  core: [],
  off: offToday("Europe/Berlin", "undeclared"),
};

const render = (members: TMemberSchedule[], overlap = false) => {
  useAvailabilityMock.mockReturnValue({
    schedule: { from: "2026-08-03", to: "2026-08-09", members },
    scheduleLoading: false,
    fetchSchedule: vi.fn(),
    capability: capability(overlap),
    overlap: null,
    findOverlap: vi.fn(),
    clearOverlap: vi.fn(),
  });
  useMemberMock.mockReturnValue({
    getUserDetails: (id: string) => ({ display_name: id === "ana" ? "Ana" : "Bob", email: `${id}@plane.so` }),
    workspace: { fetchWorkspaceMembers: vi.fn() },
  });

  return renderToStaticMarkup(
    <MemoryRouter initialEntries={["/acme/calendar/schedule"]}>
      <Routes>
        <Route path=":workspaceSlug/calendar/schedule" element={<WeekView />} />
      </Routes>
    </MemoryRouter>
  );
};

describe("WeekView", () => {
  it("names every member, including one who has declared nothing", () => {
    const markup = render([taipei, undeclared]);

    expect(markup).toContain("Ana");
    // Greyed out rather than dropped: seeing that Bob has said nothing is the useful part.
    expect(markup).toContain("Bob");
  });

  it("says so when a member has declared no hours", () => {
    const markup = render([undeclared]);

    expect(markup).toContain("team_calendar.schedule.off.undeclared");
  });

  describe("an empty row says why it is empty", () => {
    // The regression: every empty row read "No hours declared", but the server empties
    // `working` for four reasons and only one of them is the member's omission. On a
    // Saturday that message described the whole team as having ignored onboarding.
    const withOff = (off: TOffDay[]): TMemberSchedule => ({ ...undeclared, off });

    it("distinguishes a non-working day from an omission", () => {
      const markup = render([withOff(offToday("Europe/Berlin", "non_working_day"))]);

      expect(markup).toContain("team_calendar.schedule.off.non_working_day");
      expect(markup).not.toContain("team_calendar.schedule.off.undeclared");
    });

    it("names the holiday when the calendar named it", () => {
      const markup = render([withOff(offToday("Europe/Berlin", "holiday", "Founders Day"))]);

      expect(markup).toContain("team_calendar.schedule.off.holiday_named");
    });

    it("falls back to the generic holiday string when the row has no name", () => {
      const markup = render([withOff(offToday("Europe/Berlin", "holiday"))]);

      expect(markup).toContain("team_calendar.schedule.off.holiday");
      expect(markup).not.toContain("team_calendar.schedule.off.holiday_named");
    });

    it("reads approved leave as away", () => {
      const markup = render([withOff(offToday("Europe/Berlin", "away"))]);

      expect(markup).toContain("team_calendar.schedule.off.away");
    });

    it("prompts for hours only where hours are actually missing", () => {
      // A weekend is not a to-do. Offering "set your hours" on one is the same mistake as
      // calling it undeclared, one step further on.
      expect(render([withOff(offToday("Europe/Berlin", "undeclared"))])).toContain(
        "team_calendar.schedule.off.set_hours"
      );
      expect(render([withOff(offToday("Europe/Berlin", "non_working_day"))])).not.toContain(
        "team_calendar.schedule.off.set_hours"
      );
      expect(render([withOff(offToday("Europe/Berlin", "away"))])).not.toContain(
        "team_calendar.schedule.off.set_hours"
      );
    });
  });

  it("offers the member's own zone in the viewer picker", () => {
    const markup = render([taipei]);

    expect(markup).toContain("Asia/Taipei");
  });

  it("hides the slot finder until the overlap capability is on", () => {
    expect(render([taipei], false)).not.toContain("team_calendar.slot_finder.title");
    expect(render([taipei], true)).toContain("team_calendar.slot_finder.title");
  });

  describe("oriented on now, not only on the week", () => {
    // The chart answered "when does this week overlap". The question people open it with at
    // 14:30 on a Tuesday is "who can I reach in the next hour", and they had to derive that
    // by eye from bars against a ruler across timezones.

    it("states the team's standing right now", () => {
      const markup = render([taipei]);

      expect(markup).toContain("team_calendar.schedule.coverage.now");
    });

    it("marks where now falls on today's axis", () => {
      const markup = render([taipei]);

      // The marker is decorative for assistive tech -- the coverage line above carries the
      // same fact in words -- so it is identified by being aria-hidden and positioned.
      expect(markup).toContain('aria-hidden="true"');
    });

    it("offers a way back to today only when the view has left it", () => {
      // Paging three weeks out used to cost three clicks to undo, and the button would be
      // noise on the day it does nothing.
      expect(render([taipei])).not.toContain("team_calendar.schedule.today");
    });
  });

  describe("readable without colour", () => {
    // The feature's central distinction -- "at work" versus "you may interrupt me" -- was
    // two tints of one hue, 20px tall, with no legend and no text. In greyscale, at 8%
    // deuteranopia prevalence, or through a screen reader, the card said nothing.

    it("carries core hours in texture as well as in value", () => {
      const markup = render([taipei]);

      // A repeating gradient over the fill, so the meaning survives losing the hue.
      expect(markup).toContain("repeating-linear-gradient");
    });

    it("states what the two fills mean on the card that uses them", () => {
      const markup = render([taipei]);

      expect(markup).toContain("team_calendar.schedule.legend.working_label");
      expect(markup).toContain("team_calendar.schedule.legend.core_label");
    });

    it("gives every row a spoken label instead of leaving the bars unnamed", () => {
      const markup = render([taipei]);

      expect(markup).toContain('role="img"');
      expect(markup).toContain("team_calendar.schedule.legend.working");
    });

    it("says which day is showing, rather than only colouring it", () => {
      const markup = render([taipei]);

      expect(markup).toContain('aria-current="date"');
      // One selected day, not seven.
      expect(markup.match(/aria-current="date"/g)?.length).toBe(1);
    });

    it("gives keyboard focus something visible to land on", () => {
      // The whole feature shipped with no focus-visible, focus:, ring-* or outline-* at all.
      expect(render([taipei])).toContain("focus-visible:ring-2");
    });
  });

  it("draws core hours as their own bar, not merged into the working bar", () => {
    // "I am at work" and "you may interrupt me" are different claims; one bar for both is
    // how the calendar stops being trusted.
    const markup = render([taipei]);

    expect(markup.match(/left:/g)?.length ?? 0).toBeGreaterThan(1);
  });
});
