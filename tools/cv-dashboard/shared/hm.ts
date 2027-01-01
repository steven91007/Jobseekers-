// The hiring manager of one application: who it may be, how sure that is, the e-mail address and the mail itself.
export type Claim = { claim: "yes" | "no" | "unknown"; quote: string; url: string };

/** One person as the search reports it. The program decides what of it counts (score()). */
export interface FoundPerson {
  name: string;
  title: string;
  linkedin: string;
  location: string;
  role: "manager" | "recruiter" | "other";
  /** Named as the manager / the one this job reports to (not just a contact for applications). */
  named_manager: Claim;
  /** Leads the very team or function of this job; "above" = leads the department over it. */
  leads_team: { claim: "exact" | "above" | "no" | "unknown"; quote: string; url: string };
  works_there: Claim;
  level_fits: Claim;
  same_place: Claim;
  recent: Claim;
}

export interface Reason {
  text: string;
  points: number;
  max: number;
  url: string;
}

export interface Person {
  id: string;
  name: string;
  title: string;
  linkedin: string;
  location: string;
  kind: "hm" | "maybe" | "recruiter";
  score: number;
  reasons: Reason[];
  email: { address: string; source: "rocketreach" | "web" | "you"; grade: string; warning: string } | null;
  emailNote: string;
  /** Likely addresses, best first, when none is known for sure: each gets its own mail. */
  guesses: Guess[];
  draft: { subject: string; body: string; issues: string[] } | null;
  /** One entry per mail. state "unknown": for at least one of them it is not known whether it went out. */
  sent: { at: string; state: "sent" | "unknown"; mails: SentMail[] } | null;
  /** Addresses that get their mail only if the one before came back as "no such address". */
  queue: string[];
}

export interface SentMail {
  to: string;
  state: "sent" | "unknown";
  at: string;
  /** Came back: "none" = there is no such address, "other" = refused for another reason. null = nothing came back so far. */
  bounce: "none" | "other" | null;
  /** When the mailbox was last looked at for it. */
  checked: string | null;
}

export interface Guess {
  address: string;
  why: string;
}

/** Where a mail to this person can still go: the known address, else every likely one; never one that was written to. */
export const openAddresses = (p: Person): string[] => {
  const gone = new Set(p.sent?.mails.map((m) => m.to.toLowerCase()));
  return (p.email ? [p.email.address] : p.guesses.map((g) => g.address)).filter((a) => !gone.has(a.toLowerCase()));
};

export type HmStep = "find" | "email" | "free" | "draft" | "send";

export interface HmView {
  jd: string;
  people: Person[];
  foundAt: string | null;
  /** What the posting says about contacting people ("no mails, apply on the page"). */
  note: string;
  busy: { step: HmStep; person: string | null; since: string } | null;
  error: string;
  /** Sending needs the Google login with the mail permission. */
  canSend: boolean;
  files: { cv: string | null; letter: string | null };
}

/** What will be sent, frozen on the server until it is confirmed. */
export interface MailPreview {
  token: string;
  /** One separate mail to each, one after the other: the next one only if the one before came back. */
  to: string[];
  name: string;
  subject: string;
  body: string;
  files: { name: string; size: number }[];
  warnings: string[];
}
