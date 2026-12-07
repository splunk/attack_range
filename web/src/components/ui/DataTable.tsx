import { useMemo, useState, type ReactNode } from "react";

type Column<T> = {
  id: string;
  header: string;
  sortValue?: (row: T) => string | number;
  cell: (row: T) => ReactNode;
};

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  empty,
  minWidth = "40rem",
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  empty: string;
  minWidth?: string;
}) {
  const [sort, setSort] = useState<{ id: string; direction: "asc" | "desc" } | null>(null);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const column = columns.find((item) => item.id === sort.id);
    if (!column?.sortValue) return rows;
    const valueOf = column.sortValue;
    return [...rows].sort((left, right) => {
      const a = valueOf(left);
      const b = valueOf(right);
      const compared = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b));
      return sort.direction === "asc" ? compared : -compared;
    });
  }, [columns, rows, sort]);

  function toggle(id: string) {
    setSort((current) => {
      if (current?.id !== id) return { id, direction: "asc" };
      if (current.direction === "asc") return { id, direction: "desc" };
      return null;
    });
  }

  return (
    <div className="overflow-hidden rounded-lg border border-line bg-card">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm" style={{ minWidth }}>
          <thead>
            <tr className="border-b border-line bg-sidebar text-xs uppercase tracking-wide text-muted">
              {columns.map((column) => {
                const active = sort?.id === column.id;
                return (
                  <th
                    key={column.id}
                    scope="col"
                    className="sticky top-0 bg-sidebar px-3 py-2 font-medium"
                    aria-sort={
                      column.sortValue ? (active ? (sort.direction === "asc" ? "ascending" : "descending") : "none") : undefined
                    }
                  >
                    {column.sortValue ? (
                      <button type="button" className="inline-flex items-center gap-1" onClick={() => toggle(column.id)}>
                        {column.header}
                        <span aria-hidden="true">{active ? (sort.direction === "asc" ? "↑" : "↓") : ""}</span>
                      </button>
                    ) : (
                      column.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {sorted.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-3 py-8 text-center text-muted">
                  {empty}
                </td>
              </tr>
            ) : (
              sorted.map((row) => (
                <tr key={rowKey(row)} className="border-t border-line hover:bg-white/[0.03]">
                  {columns.map((column) => (
                    <td key={column.id} className="px-3 py-2.5 align-middle text-ink">
                      {column.cell(row)}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
