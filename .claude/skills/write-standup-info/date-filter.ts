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
  const estOffset = -5;
  const edtOffset = -4;
  const offset = isDST(now) ? edtOffset : estOffset;

  const startLocal = new Date(now);
  startLocal.setDate(startLocal.getDate() - daysBack);
  startLocal.setHours(9, 0, 0, 0);

  const startUTC = new Date(
    startLocal.getTime() - offset * 60 * 60 * 1000
  );

  const endLocal = new Date(now);
  endLocal.setHours(23, 59, 59, 999);

  const endUTC = new Date(endLocal.getTime() - offset * 60 * 60 * 1000);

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

  const currentDay = now.getDay();
  let delta = (currentDay - targetDay + 7) % 7;
  if (delta === 0 && now.getHours() >= 9) {
    delta = 0;
  } else if (delta === 0) {
    delta = 7;
  }

  return computeCutoff9amEST(now, delta);
}

function isDST(date: Date): boolean {
  const jan = new Date(date.getFullYear(), 0, 1);
  const jul = new Date(date.getFullYear(), 6, 1);
  const stdOffset = Math.max(jan.getTimezoneOffset(), jul.getTimezoneOffset());
  return date.getTimezoneOffset() < stdOffset;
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
