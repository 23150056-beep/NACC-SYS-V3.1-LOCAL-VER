/* A report's text on screen: `## ` marks a heading found in the file,
 * everything else is a paragraph. Shared by the report reader and the preview
 * in the upload form, so a file looks the same before and after it is filed. */
export default function ReportText({ text }) {
  const blocks = (text || '').split(/\n{1,}/).map((l) => l.trim()).filter(Boolean);
  return (
    <div style={{ fontFamily: "Georgia, 'Times New Roman', serif", fontSize: 14.5, lineHeight: 1.65, color: 'var(--text-body)' }}>
      {blocks.map((b, i) => (b.startsWith('## ')
        ? <h3 key={i} style={{ fontFamily: 'var(--font-sans)', fontSize: 13.5, fontWeight: 800, color: 'var(--text-strong)', margin: '18px 0 6px', textTransform: 'uppercase', letterSpacing: '0.02em' }}>{b.slice(3)}</h3>
        : <p key={i} style={{ margin: '0 0 10px' }}>{b}</p>))}
    </div>
  );
}
