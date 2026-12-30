import React, { useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, FileText, Files, Loader2, Upload, X } from 'lucide-react';
import { useExamUpload } from '../../hooks/useExamUpload';
import { PAPER_LANGUAGES, PaperLanguage } from '../../services/languagePdfService';
import { EXAM_OPTIONS, GROUPED_YEAR_OPTIONS, PAPER_TYPE_OPTIONS, YEAR_OPTIONS } from '../../constants/exam';

interface UploadPaperModalProps {
  upload: ReturnType<typeof useExamUpload>;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

const PAPER_MODES = [
  { value: 'EXAM_WISE', label: 'Exam paper', hint: 'One exam, one year', icon: FileText },
  { value: 'MIXED', label: 'Mixed question bank', hint: 'Many exams and years together', icon: Files },
] as const;

const fileSize = (bytes: number) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

const CSS = `
.upm-back{position:fixed;inset:0;z-index:9999;display:flex;align-items:center;justify-content:center;padding:16px;background:rgba(15,23,42,.6);backdrop-filter:blur(4px)}
.upm{width:100%;max-width:720px;max-height:calc(100dvh - 32px);display:flex;flex-direction:column;overflow:hidden;background:var(--bg-card);color:var(--deep-navy);border-radius:16px;box-shadow:0 24px 60px rgba(15,23,42,.3)}
.upm-head{display:flex;align-items:center;gap:14px;padding:18px 24px;border-bottom:1px solid var(--border-color)}
.upm-badge{width:42px;height:42px;flex:none;display:grid;place-items:center;border-radius:12px;background:rgba(var(--primary-red-rgb),.1);color:var(--primary-red)}
.upm-head h2{margin:0;font-size:18px;font-weight:700;color:inherit;letter-spacing:-.01em}
.upm-head p{margin:2px 0 0;font-size:13px;color:var(--text-muted)}
.upm-x{margin-left:auto;width:36px;height:36px;flex:none;display:grid;place-items:center;border:0;border-radius:10px;background:none;color:var(--text-muted);cursor:pointer}
.upm-x:hover{background:var(--bg-hover);color:var(--deep-navy)}
.upm form{display:flex;flex-direction:column;min-height:0}
.upm-body{overflow-y:auto;padding:20px 24px 24px;display:flex;flex-direction:column;gap:24px}
.upm-sec h3{margin:0 0 10px;font-size:14px;font-weight:700;color:inherit}
.upm-sec h3 small{margin-left:6px;font-size:12.5px;font-weight:500;color:var(--text-muted)}
.upm-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.upm-mode{display:flex;align-items:center;gap:12px;padding:12px 14px;text-align:left;font:inherit;color:inherit;background:var(--bg-card);border:1.5px solid var(--border-color);border-radius:12px;cursor:pointer;transition:border-color .15s,background .15s}
.upm-mode:hover{border-color:var(--text-disabled)}
.upm-mode[aria-checked=true]{border-color:var(--primary-red);background:rgba(var(--primary-red-rgb),.05)}
.upm-mode svg{flex:none;color:var(--text-muted)}
.upm-mode[aria-checked=true] svg{color:var(--primary-red)}
.upm-mode b{display:block;font-size:14px;font-weight:600}
.upm-mode span span{display:block;font-size:12.5px;color:var(--text-muted);margin-top:1px}
.upm-mode .upm-tick{margin-left:auto}
.upm-drop{width:100%;display:flex;flex-direction:column;align-items:center;gap:4px;padding:26px 16px;font:inherit;color:inherit;text-align:center;background:var(--bg-subtle);border:2px dashed var(--border-color);border-radius:14px;cursor:pointer;transition:border-color .15s,background .15s}
.upm-drop:hover,.upm-drop.over{border-color:var(--primary-red);background:rgba(var(--primary-red-rgb),.04)}
.upm-drop svg{color:var(--primary-red);margin-bottom:4px}
.upm-drop b{font-size:14.5px;font-weight:600}
.upm-drop span{font-size:12.5px;color:var(--text-muted)}
.upm-file{display:flex;align-items:center;gap:12px;padding:12px 14px;border:1.5px solid var(--status-success);border-radius:12px;background:var(--bg-card)}
.upm-file>svg{flex:none;color:var(--status-success)}
.upm-file div{min-width:0;flex:1}
.upm-file b{display:block;font-size:13.5px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.upm-file span{font-size:12.5px;color:var(--text-muted)}
.upm-link{flex:none;padding:6px 8px;border:0;background:none;font:inherit;font-size:13px;font-weight:600;color:var(--primary-red);cursor:pointer;border-radius:8px}
.upm-link:hover{background:rgba(var(--primary-red-rgb),.08)}
.upm-lang{display:flex;align-items:center;gap:12px;width:100%;padding:11px 14px;font:inherit;color:inherit;text-align:left;background:var(--bg-card);border:1.5px dashed var(--border-color);border-radius:12px;cursor:pointer}
.upm-lang:hover{border-color:var(--primary-red)}
.upm-lang svg{flex:none;color:var(--text-muted)}
.upm-lang b{display:block;font-size:13.5px;font-weight:600}
.upm-lang span span{display:block;font-size:12.5px;color:var(--text-muted)}
.upm-field label{display:block;margin-bottom:6px;font-size:13px;font-weight:600;color:var(--text-secondary)}
.upm-field input,.upm-field select{width:100%;height:42px;padding:0 12px;box-sizing:border-box;font:inherit;font-size:14px;color:var(--deep-navy);background:var(--bg-card);border:1px solid var(--border-color);border-radius:10px}
.upm-hint{margin:8px 0 0;font-size:12.5px;line-height:1.5;color:var(--text-muted)}
.upm-note{padding:12px 14px;font-size:13px;line-height:1.55;color:var(--text-secondary);background:var(--bg-subtle);border-radius:12px}
.upm-foot{display:flex;align-items:center;gap:10px;padding:14px 24px;border-top:1px solid var(--border-color);background:var(--bg-card)}
.upm-msg{flex:1;min-width:0;font-size:13px;line-height:1.45;color:var(--text-muted)}
.upm-msg.bad{color:#DC2626;font-weight:600}.upm-msg.good{color:var(--status-success);font-weight:600}
.upm-btn{flex:none;height:42px;display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:0 18px;font:inherit;font-size:14px;font-weight:600;border-radius:10px;border:1px solid var(--border-color);background:var(--bg-card);color:var(--text-secondary);cursor:pointer}
.upm-btn.go{border-color:var(--primary-red);background:var(--primary-red);color:#fff}
.upm-btn:disabled{opacity:.5;cursor:not-allowed}
.upm :is(button,input,select):focus-visible{outline:2px solid var(--primary-red);outline-offset:2px}
@media(max-width:600px){
  .upm-back{padding:0;align-items:flex-end}.upm{max-height:94dvh;border-radius:16px 16px 0 0}
  .upm-head{padding:14px 16px}.upm-body{padding:16px;gap:20px}.upm-foot{padding:12px 16px;flex-wrap:wrap}
  .upm-grid.stack{grid-template-columns:minmax(0,1fr)}.upm-mode{padding:12px 10px;gap:8px}.upm-mode .upm-tick{display:none}
  .upm-msg{flex-basis:100%}.upm-msg:empty{display:none}.upm-btn{flex:1}
}`;

/** A chosen PDF with its size, and a button to change or remove it. */
function ChosenFile({ file, action, actionLabel, onAction }: { file: File; action: string; actionLabel: string; onAction: () => void }) {
  return (
    <div className="upm-file">
      <CheckCircle2 size={20} aria-hidden="true" />
      <div>
        <b title={file.name}>{file.name}</b>
        <span>{fileSize(file.size)}</span>
      </div>
      <button type="button" className="upm-link" aria-label={actionLabel} onClick={onAction}>{action}</button>
    </div>
  );
}

/** The same paper's PDF in another language. */
function LanguageFile({ name, native, file, onChange }: { name: string; native: string; file?: File; onChange: (file?: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  if (file) return <ChosenFile file={file} action="Remove" actionLabel={`Remove the ${name} PDF`} onAction={() => onChange(undefined)} />;
  return (
    <>
      <input ref={input} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => e.target.files?.[0] && onChange(e.target.files[0])} />
      <button type="button" className="upm-lang" onClick={() => input.current?.click()}>
        <Upload size={18} aria-hidden="true" />
        <span><b>{name} PDF</b><span>{native}</span></span>
      </button>
    </>
  );
}

/** "Upload Paper" on the admin's papers page: the PDF(s), which exam they belong to, and the marking scheme. */
export function UploadPaperModal({ upload: u, onSubmit, onClose }: UploadPaperModalProps) {
  const mixed = u.paperMode === 'MIXED';
  const [title] = useState(() => `upload-paper-${Date.now()}`);
  const conflictOpen = Boolean(u.conflictModal?.isOpen);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && !conflictOpen && onClose();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose, conflictOpen]);

  const setLanguageFile = (code: PaperLanguage, file?: File) => u.setLanguageFiles((prev) => ({ ...prev, [code]: file }));

  return (
    <div className="upm-back" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <style>{CSS}</style>
      <div className="upm" role="dialog" aria-modal="true" aria-labelledby={title}>
        <header className="upm-head">
          <span className="upm-badge"><Upload size={20} aria-hidden="true" /></span>
          <div>
            <h2 id={title}>Upload paper</h2>
            <p>{mixed ? 'Add the PDF. Questions are read from it automatically.' : 'Add the three PDFs and the paper details. Questions are read automatically.'}</p>
          </div>
          <button type="button" className="upm-x" aria-label="Close" onClick={onClose}><X size={20} /></button>
        </header>

        <form onSubmit={onSubmit}>
          <div className="upm-body">
            <section className="upm-sec">
              <h3>What are you uploading?</h3>
              <div className="upm-grid" role="radiogroup" aria-label="What are you uploading?">
                {PAPER_MODES.map(({ value, label, hint, icon: Icon }) => (
                  <button key={value} type="button" role="radio" className="upm-mode" aria-checked={u.paperMode === value} onClick={() => u.setPaperMode(value)}>
                    <Icon size={20} aria-hidden="true" />
                    <span><b>{label}</b><span>{hint}</span></span>
                    {u.paperMode === value && <Check size={18} className="upm-tick" aria-hidden="true" />}
                  </button>
                ))}
              </div>
              {mixed && (
                <div className="upm-note" style={{ marginTop: 12 }}>
                  Each question&apos;s exam and year are read from its own tag, such as <strong>[MPSC Mains 2017]</strong>. Subject,
                  Microtheme, Nano Theme and difficulty also come only from the PDF&apos;s tags. The bank is named after the file.
                </div>
              )}
            </section>

            <section className="upm-sec">
              <h3>{mixed ? 'Question bank PDF' : 'Question paper PDF'}{!mixed && <small>in English</small>}</h3>
              <input ref={u.fileInputRef} type="file" accept=".pdf,.json,.zip" hidden onChange={u.handleFileChange} />
              <div onDragOver={u.handleDragOver} onDragLeave={u.handleDragLeave} onDrop={u.handleDrop}>
                {u.selectedFile && !u.isDragOver ? (
                  <ChosenFile file={u.selectedFile} action="Change" actionLabel="Choose another PDF" onAction={() => u.fileInputRef.current?.click()} />
                ) : (
                  <button type="button" className={`upm-drop${u.isDragOver ? ' over' : ''}`} onClick={() => u.fileInputRef.current?.click()}>
                    <Upload size={26} aria-hidden="true" />
                    <b>{u.isDragOver ? 'Drop the PDF here' : 'Choose a PDF or drag it here'}</b>
                    <span>Up to 50 MB</span>
                  </button>
                )}
              </div>
            </section>

            {!mixed && (
              <section className="upm-sec">
                <h3>Same paper in Hindi and Marathi</h3>
                <div className="upm-grid stack">
                  {PAPER_LANGUAGES.filter((l) => l.code !== 'en').map((l) => (
                    <LanguageFile key={l.code} name={l.name} native={l.native} file={u.languageFiles[l.code]} onChange={(f) => setLanguageFile(l.code, f)} />
                  ))}
                </div>
                <p className="upm-hint">Use the same question numbers and option letters as the English PDF. All three PDFs are needed to upload the paper.</p>
              </section>
            )}

            {!mixed && (
              <section className="upm-sec">
                <h3>Paper details</h3>
                <div className="upm-grid stack">
                  <div className="upm-field">
                    <label htmlFor="upm-exam">Exam</label>
                    <select id="upm-exam" value={u.examName} onChange={(e) => u.setExamName(e.target.value)}>
                      {u.availableExamTypes.length > 0
                        ? u.availableExamTypes.map((t) => <option key={t.id} value={t.type}>{t.name} ({t.type.toUpperCase()})</option>)
                        : EXAM_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  </div>
                  <div className="upm-field">
                    <label htmlFor="upm-year">Year (1900 to {YEAR_OPTIONS[0]})</label>
                    <select id="upm-year" value={u.year} onChange={(e) => u.setYear(e.target.value)}>
                      {GROUPED_YEAR_OPTIONS.map((g) => (
                        <optgroup key={g.label} label={g.label}>
                          {g.options.map((yr) => <option key={yr} value={yr}>{yr}</option>)}
                        </optgroup>
                      ))}
                    </select>
                  </div>
                  <div className="upm-field">
                    <label htmlFor="upm-set">Paper set code</label>
                    <input id="upm-set" type="text" value={u.setCode} placeholder="SET_A" onChange={(e) => u.setSetCode(e.target.value.toUpperCase())} />
                  </div>
                  <div className="upm-field">
                    <label htmlFor="upm-type">Paper type</label>
                    <select id="upm-type" value={u.paperType} onChange={(e) => u.setPaperType(e.target.value)}>
                      {PAPER_TYPE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  </div>
                </div>
              </section>
            )}

            <section className="upm-sec">
              <h3>Marking</h3>
              <div className="upm-grid">
                <div className="upm-field">
                  <label htmlFor="marks-per-question">Correct answer (+)</label>
                  <input id="marks-per-question" type="number" min={0} step="0.01" required value={u.marksPerQuestion} onChange={(e) => u.setMarksPerQuestion(e.target.value)} />
                </div>
                <div className="upm-field">
                  <label htmlFor="negative-marks">Wrong answer (−)</label>
                  <input id="negative-marks" type="number" min={0} step="0.01" required value={u.negativeMarks} onChange={(e) => u.setNegativeMarks(e.target.value)} />
                </div>
              </div>
              <p className="upm-hint">Filled in from the exam. Use 0 if there is no negative marking.</p>
            </section>
          </div>

          <footer className="upm-foot">
            <div role="status" className={`upm-msg${u.statusMessage ? (u.statusMessage.isError ? ' bad' : ' good') : ''}`}>
              {u.statusMessage?.text ?? (u.missingPdfs.length ? `Still needed: ${u.missingPdfs.join(', ')} PDF${u.missingPdfs.length > 1 ? 's' : ''}.` : '')}
            </div>
            <button type="button" className="upm-btn" onClick={onClose}>Cancel</button>
            <button type="submit" className="upm-btn go" disabled={u.isUploading || u.missingPdfs.length > 0}>
              {u.isUploading ? <Loader2 size={17} className="animate-spin" /> : <Upload size={17} />}
              {u.isUploading ? 'Uploading…' : 'Upload paper'}
            </button>
          </footer>
        </form>
      </div>
    </div>
  );
}
