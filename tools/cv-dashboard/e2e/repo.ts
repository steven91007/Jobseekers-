// A made-up repo root (CV_REPO_ROOT): the real .claude and tools by symlink, invented applications, no private data.
import { mkdirSync, symlinkSync, writeFileSync } from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

export interface FakeApp {
  jd: string;
  company: string;
  title: string;
  city: string;
  country: string;
  zh: string;
  score: number;
  url: string;
}

/** A one-page PDF with one line of text. */
function pdf(text: string): string {
  const body = `BT /F1 18 Tf 60 760 Td (${text}) Tj ET`;
  return `%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n4 0 obj<</Length ${body.length}>>stream\n${body}\nendstream endobj\n5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n`;
}

const appDirOf = (a: FakeApp) => `cv/applications/${a.country}/20270101_${a.jd}_${a.title.replace(/\W+/g, "-")}`;

export function makeRepo(root: string, apps: FakeApp[]): (a: FakeApp) => string {
  const real = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
  mkdirSync(path.join(root, "cv", "profile"), { recursive: true });
  for (const d of [".claude", "tools"]) symlinkSync(path.join(real, d), path.join(root, d));
  const { DatabaseSync } = createRequire(import.meta.url)("node:sqlite") as { DatabaseSync: new (p: string) => { exec(s: string): void; prepare(s: string): { run(...a: unknown[]): void }; close(): void } };
  const db = new DatabaseSync(path.join(root, "cv", "profile", "experience.sqlite"));
  db.exec("CREATE TABLE applications(jd TEXT PRIMARY KEY, company TEXT, title TEXT, dir TEXT, created TEXT, headline TEXT, country TEXT, summary_chars INT, notion_id TEXT)");
  const add = db.prepare("INSERT INTO applications VALUES(?,?,?,?,?,?,?,?,?)");
  for (const a of apps) {
    const dir = path.join(root, appDirOf(a));
    mkdirSync(dir, { recursive: true });
    writeFileSync(path.join(dir, "01_jd.md"), `# ${a.title}\n${a.company}\n${a.url}\n\nWe look for an engineer who builds retrieval and agent systems in Python.\n`);
    writeFileSync(path.join(dir, "03_cv.md"), "# Alex Doe\n\nAI engineer. Built retrieval and agent systems in Python, used by 3 teams.\n");
    writeFileSync(path.join(dir, `CV_Alex_Doe_${a.jd}.pdf`), pdf(`Alex Doe - CV for ${a.company}`));
    add.run(a.jd, a.company, a.title, appDirOf(a), "2027-01-01", a.title, a.country, 300, null);
  }
  db.close();
  return appDirOf;
}
