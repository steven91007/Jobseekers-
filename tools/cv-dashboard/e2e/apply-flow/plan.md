# Task
On the 職缺 page of the dashboard do everything about applying without leaving the page: fill up to five forms at once, see the
state of every fill, be told when one is ready, check and send it, find the hiring manager and mail the CV.

# Parameters
| name      | type | source phrase                     | default                     | allowed / format             |
|-----------|------|-----------------------------------|-----------------------------|------------------------------|
| url       | str  | "the dashboard"                   | (given by `npm run ui:check`) | a stage of `e2e/stage.ts`, never the real dashboard |
| forms     | str  | the companies' forms              | (given)                     | stage URL; `/posts` lists what was really sent |
| mailbox   | str  | the mail                          | (given)                     | stage URL; `/sent` lists the mails |
| fills     | int  | "up to five forms at once"        | 5                           | 2–5                          |

# Critical Points
Each is asserted by `final_script.py` and has the screenshot named after it. Passing asserts are not enough: open every picture.
- CP1 `list`: the list says for every application whether its form is filled, stuck or not started; stuck ones of before are named with the reason.
- CP2 `pick`: five can be picked, a sixth cannot.
- CP3 `five-running`: five fills run at the same moment, each row says so.
- CP4 `queued`: a sixth waits and shows its place.
- CP5 `toast`: a message says the fill is ready and needs a look; the bell counts it and links to the job.
- CP6 `background-note`: with the page in the background the browser's own notification is made.
- CP7 `desk`: one tap opens documents, form and hiring manager inside the row, on the same page.
- CP8 `answered`: the open questions can be answered there.
- CP9 `sent`: nothing is sent before two confirmations; then exactly one form is sent and the row says 已送出.
- CP10 `manager`, `mail-check`, `mail-sent`: find, score, address, draft, one mail, all inside the row.
- CP11 `put-away`: a stuck fill can be put away.
- CP12 `phone-list`, `phone-desk`: the same on a phone (390 px); nothing is wider than the screen.
- CP14 `portal`: a LinkedIn / Indeed job is not filled from there; the dialog sends the candidate to their own Chrome and takes the company's address.
- CP15 `fill-all`, `fill-all-done`: 全部自動填 says what it fills and what not and why; one more tap fills all of them, none is sent.
- CP13: fills side by side never answer a question by accident (open questions stay open).
