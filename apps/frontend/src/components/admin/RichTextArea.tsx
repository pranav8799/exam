import React, { useLayoutEffect, useRef } from 'react';
import { Bold } from 'lucide-react';
import { toggleBold } from '../../utils/boldText';

interface RichTextAreaProps extends Omit<React.TextareaHTMLAttributes<HTMLTextAreaElement>, 'onChange' | 'value'> {
  value: string;
  onChange: (value: string) => void;
  /** Read out with the button, e.g. "question text" */
  label: string;
}

/** Text box with a Bold button (also Ctrl+B). Bold is stored as **text**, the way every screen reads it. */
export function RichTextArea({ value, onChange, label, style, ...rest }: RichTextAreaProps) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const selection = useRef<[number, number] | null>(null);

  // The new text is set by React, which drops the selection; put it back so bold can be toggled again
  useLayoutEffect(() => {
    if (!selection.current || !ref.current) return;
    ref.current.focus();
    ref.current.setSelectionRange(...selection.current);
    selection.current = null;
  }, [value]);

  const applyBold = () => {
    const el = ref.current;
    if (!el) return;
    const edit = toggleBold(value, el.selectionStart, el.selectionEnd);
    selection.current = [edit.start, edit.end];
    onChange(edit.value);
  };

  return (
    <div style={{ flex: 1, minWidth: 180, width: '100%' }}>
      <button
        type="button"
        aria-label={`Bold the selected ${label}`}
        title="Bold: select text, then click (Ctrl+B)"
        onMouseDown={(e) => e.preventDefault()} // keeps the selection in the text box
        onClick={applyBold}
        style={{
          display: 'inline-flex', alignItems: 'center', gap: 5, padding: '4px 10px', marginBottom: 6, fontSize: 12, fontWeight: 700,
          color: 'var(--deep-navy)', backgroundColor: 'var(--bg-subtle)', border: '1px solid #CBD5E1', borderRadius: 'var(--radius)', cursor: 'pointer',
        }}
      >
        <Bold size={13} /> Bold
      </button>
      <textarea
        ref={ref}
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'b') {
            e.preventDefault();
            applyBold();
          }
        }}
        style={{ ...style, display: 'block', width: '100%' }}
        {...rest}
      />
    </div>
  );
}
