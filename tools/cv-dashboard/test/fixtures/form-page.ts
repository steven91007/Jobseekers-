// A local copy of the shape of a Greenhouse form (made-up company): used by greenhouse.test.ts and by the stage of e2e/.
const combo = (id: string, label: string, options: string[]) => `<div class="select"><label id="${id}-label" for="${id}">${label}<span>*</span></label>
  <div class="select__control"><div class="select__single-value" id="${id}-v"></div><input id="${id}" role="combobox" aria-expanded="false" aria-required="true" aria-labelledby="${id}-label" aria-controls="${id}-list" autocomplete="off"></div><div id="${id}-menu"></div></div>
  <script>(() => { const i = document.getElementById("${id}"), m = document.getElementById("${id}-menu"), v = document.getElementById("${id}-v"), O = ${JSON.stringify(options)};
    const shut = () => { m.innerHTML = ""; i.setAttribute("aria-expanded", "false"); i.value = ""; };
    const draw = () => { m.innerHTML = '<div role="listbox" id="${id}-list">' + O.filter((o) => o.toLowerCase().includes(i.value.toLowerCase())).map((o) => '<div role="option">' + o + "</div>").join("") + "</div>"; i.setAttribute("aria-expanded", "true");
      for (const e of m.querySelectorAll("[role=option]")) e.onmousedown = () => { v.textContent = e.textContent; setTimeout(shut); }; };
    i.closest(".select__control").onmousedown = () => setTimeout(() => { i.focus(); i.getAttribute("aria-expanded") === "true" ? shut() : draw(); }, 40);
    i.oninput = draw; i.onkeydown = (e) => e.key === "Escape" && shut(); })()</script>`;
const text = (id: string, label: string) => `<div><label id="${id}-label" for="${id}">${label}<span>*</span></label><input id="${id}" aria-required="true" type="text"></div>`;
const file = (id: string, label: string) => `<div role="group" class="file-upload"><div id="upload-label-${id}" class="label">${label}</div><div id="${id}-box"><button type="button">Attach</button><label for="${id}">Attach</label><input id="${id}" type="file"></div></div>
  <script>document.getElementById("${id}").onchange = (e) => { const t = document.getElementById("${id}-box"); if (performance.now() < 2500) t.dataset.stuck = "1"; if (t.dataset.stuck) return void (t.append("Cannot read uploadFile")); const n = e.target.files[0].name; document.getElementById("${id}-box").textContent = n; };</script>`;
// like the real page: animated scrolling, and an uploader that is not ready in the first seconds
export const FORM = `<!doctype html><meta charset="utf-8"><style>html{scroll-behavior:smooth}</style><body><div style="height:3000px">About the job</div><form id="application-form" method="post" action="/sent" style="width:640px">
  ${text("first_name", "First Name")}${text("last_name", "Last Name")}${text("email", "Email")}
  ${combo("country", "Country", ["Austria +43", "Germany +49", "France +33", "Spain +34", "Italy +39", "Taiwan +886"])}${text("phone", "Phone")}
  ${combo("candidate-location", "Location (City)", ["New Germany, Minnesota, United States"])}
  ${file("resume", "Resume/CV*")}${file("cover_letter", "Cover Letter")}${file("question_9", "Certificates")}
  ${combo("question_1", "Are you authorized to work in the country for which you are applying?", ["Yes", "No"])}
  <div style="height:1500px"></div>${combo("question_2", "I identify my ethnicity as", ["A", "B"])}
  ${combo("question_3", "What gender do you identify as?", ["Female", "Male"])}
  <button type="submit">Submit application</button></form>`;
