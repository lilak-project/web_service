import { tr } from 'lilak-ui'

export default function ChatTable({ rows, name, renderCell = value => value }) {
  const body = rows.slice(1, name ? 100 : undefined)
  const numeric = rows[0].map((_, j) => {
    const values = body.map(row => row[j]?.trim()).filter(Boolean)
    return values.length > 0 && values.every(v => /^[+−-]?[0-9][0-9,]*(?:[.]\d+)?%?$/.test(v))
  })
  return <div className="pc-table-scroll">
    <table aria-label={name}>
      <thead><tr>{rows[0].map((cell, i) => <th scope="col" key={i} className={numeric[i] ? "pc-number" : undefined}>{renderCell(cell)}</th>)}</tr></thead>
      <tbody>{body.map((row, i) => <tr key={i}>
        {row.map((cell, j) => <td key={j} className={numeric[j] ? "pc-number" : undefined}>{renderCell(cell)}</td>)}
      </tr>)}</tbody>
    </table>
    {name && rows.length > 100 && <small>{tr('pc_csv_limit')}</small>}
  </div>
}
