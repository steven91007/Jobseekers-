// Everything to apply for one job, inside its row on the 職缺 page: documents, the form, the hiring manager.
import { useEffect, useRef } from "react";
import { api } from "../api";
import { ApplyButton, ApplyStatusPanel, useApplyInfo } from "./ApplyBits";
import { FormAnswersButton } from "./FormAnswers";
import { HmPanel } from "./HmPanel";
import { LetterButton } from "./MakeButtons";

interface Props {
  jd: string;
  company: string;
  title: string;
  /** Changes when a run of this application starts or ends. */
  runsKey: string;
  onOpenRun?: (jd: string, runId: string) => void;
  /** The form was filled, sent or given up: the lists around it are old. */
  onChanged: () => void;
}

export function ApplyDesk({ jd, company, title, runsKey, onOpenRun, onChanged }: Props) {
  const apply = useApplyInfo(jd, runsKey);
  const info = apply.info;
  const state = info && `${info.runStatus ?? ""}/${info.status?.state ?? ""}`;
  const was = useRef<string | null>(null);
  useEffect(() => {
    if (state === null) return;
    if (was.current !== null && was.current !== state) onChanged();
    was.current = state;
  }, [state, onChanged]);
  return (
    <div className="desk">
      <section aria-label="文件">
        <h3><span className="desk-n" aria-hidden>1</span> 文件</h3>
        <div className="row-actions">
          {info?.cvPdf && <a className="btn btn-sm" href={api.pdfUrl(jd)} target="_blank" rel="noreferrer">看履歷 ↗</a>}
          {info && !info.cvPdf && <span className="error">沒有履歷 PDF</span>}
          {info?.coverLetter?.available && info.coverLetter.own !== false && <a className="btn btn-sm" href={api.applyCoverLetterUrl(jd)} target="_blank" rel="noreferrer">看求職信 ↗</a>}
          {info && !info.coverLetter?.own && <LetterButton quiet jd={jd} company={company} onStarted={(id) => onOpenRun?.(jd, id)} />}
          <a className="btn btn-sm btn-ghost" href={`#/app/${encodeURIComponent(jd)}`}>修改履歷</a>
        </div>
      </section>
      <section aria-label="填表並送出">
        <h3><span className="desk-n" aria-hidden>2</span> 填表並送出</h3>
        <div className="row-actions">
          <ApplyButton jd={jd} company={company} info={info} onRefused={apply.reload} onStarted={() => (apply.reload(), onChanged())} />
          <FormAnswersButton jd={jd} company={company} onStarted={(id) => onOpenRun?.(jd, id)} />
          {info?.runId && <button className="btn-sm btn-ghost" onClick={() => onOpenRun?.(jd, info.runId!)}>看填表過程</button>}
        </div>
        <ApplyStatusPanel name={`${company} · ${title}`} jd={jd} info={info} error={apply.error} onChanged={() => (apply.reload(), onChanged())} />
      </section>
      <section aria-label="聯絡用人主管">
        <h3><span className="desk-n" aria-hidden>3</span> 聯絡用人主管 <span className="muted">選做</span></h3>
        <HmPanel jd={jd} company={company} />
      </section>
    </div>
  );
}
