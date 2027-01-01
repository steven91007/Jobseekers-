// The questions of the form that is open in the apply browser, as the web page shows them.
export type FormFieldType = "text" | "textarea" | "date" | "number" | "select" | "radio" | "checkboxes" | "checkbox" | "combobox" | "file";

export interface FormMemory {
  id: string;
  question: string;
  type: FormFieldType;
  options: string[];
  /** One answer, or several for a checkbox group. */
  answer: string[];
  /** Where it was answered: the AI check uses it to judge country- or company-specific questions. */
  company: string;
  country: string;
  at: string;
}

export interface FormField {
  /** Stable while the page is open: type + label + position among equal labels. */
  key: string;
  label: string;
  type: FormFieldType;
  options: string[];
  value: string[];
  required: boolean;
  /** How the value got there (fields.json of the fill run, or this page); null = unknown. */
  source: "profile" | "answers" | "generated" | "inferred" | "blank" | "you" | "ai" | null;
  note?: string;
  /** The answer saved for exactly this question, if any. */
  memory: string[] | null;
  /** Typed in the browser window, not saved yet. */
  unsaved: boolean;
}

export interface FormView {
  jd: string;
  /** false = no tab of the apply browser holds this form. */
  open: boolean;
  url: string | null;
  fields: FormField[];
  memoryCount: number;
}

export interface FormSuggestResult {
  filled: { key: string; label: string; answer: string[]; why: string }[];
  /** Blank questions the AI left for the candidate. */
  left: { key: string; label: string; why: string }[];
  failed: { key: string; label: string; error: string }[];
  view: FormView;
}
