import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

const inlineComponents: any = {
  p: ({ node, ...props }: any) => <span {...props} />,
};

/** Question, option or solution text with its bold, bullets and tables. `inline` keeps it on the line it sits in. */
export function MarkdownText({ text, inline = false, style }: { text?: string | null; inline?: boolean; style?: React.CSSProperties }) {
  if (!text) return null;
  if (inline) {
    return (
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={inlineComponents}>
        {text}
      </ReactMarkdown>
    );
  }
  return (
    <div className="rich-text" style={style}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
    </div>
  );
}
