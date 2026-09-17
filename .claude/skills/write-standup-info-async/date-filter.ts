/**
 * Date-window filtering and classification utilities for standup generation.
 *
 * These functions enforce the standup data accuracy rules:
 * - PRs attributed by CREATION date, not push/merge/update date
 * - Commits attributed by AUTHOR date, not committer date
 * - Bucket A (own work) vs Bucket B (review-only) classification
 * - Jira ticket ownership validation
 */

export interface PR {
  number: number;
  title: string;
  url: string;
  state: string;
  createdAt: string;
  updatedAt?: string;
  mergedAt?: string | null;
  repository: { name: string };
  author?: { login: string };
}

export interface Commit {
  sha: string;
  message: string;
  authorDate: string;
  committerDate: string;
  authorEmail: string;
  repository: string;
}

export interface JiraTicket {
  key: string;
  summary: string;
  status: string;
  assigneeAccountId: string | null;
  updated: string;
  hasUserComment: boolean;
  hasUserWorklog: boolean;
  createdInWindow: boolean;
  referencedByBucketA: boolean;
}

export interface DateWindow {
  start: Date;
  end: Date;
}

/** An Eastern calendar date, stored as UTC-style y/m/d components. */
interface EasternDate {
  y: number;
  m: number;
  d: number;
}

/** How `resolveArg` classified the raw first CLI token. */
export type ArgKind = "default" | "day" | "number" | "iso-date";

/** Result of classifying and resolving a raw CLI token against `today`. */
export interface ResolvedArg {
  kind: ArgKind;
  start: EasternDate;
}

const DAY_ALIASES: Record<string, string> = {
  mon: "monday",
  monday: "monday",
  tue: "tuesday",
  tues: "tuesday",
  tuesday: "tuesday",
  wed: "wednesday",
  wednesday: "wednesday",
  thu: "thursday",
  thur: "thursday",
  thurs: "thursday",
  thursday: "thursday",
  fri: "friday",
  friday: "friday",
  sat: "saturday",
  saturday: "saturday",
  sun: "sunday",
  sunday: "sunday",
};

/** `Date.getUTCDay()`-style weekday index (0 = Sunday) for a day name. */
const WEEKDAY_INDEX: Record<string, number> = {
  sunday: 0,
  monday: 1,
  tuesday: 2,
  wednesday: 3,
  thursday: 4,
  friday: 5,
  saturday: 6,
};

function addDays(date: EasternDate, delta: number): EasternDate {
  const dt = new Date(Date.UTC(date.y, date.m, date.d + delta));
  return { y: dt.getUTCFullYear(), m: dt.getUTCMonth(), d: dt.getUTCDate() };
}

function weekdayIndexOf(date: EasternDate): number {
  return new Date(Date.UTC(date.y, date.m, date.d)).getUTCDay();
}

/** The most recent Mon-Fri strictly before `today`. */
function previousWorkingDay(today: EasternDate): EasternDate {
  const wd = weekdayIndexOf(today);
  let delta: number;
  if (wd === 1) delta = 3; // Monday -> Friday
  else if (wd === 6) delta = 1; // Saturday -> Friday
  else if (wd === 0) delta = 2; // Sunday -> Friday
  else delta = 1; // Tue-Fri -> yesterday
  return addDays(today, -delta);
}

/** The most recent date with `targetWeekday` strictly before `today`. */
function mostRecentWeekdayBefore(
  today: EasternDate,
  targetWeekday: number
): EasternDate {
  const wd = weekdayIndexOf(today);
  let delta = (wd - targetWeekday + 7) % 7;
  if (delta === 0) delta = 7;
  return addDays(today, -delta);
}

/**
 * Classifies the raw first CLI token against `today` (an Eastern calendar
 * date) and resolves it to a window-start date, mirroring
 * `scripts/_standup-cutoff.py`'s `resolve_arg`. Returns `null` when the
 * token is not a recognized cutoff argument (i.e. it is blocker text) — the
 * caller falls back to the default window in that case.
 */
export function resolveArg(
  token: string | undefined,
  today: EasternDate
): ResolvedArg | null {
  if (!token) {
    return { kind: "default", start: previousWorkingDay(today) };
  }

  const lower = token.toLowerCase();
  if (DAY_ALIASES[lower]) {
    const dayName = DAY_ALIASES[lower];
    const occurrence = mostRecentWeekdayBefore(today, WEEKDAY_INDEX[dayName]);
    return { kind: "day", start: addDays(occurrence, 1) };
  }

  if (/^[0-9]+$/.test(token) && parseInt(token, 10) > 0) {
    return { kind: "number", start: addDays(today, -parseInt(token, 10)) };
  }

  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(token);
  if (isoMatch) {
    return {
      kind: "iso-date",
      start: {
        y: parseInt(isoMatch[1], 10),
        m: parseInt(isoMatch[2], 10) - 1,
        d: parseInt(isoMatch[3], 10),
      },
    };
  }

  return null;
}

/** The Eastern calendar date for a UTC instant. */
function easternDateParts(date: Date): EasternDate {
  const offset = isEasternDST(date) ? -4 : -5;
  const easternMs = date.getTime() + offset * 3_600_000;
  const eastern = new Date(easternMs);
  return {
    y: eastern.getUTCFullYear(),
    m: eastern.getUTCMonth(),
    d: eastern.getUTCDate(),
  };
}

/**
 * UTC instant for 00:00 Eastern on the given Eastern calendar date. Correct
 * across a DST transition day itself: US transitions happen at 2 AM local,
 * well after midnight, so probing DST status at the EST-assumed midnight
 * instant (never later than the transition) always lands on the correct
 * side.
 */
function easternMidnightUTC(date: EasternDate): Date {
  const guess = new Date(Date.UTC(date.y, date.m, date.d, 5, 0, 0, 0));
  const offset = isEasternDST(guess) ? -4 : -5;
  return new Date(Date.UTC(date.y, date.m, date.d, -offset, 0, 0, 0));
}

/**
 * Computes the standup data window per requirement A: America/New_York,
 * midnight boundaries, no 9 AM rule. `arg` is the raw first CLI token — a
 * day name/abbreviation, a positive integer, a `YYYY-MM-DD` date, or
 * absent/unrecognized (falls back to the default window). The window always
 * ends at `now`.
 */
export function computeWindow(now: Date, arg?: string): DateWindow {
  const today = easternDateParts(now);
  const resolved = resolveArg(arg, today);
  const start = resolved ? resolved.start : previousWorkingDay(today);
  return {
    start: easternMidnightUTC(start),
    end: now,
  };
}

/**
 * Whether a UTC instant falls within US Eastern Daylight Time. DST runs from
 * the second Sunday of March at 2 AM ET to the first Sunday of November at
 * 2 AM ET. Uses hardcoded rules so the result is independent of machine tz.
 */
function isEasternDST(date: Date): boolean {
  const year = date.getUTCFullYear();
  const month = date.getUTCMonth();

  if (month < 2 || month > 10) return false;
  if (month > 2 && month < 10) return true;

  if (month === 2) {
    const d = nthSundayOfMonth(year, 2, 2);
    return date.getTime() >= Date.UTC(year, 2, d, 7);
  }

  const d = nthSundayOfMonth(year, 10, 1);
  return date.getTime() < Date.UTC(year, 10, d, 6);
}

/** Day-of-month of the Nth Sunday in the given month. */
function nthSundayOfMonth(
  year: number,
  month: number,
  n: number
): number {
  const firstDay = new Date(Date.UTC(year, month, 1)).getUTCDay();
  const firstSunday = firstDay === 0 ? 1 : 8 - firstDay;
  return firstSunday + 7 * (n - 1);
}

export function isPRInWindow(pr: PR, window: DateWindow): boolean {
  const created = new Date(pr.createdAt);
  return created >= window.start && created <= window.end;
}

export function isCommitInWindow(commit: Commit, window: DateWindow): boolean {
  const authored = new Date(commit.authorDate);
  return authored >= window.start && authored <= window.end;
}

export function classifyPR(
  pr: PR,
  userLogin: string,
  userCommitSHAs: Set<string>
): "bucket-a" | "bucket-b" {
  if (pr.author?.login === userLogin) {
    return "bucket-a";
  }
  return "bucket-b";
}

export function isJiraTicketEligible(
  ticket: JiraTicket,
  userAccountId: string
): boolean {
  if (ticket.assigneeAccountId !== userAccountId) {
    return false;
  }
  return (
    ticket.hasUserComment ||
    ticket.hasUserWorklog ||
    ticket.createdInWindow ||
    ticket.referencedByBucketA
  );
}

export function filterPRsByCreationDate(
  prs: PR[],
  window: DateWindow
): { inWindow: PR[]; filtered: PR[] } {
  const inWindow: PR[] = [];
  const filtered: PR[] = [];

  for (const pr of prs) {
    if (isPRInWindow(pr, window)) {
      inWindow.push(pr);
    } else {
      filtered.push(pr);
    }
  }

  return { inWindow, filtered };
}

export function filterCommitsByAuthorDate(
  commits: Commit[],
  window: DateWindow
): { inWindow: Commit[]; filtered: Commit[] } {
  const inWindow: Commit[] = [];
  const filtered: Commit[] = [];

  for (const commit of commits) {
    if (isCommitInWindow(commit, window)) {
      inWindow.push(commit);
    } else {
      filtered.push(commit);
    }
  }

  return { inWindow, filtered };
}

export function classifyAllPRs(
  prs: PR[],
  userLogin: string,
  userCommitSHAs: Set<string>
): { bucketA: PR[]; bucketB: PR[] } {
  const bucketA: PR[] = [];
  const bucketB: PR[] = [];

  for (const pr of prs) {
    const classification = classifyPR(pr, userLogin, userCommitSHAs);
    if (classification === "bucket-a") {
      bucketA.push(pr);
    } else {
      bucketB.push(pr);
    }
  }

  return { bucketA, bucketB };
}
