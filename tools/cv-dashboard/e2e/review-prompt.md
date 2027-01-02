You review the user experience of one page from screenshots (attached in order; the names tell the step) and, if useful, its
code: `src/components/{JobsView,FillPanel,ApplyDesk,ApplyBits,FormPanel,HmPanel,Toasts,TodoBell}.tsx`, `src/styles.css`.
Read only. All data is invented. The interface is Traditional Chinese.

User: one job seeker, not a programmer, who applies to many jobs every day, on a computer and on a phone. They asked for ONE page
for everything about applying: fill up to five forms at once, see the state of each and whether it is finished, be told when a
form is ready for their check, send it, find the hiring manager and mail the CV.

The flow and its critical points are in the attached plan. Judge what a person sees and has to do:
1. Is the next step obvious in every picture? Is one button clearly the main one?
2. Are states understandable, the same word for the same thing everywhere, no jargon or English where Chinese is expected?
3. Duplicated or competing information, things that hide others, steps that could go away?
4. Anything risky: could they send by mistake, miss that something is still open, or believe something was sent when it was not?
5. The phone pictures: reachable buttons, readable, nothing cut off?
6. Accessibility: contrast, sizes, names.

Answer with at most 12 findings, the most important first, each: severity (high / medium / low) · screenshot · what the user
experiences · the smallest change that fixes it (file and element). Only what you can see or prove from the code; no general
advice, no praise. Then one line: what you would do first.
