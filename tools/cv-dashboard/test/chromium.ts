// Newest Playwright Chromium on this machine (Linux or macOS), or null: the real-browser suites are then skipped.
import { existsSync, readdirSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";

export function findChromium(): string | null {
  for (const dir of [path.join(homedir(), ".cache", "ms-playwright"), path.join(homedir(), "Library", "Caches", "ms-playwright")]) {
    try {
      const c = readdirSync(dir).filter((d) => d.startsWith("chromium-")).sort().pop();
      if (!c) continue;
      const bins = [path.join(dir, c, "chrome-linux64", "chrome")];
      for (const m of readdirSync(path.join(dir, c)).filter((d) => d.startsWith("chrome-mac"))) {
        for (const app of readdirSync(path.join(dir, c, m)).filter((d) => d.endsWith(".app"))) {
          bins.push(path.join(dir, c, m, app, "Contents", "MacOS", app.replace(/\.app$/, "")));
        }
      }
      const bin = bins.find((b) => existsSync(b));
      if (bin) return bin;
    } catch {
      // folder missing: try the next one
    }
  }
  return null;
}
