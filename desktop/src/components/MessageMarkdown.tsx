import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

const markdownPlugins = [remarkGfm]
const markdownComponents: Components = {
  a: ({ children, href, title }) => (
    <a href={href} title={title} target="_blank" rel="noreferrer">{children}</a>
  ),
  table: ({ children }) => <div className="message-table"><table>{children}</table></div>,
}

export default function MessageMarkdown({ text }: { text: string }) {
  return <Markdown remarkPlugins={markdownPlugins} components={markdownComponents} skipHtml>{text}</Markdown>
}
