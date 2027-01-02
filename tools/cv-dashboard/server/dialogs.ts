// A dialog that nobody answers freezes its tab, and a frozen tab keeps every new fill from connecting to the browser. The fill
// run may not answer dialogs (a guard dialog means "this would send the application"), so the server says "cancel" after a while.
import { existsSync, readdirSync } from "node:fs";
import path from "node:path";
import type { ApplyStatusFile } from "../shared/types.js";
import { APPLY_DIR, CDP_ENDPOINT } from "./apply.js";
import { readJson } from "./artifacts.js";
import { Cdp, watched } from "./live.js";

const answerMs = () => Number(process.env.APPLY_DIALOG_MS ?? 12_000);
let now: Cdp | null = null;
let starting = false;

/** A form that waits for the candidate: its tab is never closed. */
function keeps(targetId: string): boolean {
  if (!existsSync(APPLY_DIR)) return false;
  return readdirSync(APPLY_DIR).some((jd) => {
    const st = readJson<ApplyStatusFile>(path.join(APPLY_DIR, jd, "status.json"));
    return st?.targetId === targetId && ["filled_awaiting_confirm", "submitting", "submit_uncertain"].includes(st.state);
  });
}

/** Watch every tab of the apply browser; does nothing when that already happens or the browser is not running. */
export async function watchDialogs(): Promise<void> {
  if (starting || (now && !now.closed)) return;
  starting = true;
  try {
    const v = (await (await fetch(`${CDP_ENDPOINT}/json/version`, { signal: AbortSignal.timeout(3000) })).json()) as { webSocketDebuggerUrl: string };
    const cdp = await Cdp.connect(v.webSocketDebuggerUrl);
    now = cdp;
    const tabs = new Map<string, string>(); // session → tab
    const open = new Map<string, NodeJS.Timeout>();
    const cancelLater = (session: string) => {
      clearTimeout(open.get(session));
      open.set(session, setTimeout(() => {
        // the candidate is looking at this tab: theirs to answer
        if (watched(tabs.get(session) ?? "")) return cancelLater(session);
        void cdp.send("Page.handleJavaScriptDialog", { accept: false }, session).catch(() => undefined);
      }, answerMs()).unref());
    };
    cdp.on((m) => {
      if (m.method === "Target.attachedToTarget") {
        const { sessionId, targetInfo } = m.params as { sessionId: string; targetInfo: { targetId: string; type: string } };
        if (targetInfo.type !== "page") return;
        tabs.set(sessionId, targetInfo.targetId);
        void cdp.send("Page.enable", {}, sessionId).catch(() => undefined);
        // frozen since before we looked: such a dialog cannot be answered any more, only its tab can go
        const t = setTimeout(() => {
          if (tabs.has(sessionId) && !keeps(targetInfo.targetId) && !watched(targetInfo.targetId)) void cdp.send("Target.closeTarget", { targetId: targetInfo.targetId }).catch(() => undefined);
        }, answerMs() * 2).unref();
        void cdp.send("Runtime.evaluate", { expression: "1" }, sessionId).then(() => clearTimeout(t), () => clearTimeout(t));
      } else if (m.method === "Target.detachedFromTarget") {
        const id = String(m.params?.sessionId);
        tabs.delete(id);
        clearTimeout(open.get(id));
      } else if (m.method === "Page.javascriptDialogOpening" && m.sessionId) cancelLater(m.sessionId);
      else if (m.method === "Page.javascriptDialogClosed" && m.sessionId) clearTimeout(open.get(m.sessionId));
    });
    await cdp.send("Target.setAutoAttach", { autoAttach: true, waitForDebuggerOnStart: false, flatten: true });
  } catch {
    /* not running: looked at again with the next fill */
  } finally {
    starting = false;
  }
}
export const stopWatchingDialogs = (): void => now?.close();
