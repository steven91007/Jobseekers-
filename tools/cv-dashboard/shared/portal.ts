// Job sites that only answer a signed-in person: the candidate opens the job in their own Chrome, where they are signed in, and
// gives the company's own address for the auto fill. The fill browser never signs in there: these sites forbid automation, and
// the candidate's account is at stake.
const PORTALS: [string, RegExp][] = [["LinkedIn", /(^|\.)linkedin\.com$/], ["Indeed", /(^|\.)indeed\.[a-z.]+$/]];

/** Job sites that take an application only from a signed-in member. */
const MEMBERS = /(^|\.)(104\.com\.tw|1111\.com\.tw|cake\.me|cakeresume\.com|yourator\.co)$/;
export function needsMember(url: string): boolean {
  try {
    return MEMBERS.test(new URL(url).hostname.toLowerCase());
  } catch {
    return false;
  }
}

/** "LinkedIn" / "Indeed", or null for every other address. */
export function portalOf(url: string | null | undefined): string | null {
  try {
    const host = new URL(url ?? "").hostname.toLowerCase();
    return PORTALS.find(([, re]) => re.test(host))?.[0] ?? null;
  } catch {
    return null;
  }
}
