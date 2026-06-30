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

export function computeCutoff9amEST(
  now: Date,
  daysBack: number
): DateWindow {
  const offset = isEasternDST(now) ? -4 : -5;

  // Derive the current Eastern date from the UTC instant
  const easternMs = now.getTime() + offset * 3_600_000;
  const eastern = new Date(easternMs);
  const y = eastern.getUTCFullYear();
  const m = eastern.getUTCMonth();
  const d = eastern.getUTCDate();

  // 9:00 AM Eastern, daysBack days ago → UTC
  const startUTC = new Date(
    Date.UTC(y, m, d - daysBack, 9 - offset, 0, 0, 0)
  );

  // 23:59:59.999 Eastern today → UTC
  const endUTC = new Date(
    Date.UTC(y, m, d, 23 - offset, 59, 59, 999)
  );

  return { start: startUTC, end: endUTC };
}

export function computeCutoffForDayName(
  now: Date,
  dayName: string
): DateWindow {
  const dayMap: Record<string, number> = {
    sunday: 0,
    monday: 1,
    tuesday: 2,
    wednesday: 3,
    thursday: 4,
    friday: 5,
    saturday: 6,
  };
  const targetDay = dayMap[dayName.toLowerCase()];
  if (targetDay === undefined) {
    throw new Error(`Unknown day name: ${dayName}`);
  }

  const offset = isEasternDST(now) ? -4 : -5;
  const easternMs = now.getTime() + offset * 3_600_000;
  const eastern = new Date(easternMs);
  const currentDay = eastern.getUTCDay();
  const currentHour = eastern.getUTCHours();

  let delta = (currentDay - targetDay + 7) % 7;
  if (delta === 0 && currentHour >= 9) {
    delta = 0;
  } else if (delta === 0) {
    delta = 7;
  }

  return computeCutoff9amEST(now, delta);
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

export function parseDayArgument(
  token: string
): { type: "day"; dayName: string } | { type: "number"; days: number } | null {
  const lower = token.toLowerCase();
  const dayAliases: Record<string, string> = {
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

  if (dayAliases[lower]) {
    return { type: "day", dayName: dayAliases[lower] };
  }

  const num = parseInt(lower, 10);
  if (!isNaN(num) && num > 0 && String(num) === lower) {
    return { type: "number", days: num };
  }

  return null;
}
