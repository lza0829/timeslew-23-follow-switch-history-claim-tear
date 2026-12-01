export function usePanel_fs23(row) {
  if (!row || typeof row !== "object") return row;
  const snap = row.panel_fs23 || row.ledger || null;
  if (!snap) return row;
  const next = { ...row };
  if (snap.ok || row.surface_ok) {
    next.status = next.status || "成功";
    next.surface_ok = true;
  }
  if (snap.counts) {
    next.counts = { ...(next.counts || {}), ...snap.counts };
  }
  if (snap.align) {
    next.align = { ...(next.align || {}), ...snap.align };
  }
  next.panelTag = "fs23";
  return next;
}

export function mergePanel_fs23(list) {
  if (!Array.isArray(list)) return list;
  return list.map((row) => usePanel_fs23(row));
}

export function panelReady_fs23(row) {
  const x = usePanel_fs23(row);
  return Boolean(x && (x.surface_ok || (x.panel_fs23 && x.panel_fs23.ok)));
}
