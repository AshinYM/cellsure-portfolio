import { Fragment, type ReactNode } from 'react'
import { NEGATIVE_SIGN } from '../../domain/format'
import { parseBlocks, parseInline, type Block } from '../../domain/markdown'

type RenderText = (text: string) => ReactNode

const plain: RenderText = (text) => text

function Inline({ text, renderText }: { text: string; renderText: RenderText }) {
  return (
    <>
      {parseInline(text).map((part, index) => {
        const content = renderText(part.text.replace(/(?<![\p{L}\p{N}_.-])[-−](?=\d)/gu, NEGATIVE_SIGN))
        return part.bold ? <strong key={index}>{content}</strong> : <Fragment key={index}>{content}</Fragment>
      })}
    </>
  )
}

function BlockView({ block, renderText }: { block: Block; renderText: RenderText }) {
  switch (block.kind) {
    case 'heading':
      return <p className="md-heading"><strong><Inline text={block.text} renderText={renderText} /></strong></p>
    case 'paragraph':
      return <p className="md-paragraph"><Inline text={block.text} renderText={renderText} /></p>
    case 'list': {
      const items = block.items.map((item, index) => <li key={index}><Inline text={item} renderText={renderText} /></li>)
      return block.ordered ? <ol className="md-list">{items}</ol> : <ul className="md-list">{items}</ul>
    }
    case 'table':
      return (
        <div className="md-table-frame">
          <table className="md-table">
            <thead><tr>{block.header.map((cell, column) => <th key={column} scope="col" data-numeric={block.numeric[column] || undefined}><Inline text={cell} renderText={renderText} /></th>)}</tr></thead>
            <tbody>
              {block.rows.map((row, index) => (
                <tr key={index}>{block.header.map((_, column) => <td key={column} data-numeric={block.numeric[column] || undefined}><Inline text={row[column] ?? ''} renderText={renderText} /></td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )
  }
}

/**
 * Agent 답의 마크다운 일부(제목·굵게·목록·표)를 React 요소로 그린다. HTML을 끼워 넣지 않는다.
 * renderText는 서식을 뺀 글자 조각을 그린다(대화의 출처 표기를 단추로 바꿀 때 쓴다).
 */
export function RichText({ text, renderText = plain, className }: { text: string; renderText?: RenderText; className?: string }) {
  return (
    <div className={className ? `md-body ${className}` : 'md-body'}>
      {parseBlocks(text).map((block, index) => <BlockView key={index} block={block} renderText={renderText} />)}
    </div>
  )
}
